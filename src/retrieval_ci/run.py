"""Build an index the way production would and run every check against it."""

from dataclasses import dataclass
from pathlib import Path

from retrieval_ci.checks import Finding, check_current_versions, check_preconditions, check_stale_results
from retrieval_ci.corpus import load_corpus
from retrieval_ci.embedding import Embedder
from retrieval_ci.evaluate import QuestionResult, SegmentScore, run_questions, score
from retrieval_ci.index import Index, current_versions
from retrieval_ci.ingest import Fault, plan_rebuild, plan_update
from retrieval_ci.labels import Question


@dataclass(frozen=True)
class RunReport:
    version: int
    chunk_rows: int
    findings: tuple[Finding, ...]
    results: tuple[QuestionResult, ...]
    scores: tuple[SegmentScore, ...]

    @property
    def passed(self) -> bool:
        return not self.findings


def run(
    index: Index,
    corpus_dir: Path,
    version: int,
    questions: list[Question],
    embedder: Embedder,
    base_dir: Path | None = None,
    faults: frozenset[Fault] = frozenset(),
) -> RunReport:
    """With `base_dir`, the index is built from the base corpus first and then
    brought up to date incrementally, which is how a production index changes.
    Without it, the corpus is indexed from scratch."""
    corpus = load_corpus(corpus_dir)
    if base_dir is None:
        index.apply(plan_rebuild(corpus, embedder))
    else:
        index.apply(plan_rebuild(load_corpus(base_dir), embedder))
        indexed = current_versions(index.records())
        index.apply(plan_update(indexed, corpus, embedder, faults))

    records = index.records()
    results = run_questions(records, questions, corpus, version, embedder)
    findings = (
        check_preconditions(records, corpus, questions, results)
        + check_current_versions(records, corpus)
        + check_stale_results(results, corpus)
    )
    return RunReport(
        version=version,
        chunk_rows=len(records),
        findings=tuple(findings),
        results=tuple(results),
        scores=tuple(score(results)),
    )


def format_report(report: RunReport) -> str:
    lines = [f"Corpus v{report.version}, {report.chunk_rows} chunk rows in the index", ""]
    lines.append(f"{'method':<7} {'segment':<11} {'questions':>9} {'hit@1':>6} {'hit@5':>6} {'MRR':>6}")
    for s in report.scores:
        lines.append(
            f"{s.method:<7} {s.segment:<11} {s.questions:>9} {s.hit_at_1:>6} {s.hit_at_5:>6} {s.mrr:>6.3f}"
        )
    misses = [r for r in report.results if r.expected and r.hit_rank is None]
    if misses:
        lines += ["", "Misses at k=5:"]
        for r in misses:
            got = ", ".join(h.chunk_id for h in r.hits) or "nothing"
            wanted = " or ".join(f"{e.doc_id} / {e.section}" for e in r.expected)
            lines.append(f"  {r.question_id} ({r.method}) expected {wanted}; got {got}")
    lines.append("")
    if report.passed:
        lines.append("PASS: no findings")
    else:
        lines.append(f"FAIL: {len(report.findings)} findings")
        lines += [f"  [{f.check}] {f.message}" for f in report.findings]
    return "\n".join(lines)
