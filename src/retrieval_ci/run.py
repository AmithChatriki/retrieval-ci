"""Build indexes the way production would and run every check against them."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from retrieval_ci.checks import (
    Finding,
    check_against_rebuild,
    check_chunker_drift,
    check_current_versions,
    check_embedding_model,
    check_flips,
    check_preconditions,
    check_stale_results,
)
from retrieval_ci.chunking import chunk_document
from retrieval_ci.corpus import Document
from retrieval_ci.embedding import Embedder
from retrieval_ci.evaluate import QuestionResult, SegmentScore, run_questions, score
from retrieval_ci.index import Index, current_versions
from retrieval_ci.ingest import Fault, plan_rebuild, plan_update
from retrieval_ci.labels import Question
from retrieval_ci.records import ChunkRecord

IndexFactory = Callable[[str], Index]


@dataclass(frozen=True)
class RunReport:
    version: int
    chunk_rows: int
    findings: tuple[Finding, ...]
    results: tuple[QuestionResult, ...]
    scores: tuple[SegmentScore, ...]
    records: tuple[ChunkRecord, ...]

    @property
    def failures(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == "fail")

    @property
    def warnings(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == "warn")

    @property
    def passed(self) -> bool:
        return not self.failures


def check_snapshot(
    new_index: IndexFactory,
    corpus: Mapping[str, Document],
    version: int,
    questions: list[Question],
    embedder: Embedder,
) -> RunReport:
    """Index one corpus from scratch and check it. No base, so no flips."""
    index = new_index("snapshot")
    index.apply(plan_rebuild(corpus, embedder))
    records = index.records()
    results = run_questions(records, questions, corpus, version, embedder)
    findings = (
        check_preconditions(records, corpus, questions, results)
        + check_current_versions(records, corpus)
        + check_embedding_model(records)
        + check_stale_results(results, corpus)
    )
    return _report(version, records, findings, results)


def check_update(
    new_index: IndexFactory,
    base: Mapping[str, Document],
    base_version: int,
    head: Mapping[str, Document],
    head_version: int,
    questions: list[Question],
    embedder: Embedder,
    faults: frozenset[Fault] = frozenset(),
    fault_embedder: Embedder | None = None,
) -> RunReport:
    """Replay a corpus change the way production applies it.

    The base index is built with the base code, which has no faults. The head's
    code then brings it up to date incrementally, faults included. A clean
    rebuild of the head corpus with the head's code is the reference.
    """
    index = new_index("updated")
    index.apply(plan_rebuild(base, embedder))
    base_results = run_questions(index.records(), questions, base, base_version, embedder)

    index.apply(
        plan_update(current_versions(index.records()), head, embedder, faults, fault_embedder)
    )
    rebuilt = new_index("rebuilt")
    rebuilt.apply(plan_rebuild(head, embedder, faults & {Fault.TABLE_SPLIT}))

    records = index.records()
    results = run_questions(
        records, questions, head, head_version, embedder,
        current_only=Fault.NO_CURRENT_FILTER not in faults,
    )
    touched = {
        d for d in base.keys() | head.keys()
        if d not in base or d not in head or base[d].doc_version != head[d].doc_version
    }
    findings = (
        check_preconditions(records, head, questions, results)
        + check_current_versions(records, head)
        + check_embedding_model(records)
        + check_against_rebuild(records, rebuilt.records(), touched)
        + check_chunker_drift(base, chunk_document, head_chunker(faults))
        + check_stale_results(results, head)
        + check_flips(base_results, results)
    )
    return _report(head_version, records, findings, results)


def head_chunker(faults: frozenset[Fault]):
    """The head's chunking code. In CI the base and head chunkers come from two
    checkouts; in the evaluation the head's differs only by the table_split fault."""
    split = Fault.TABLE_SPLIT in faults
    return lambda doc: chunk_document(doc, split_tables=split)


def _report(
    version: int, records: list[ChunkRecord], findings: list[Finding], results: list[QuestionResult]
) -> RunReport:
    return RunReport(
        version=version,
        chunk_rows=len(records),
        findings=tuple(findings),
        results=tuple(results),
        scores=tuple(score(results)),
        records=tuple(records),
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
        lines.append(f"PASS: {len(report.warnings)} warning(s)")
    else:
        lines.append(f"FAIL: {len(report.failures)} failure(s), {len(report.warnings)} warning(s)")
    lines += [f"  {f.severity.upper()} [{f.check}] {f.message}" for f in report.findings]
    return "\n".join(lines)
