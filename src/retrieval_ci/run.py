"""Build indexes the way production would and run every check against them.

A check of an update has two sides. The base side indexes the base corpus with
the base's code and records what the questions scored and how each article was
chunked: a `BaseState`. In CI that side runs from a checkout of the merge base
and is saved as JSON, so a bug in the head's code cannot leak into the baseline
it is judged against. The head side loads that state as its starting index,
applies the update with the head's code, and runs every check.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np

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
from retrieval_ci.evaluate import Outcome, QuestionResult, SegmentScore, run_questions, score
from retrieval_ci.index import Index, MemoryIndex, current_versions
from retrieval_ci.ingest import AddChunks, Fault, plan_rebuild, plan_update
from retrieval_ci.labels import Question
from retrieval_ci.records import ChunkRecord

IndexFactory = Callable[[str], Index]
# Format 2 stores `subject_ids` as a list. CI loads a snapshot written by the
# base's code, so the head must still read format 1 until main is on format 2.
SNAPSHOT_FORMAT = 2


@dataclass(frozen=True)
class BaseState:
    version: int
    records: tuple[ChunkRecord, ...]
    outcomes: tuple[Outcome, ...]
    chunks: Mapping[str, tuple[str, ...]]


def build_base(
    corpus: Mapping[str, Document], version: int, questions: list[Question], embedder: Embedder
) -> BaseState:
    index = MemoryIndex()
    index.apply(plan_rebuild(corpus, embedder))
    records = index.records()
    results = run_questions(records, questions, corpus, version, embedder)
    return BaseState(
        version=version,
        records=tuple(records),
        outcomes=tuple(r.outcome for r in results),
        chunks={d: tuple(c.text for c in chunk_document(doc)) for d, doc in corpus.items()},
    )


def save_base(state: BaseState, path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "format": SNAPSHOT_FORMAT,
                "version": state.version,
                "records": [
                    {**{k: v for k, v in r.__dict__.items() if k != "vector"}, "vector": r.vector.tolist()}
                    for r in state.records
                ],
                "outcomes": [o.__dict__ for o in state.outcomes],
                "chunks": {d: list(texts) for d, texts in state.chunks.items()},
            }
        )
    )


def load_base(path: Path) -> BaseState:
    data = json.loads(path.read_text())
    if data["format"] not in (1, SNAPSHOT_FORMAT):
        raise ValueError(f"{path}: snapshot format {data['format']} is not {SNAPSHOT_FORMAT}")
    return BaseState(
        version=data["version"],
        records=tuple(_record(r) for r in data["records"]),
        outcomes=tuple(Outcome(**o) for o in data["outcomes"]),
        chunks={d: tuple(texts) for d, texts in data["chunks"].items()},
    )


def _record(row: dict) -> ChunkRecord:
    fields = {k: v for k, v in row.items() if k != "subject_id"}
    if "subject_id" in row:
        fields["subject_ids"] = () if row["subject_id"] is None else (row["subject_id"],)
    return ChunkRecord(
        **{
            **fields,
            "subject_ids": tuple(fields.get("subject_ids", ())),
            "vector": np.asarray(row["vector"], dtype=np.float32),
        }
    )


@dataclass(frozen=True)
class RunReport:
    version: int
    chunk_rows: int
    findings: tuple[Finding, ...]
    results: tuple[QuestionResult, ...]
    scores: tuple[SegmentScore, ...]
    records: tuple[ChunkRecord, ...]
    base_scores: tuple[SegmentScore, ...] = ()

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


def head_chunker(faults: frozenset[Fault]):
    """The head's chunking code. In the evaluation it differs from the base's
    only by the table_split fault."""
    split = Fault.TABLE_SPLIT in faults
    return lambda doc: chunk_document(doc, split_tables=split)


def check_update(
    new_index: IndexFactory,
    base: BaseState,
    base_corpus: Mapping[str, Document],
    head: Mapping[str, Document],
    head_version: int,
    questions: list[Question],
    embedder: Embedder,
    faults: frozenset[Fault] = frozenset(),
    fault_embedder: Embedder | None = None,
) -> RunReport:
    """Replay a corpus change the way production applies it: start from the
    base index, update it incrementally with the head's code, and compare it
    with a clean rebuild of the head corpus by the same code."""
    index = new_index("updated")
    index.apply([AddChunks(base.records)])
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
    base_versions = current_versions(list(base.records))
    touched = {
        d for d in base_versions.keys() | head.keys()
        if d not in base_versions or d not in head or base_versions[d] != head[d].doc_version
    }
    findings = (
        check_preconditions(records, head, questions, results)
        + check_current_versions(records, head)
        + check_embedding_model(records)
        + check_against_rebuild(records, rebuilt.records(), touched)
        + check_chunker_drift(base_corpus, base.chunks, head_chunker(faults))
        + check_stale_results(results, head)
        + check_flips(list(base.outcomes), results)
    )
    return _report(head_version, records, findings, results, tuple(score(list(base.outcomes))))


def _report(
    version: int,
    records: list[ChunkRecord],
    findings: list[Finding],
    results: list[QuestionResult],
    base_scores: tuple[SegmentScore, ...] = (),
) -> RunReport:
    return RunReport(
        version=version,
        chunk_rows=len(records),
        findings=tuple(findings),
        results=tuple(results),
        scores=tuple(score(results)),
        records=tuple(records),
        base_scores=base_scores,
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
