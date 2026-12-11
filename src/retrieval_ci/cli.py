import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from retrieval_ci import harness
from retrieval_ci.corpus import load_corpus
from retrieval_ci.embedding import SentenceTransformerEmbedder, pin_models, read_pin
from retrieval_ci.gitcorpus import (
    corpus_version,
    export_corpus,
    file_at,
    load_all_versions,
    short,
    version_tags,
)
from retrieval_ci.index import LanceIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import load_questions, parse_version
from retrieval_ci.lint import lint
from retrieval_ci.prreport import format_pr_report, label_changes
from retrieval_ci.run import (
    build_base,
    check_snapshot,
    check_update,
    format_report,
    load_base,
    save_base,
)

WORKTREE = "worktree"
REPO = Path(".")
LABELS = Path("eval/labels/questions.jsonl")


def _corpus_at(ref: str, workdir: Path):
    """A git ref, or `worktree` for the corpus folder as it is now, labeled with
    the version it would get if committed."""
    if ref == WORKTREE:
        latest = max(version_tags(REPO))
        corpus = load_corpus(REPO / "corpus")
        tagged = load_corpus(export_corpus(REPO, f"v{latest}", workdir / "latest-tag"))
        return corpus, latest if corpus == tagged else latest + 1
    return load_corpus(export_corpus(REPO, ref, workdir / ref.replace("/", "_"))), corpus_version(REPO, ref)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="retrieval-ci")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("pin-model", help="record the revisions of the embedding models")

    check = commands.add_parser("check", help="index the corpus and run every check, locally")
    check.add_argument("--head", default=WORKTREE, help="git ref to check, or `worktree` (default)")
    check.add_argument("--base", help="git ref to index first; --head is then applied as an update")
    check.add_argument("--labels", type=Path, default=LABELS)
    check.add_argument(
        "--fault", action="append", default=[], choices=[f.value for f in Fault],
        help="inject a bug into the update (repeatable)",
    )

    snapshot = commands.add_parser("snapshot", help="index the corpus at a ref and save it as a base for `ci`")
    snapshot.add_argument("--ref", required=True)
    snapshot.add_argument("--labels", type=Path, default=LABELS)
    snapshot.add_argument("--out", type=Path, required=True)

    ci = commands.add_parser("ci", help="check a change against its base, as the pull request workflow does")
    ci.add_argument("--base", required=True, help="git ref of the merge base")
    ci.add_argument("--head", default="HEAD")
    ci.add_argument("--base-snapshot", type=Path, help="base saved by the base's own code with `snapshot`")
    ci.add_argument("--labels", type=Path, default=LABELS)
    ci.add_argument("--report", type=Path, required=True, help="where to write the Markdown report")

    lint_cmd = commands.add_parser("lint-labels", help="check the labeled questions against every tagged corpus version")
    lint_cmd.add_argument("--labels", type=Path, default=LABELS)

    demo = commands.add_parser("export-demo", help="write the data the browser demo runs on")
    demo.add_argument("--labels", type=Path, default=LABELS)
    demo.add_argument("--results", type=Path, default=Path("eval/results/latest.json"))
    demo.add_argument("--out", type=Path, default=Path("demo/data"))

    evaluate = commands.add_parser("evaluate", help="run every update cleanly and under every fault")
    evaluate.add_argument("--labels", type=Path, default=LABELS)
    evaluate.add_argument("--scenarios", type=Path, default=Path("eval/scenarios.yaml"))
    evaluate.add_argument("--out", type=Path, default=Path("eval/results"))

    args = parser.parse_args(argv)
    handlers = {
        "pin-model": _pin_model,
        "check": _check,
        "snapshot": _snapshot,
        "ci": _ci,
        "lint-labels": _lint_labels,
        "export-demo": _export_demo,
        "evaluate": _evaluate,
    }
    if args.command == "check" and args.fault and args.base is None:
        parser.error("--fault needs --base: faults happen during an update")
    return handlers[args.command](args)


def _pin_model(args) -> int:
    for role, pin in pin_models().items():
        print(f"Pinned {role}: {pin.name} at {pin.revision}")
    return 0


def _lint_labels(args) -> int:
    with tempfile.TemporaryDirectory(prefix="retrieval-ci-lint-") as workdir:
        corpora = load_all_versions(REPO, Path(workdir))
    problems = lint(load_questions(args.labels), corpora)
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problems across versions v{min(corpora)} to v{max(corpora)}")
    return 1 if problems else 0


def _check(args) -> int:
    """Local replay: both sides run with the current code."""
    faults = frozenset(Fault(f) for f in args.fault)
    embedder = SentenceTransformerEmbedder(read_pin("primary"))
    questions = load_questions(args.labels)
    with tempfile.TemporaryDirectory(prefix="retrieval-ci-") as workdir:
        work = Path(workdir)
        head, head_version = _corpus_at(args.head, work)
        if args.base is None:
            report = check_snapshot(lambda name: LanceIndex(work / name), head, head_version, questions, embedder)
        else:
            base_corpus, base_version = _corpus_at(args.base, work)
            fault_embedder = (
                SentenceTransformerEmbedder(read_pin("fault")) if Fault.MIXED_EMBED in faults else None
            )
            report = check_update(
                lambda name: LanceIndex(work / name),
                build_base(base_corpus, base_version, questions, embedder), base_corpus,
                head, head_version, questions, embedder, faults, fault_embedder,
            )
    print(format_report(report))
    return 0 if report.passed else 1


def _snapshot(args) -> int:
    embedder = SentenceTransformerEmbedder(read_pin("primary"))
    with tempfile.TemporaryDirectory(prefix="retrieval-ci-snapshot-") as workdir:
        corpus, version = _corpus_at(args.ref, Path(workdir))
    save_base(build_base(corpus, version, load_questions(args.labels), embedder), args.out)
    print(f"Saved base for {args.ref} (corpus v{version}) to {args.out}")
    return 0


def _ci(args) -> int:
    embedder = SentenceTransformerEmbedder(read_pin("primary"))
    questions = load_questions(args.labels)
    notes = []
    with tempfile.TemporaryDirectory(prefix="retrieval-ci-") as workdir:
        work = Path(workdir)
        base_corpus, base_version = _corpus_at(args.base, work)
        head, head_version = _corpus_at(args.head, work)
        if args.base_snapshot and args.base_snapshot.exists():
            base = load_base(args.base_snapshot)
        else:
            base = build_base(base_corpus, base_version, questions, embedder)
            notes.append(
                "The base was indexed with the head's code, because the base's code could not "
                "produce a snapshot. Chunker drift and the baseline are less reliable for this run."
            )
        report = check_update(
            lambda name: LanceIndex(work / name), base, base_corpus,
            head, head_version, questions, embedder,
        )
    labels = label_changes(file_at(REPO, args.base, str(LABELS)), args.labels.read_text())
    markdown = format_pr_report(report, base, short(REPO, args.base), short(REPO, args.head), labels, notes)
    args.report.write_text(markdown)
    print(format_report(report))
    return 0 if report.passed else 1


def _export_demo(args) -> int:
    from retrieval_ci import demo

    embedder = SentenceTransformerEmbedder(read_pin("primary"))
    fault_embedder = SentenceTransformerEmbedder(read_pin("fault"))
    with tempfile.TemporaryDirectory(prefix="retrieval-ci-demo-") as workdir:
        corpora = load_all_versions(REPO, Path(workdir))
    results = json.loads(args.results.read_text()) if args.results.exists() else None
    meta = demo.with_meta_from_results(
        {"exported": date.today().isoformat(), "commit": short(REPO, "HEAD")}, results
    )
    data, parity = demo.export(corpora, load_questions(args.labels), embedder, fault_embedder, meta)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "demo.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    (args.out / "parity.json").write_text(json.dumps(parity, separators=(",", ":"), ensure_ascii=False))
    print(f"Wrote {args.out / 'demo.json'} and {args.out / 'parity.json'} for corpus v{min(corpora)} to v{max(corpora)}")
    return 0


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
        snapshot = check_snapshot(
            lambda name: LanceIndex(Path(workdir) / name), corpora[latest], latest, questions, embedder
        )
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
