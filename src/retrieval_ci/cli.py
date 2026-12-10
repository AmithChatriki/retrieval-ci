import argparse
import sys
import tempfile
from pathlib import Path

from retrieval_ci.gitcorpus import load_all_versions
from retrieval_ci.embedding import DEFAULT_MODEL, SentenceTransformerEmbedder, pin_model, read_pin
from retrieval_ci.index import LanceIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import load_questions, parse_version
from retrieval_ci.lint import lint
from retrieval_ci.run import format_report, run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="retrieval-ci")
    commands = parser.add_subparsers(dest="command", required=True)

    pin = commands.add_parser("pin-model", help="record the current revision of the embedding model")
    pin.add_argument("--name", default=DEFAULT_MODEL)

    check = commands.add_parser("check", help="index a corpus and run every check")
    check.add_argument("--corpus", type=Path, required=True, help="corpus directory to check")
    check.add_argument("--version", required=True, help="corpus version label, such as v1")
    check.add_argument("--base", type=Path, help="corpus to index first; --corpus is then applied as an update")
    check.add_argument("--labels", type=Path, default=Path("eval/labels/questions.jsonl"))
    check.add_argument(
        "--fault", action="append", default=[], choices=[f.value for f in Fault],
        help="inject a bug into the update path (repeatable)",
    )

    lint_cmd = commands.add_parser("lint-labels", help="check the labeled questions against every tagged corpus version")
    lint_cmd.add_argument("--labels", type=Path, default=Path("eval/labels/questions.jsonl"))

    args = parser.parse_args(argv)

    if args.command == "lint-labels":
        with tempfile.TemporaryDirectory(prefix="retrieval-ci-lint-") as workdir:
            corpora = load_all_versions(Path("."), Path(workdir))
        problems = lint(load_questions(args.labels), corpora)
        for problem in problems:
            print(problem)
        print(f"{len(problems)} problems across versions v{min(corpora)} to v{max(corpora)}")
        return 1 if problems else 0

    if args.command == "pin-model":
        p = pin_model(args.name)
        print(f"Pinned {p.name} at {p.revision}")
        return 0

    if args.fault and args.base is None:
        parser.error("--fault needs --base: faults only exist in the update path")

    embedder = SentenceTransformerEmbedder(read_pin())
    with tempfile.TemporaryDirectory(prefix="retrieval-ci-") as index_dir:
        report = run(
            index=LanceIndex(Path(index_dir)),
            corpus_dir=args.corpus,
            version=parse_version(args.version),
            questions=load_questions(args.labels),
            embedder=embedder,
            base_dir=args.base,
            faults=frozenset(Fault(f) for f in args.fault),
        )
    print(format_report(report))
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
