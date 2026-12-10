import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from retrieval_ci.corpus import load_corpus
from retrieval_ci.embedding import SentenceTransformerEmbedder, pin_models, read_pin
from retrieval_ci.gitcorpus import export_corpus, load_all_versions, version_tags
from retrieval_ci import harness
from retrieval_ci.index import LanceIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import load_questions, parse_version
from retrieval_ci.lint import lint
from retrieval_ci.run import check_snapshot, check_update, format_report

WORKTREE = "worktree"
REPO = Path(".")


def _corpus_at(ref: str, workdir: Path):
    """A version tag such as v3, or `worktree` for the corpus folder as it is now.

    The working tree is labeled with the latest tagged version, since its
    questions are written against that version.
    """
    if ref == WORKTREE:
        return load_corpus(REPO / "corpus"), max(version_tags(REPO))
    return load_corpus(export_corpus(REPO, ref, workdir / ref)), parse_version(ref)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="retrieval-ci")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("pin-model", help="record the revisions of the embedding models")

    check = commands.add_parser("check", help="index the corpus and run every check")
    check.add_argument("--head", default=WORKTREE, help="version tag to check, or `worktree` (default)")
    check.add_argument("--base", help="version tag to index first; --head is then applied as an update")
    check.add_argument("--labels", type=Path, default=Path("eval/labels/questions.jsonl"))
    check.add_argument(
        "--fault", action="append", default=[], choices=[f.value for f in Fault],
        help="inject a bug into the update (repeatable)",
    )

    lint_cmd = commands.add_parser("lint-labels", help="check the labeled questions against every tagged corpus version")
    lint_cmd.add_argument("--labels", type=Path, default=Path("eval/labels/questions.jsonl"))

    evaluate = commands.add_parser("evaluate", help="run every update cleanly and under every fault")
    evaluate.add_argument("--labels", type=Path, default=Path("eval/labels/questions.jsonl"))
    evaluate.add_argument("--scenarios", type=Path, default=Path("eval/scenarios.yaml"))
    evaluate.add_argument("--out", type=Path, default=Path("eval/results"))

    args = parser.parse_args(argv)

    if args.command == "evaluate":
        return _evaluate(args)

    if args.command == "pin-model":
        for role, pin in pin_models().items():
            print(f"Pinned {role}: {pin.name} at {pin.revision}")
        return 0

    if args.command == "lint-labels":
        with tempfile.TemporaryDirectory(prefix="retrieval-ci-lint-") as workdir:
            corpora = load_all_versions(REPO, Path(workdir))
        problems = lint(load_questions(args.labels), corpora)
        for problem in problems:
            print(problem)
        print(f"{len(problems)} problems across versions v{min(corpora)} to v{max(corpora)}")
        return 1 if problems else 0

    if args.fault and args.base is None:
        parser.error("--fault needs --base: faults happen during an update")

    faults = frozenset(Fault(f) for f in args.fault)
    embedder = SentenceTransformerEmbedder(read_pin("primary"))
    questions = load_questions(args.labels)
    with tempfile.TemporaryDirectory(prefix="retrieval-ci-") as workdir:
        work = Path(workdir)

        def new_index(name: str) -> LanceIndex:
            return LanceIndex(work / "index" / name)

        head, head_version = _corpus_at(args.head, work)
        if args.base is None:
            report = check_snapshot(new_index, head, head_version, questions, embedder)
        else:
            base, base_version = _corpus_at(args.base, work)
            fault_embedder = (
                SentenceTransformerEmbedder(read_pin("fault")) if Fault.MIXED_EMBED in faults else None
            )
            report = check_update(
                new_index, base, base_version, head, head_version, questions, embedder,
                faults, fault_embedder,
            )
    print(format_report(report))
    return 0 if report.passed else 1


def _evaluate(args) -> int:
    started = time.perf_counter()
    embedder = SentenceTransformerEmbedder(read_pin("primary"))
    fault_embedder = SentenceTransformerEmbedder(read_pin("fault"))
    questions = load_questions(args.labels)
    with tempfile.TemporaryDirectory(prefix="retrieval-ci-eval-") as workdir:
        corpora = load_all_versions(REPO, Path(workdir))
    updates = harness.version_steps(corpora) + harness.load_scenarios(args.scenarios, corpora)

    runs = harness.run_matrix(updates, questions, embedder, fault_embedder, progress=print)
    deterministic = harness.is_deterministic(updates[1], questions, embedder)
    summary = harness.summarize(runs, deterministic)

    latest = max(corpora)
    snapshot = check_snapshot(lambda name: LanceIndex(Path(tempfile.mkdtemp()) / name), corpora[latest], latest, questions, embedder)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    meta = {
        "date": date.today().isoformat(),
        "commit": commit,
        "latest": latest,
        "model": embedder.model_id,
        "fault_model": fault_embedder.model_id,
        "latency_ms": harness.query_latency_ms(list(snapshot.records), questions, embedder),
        "seconds": time.perf_counter() - started,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "latest.json").write_text(
        json.dumps({"meta": meta, "summary": summary, "runs": [r.__dict__ for r in runs]}, indent=2) + "\n"
    )
    (args.out / "latest.md").write_text(harness.format_markdown(summary, meta))
    print(harness.format_markdown(summary, meta))
    return 0 if all(summary["gates"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
