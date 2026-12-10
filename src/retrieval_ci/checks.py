"""Checks that decide whether an index update passes.

Every check returns findings rather than raising, so one run reports every
problem at once. A check that has nothing to inspect fails instead of passing:
an empty index contains no stale chunks, and that must not read as healthy.
"""

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from retrieval_ci.chunking import Chunk
from retrieval_ci.corpus import Document
from retrieval_ci.evaluate import METHODS, Outcome, QuestionResult
from retrieval_ci.labels import SEGMENTS, Question
from retrieval_ci.records import ChunkRecord

# A segment fails when this many of its questions go from hit to miss, and
# warns at one. Gates are whole questions: with about 20 questions a segment,
# one question is five percentage points, so a percentage would be a count anyway.
FLIPS_TO_FAIL = 2
MRR_DROP_TO_WARN = 0.05


@dataclass(frozen=True)
class Finding:
    check: str
    message: str
    severity: Literal["fail", "warn"] = "fail"


def check_preconditions(
    records: list[ChunkRecord],
    corpus: Mapping[str, Document],
    questions: list[Question],
    results: list[QuestionResult],
) -> list[Finding]:
    findings = []
    if not records:
        findings.append(Finding("preconditions", "the index is empty"))
    indexed = {r.doc_id for r in records if r.is_current}
    for doc_id in sorted(corpus.keys() - indexed):
        findings.append(Finding("preconditions", f"{doc_id} is in the corpus but has no current chunks"))
    ran = {(r.question_id, r.method) for r in results}
    for question in questions:
        for method in METHODS:
            if (question.id, method) not in ran:
                findings.append(Finding("preconditions", f"{question.id} did not run with {method}"))
    return findings


def check_current_versions(records: list[ChunkRecord], corpus: Mapping[str, Document]) -> list[Finding]:
    """Invariant: each document has exactly one current version, the one in the corpus."""
    current: dict[str, set[int]] = defaultdict(set)
    for r in records:
        if r.is_current:
            current[r.doc_id].add(r.doc_version)

    findings = []
    for doc_id, versions in sorted(current.items()):
        if doc_id not in corpus:
            findings.append(
                Finding("current_versions", f"{doc_id} is not in the corpus but has current chunks")
            )
        elif versions != {corpus[doc_id].doc_version}:
            findings.append(
                Finding(
                    "current_versions",
                    f"{doc_id} has current chunks for versions {sorted(versions)}; "
                    f"the corpus is at version {corpus[doc_id].doc_version}",
                )
            )
    return findings


def check_stale_results(results: list[QuestionResult], corpus: Mapping[str, Document]) -> list[Finding]:
    """No retired version or deleted document may appear in any top 5."""
    findings = []
    for r in results:
        for hit in r.hits:
            doc = corpus.get(hit.doc_id)
            if doc is None:
                reason = "a deleted document"
            elif hit.doc_version != doc.doc_version:
                reason = f"version {hit.doc_version}, retired by version {doc.doc_version}"
            else:
                continue
            findings.append(
                Finding(
                    "stale_results",
                    f"{r.question_id} ({r.method}) rank {hit.rank}: {hit.chunk_id} is {reason}",
                )
            )
    return findings


def check_embedding_model(records: list[ChunkRecord]) -> list[Finding]:
    """Invariant: every current chunk was embedded by the same model.

    Read from the recorded model id, not the vector length: two models with the
    same dimension fit the same index and search without error.
    """
    by_model: dict[str, set[str]] = defaultdict(set)
    for r in records:
        if r.is_current:
            by_model[r.embed_model_id].add(r.doc_id)
    if len(by_model) <= 1:
        return []
    parts = "; ".join(
        f"{model}: {len(docs)} documents, such as {sorted(docs)[0]}" for model, docs in sorted(by_model.items())
    )
    return [Finding("embedding_model", f"current chunks come from {len(by_model)} models: {parts}")]


def check_against_rebuild(
    updated: list[ChunkRecord], rebuilt: list[ChunkRecord], touched: set[str]
) -> list[Finding]:
    """Invariant: for every document the update added, edited or deleted, the
    updated index holds exactly what a clean rebuild of the same corpus holds.

    Unchanged documents are left out: the update did not touch them, and a
    change that needs every document re-indexed is a separate decision.
    """
    def current(records: list[ChunkRecord]) -> dict[str, set[tuple[str, str, str]]]:
        rows: dict[str, set[tuple[str, str, str]]] = defaultdict(set)
        for r in records:
            if r.is_current and r.doc_id in touched:
                rows[r.doc_id].add((r.chunk_id, r.content_hash, r.embed_model_id))
        return rows

    got, want = current(updated), current(rebuilt)
    findings = []
    for doc_id in sorted(touched):
        extra, missing = got[doc_id] - want[doc_id], want[doc_id] - got[doc_id]
        if extra or missing:
            findings.append(
                Finding(
                    "against_rebuild",
                    f"{doc_id}: {len(extra)} current chunk(s) not in a clean rebuild, "
                    f"{len(missing)} chunk(s) from the rebuild missing",
                )
            )
    return findings


def check_flips(base: "list[Outcome] | list[QuestionResult]", head: list[QuestionResult]) -> list[Finding]:
    """Questions that hit at k=5 on the base index and miss on the updated one.

    Only questions answerable in both versions are compared: a question whose
    answer was withdrawn is not a regression.
    """
    base_by_key = {(r.question_id, r.method): r for r in base}
    flips: dict[tuple[str, str], list[str]] = defaultdict(list)
    mrr: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for r in head:
        b = base_by_key.get((r.question_id, r.method))
        if b is None or not b.answerable or not r.answerable:
            continue
        mrr[(r.method, r.segment)].append(
            (1 / b.hit_rank if b.hit_rank else 0.0, 1 / r.hit_rank if r.hit_rank else 0.0)
        )
        if b.hit_rank is not None and r.hit_rank is None:
            flips[(r.method, r.segment)].append(r.question_id)

    findings = []
    for method in METHODS:
        for segment in SEGMENTS:
            ids = flips.get((method, segment), [])
            if ids:
                findings.append(
                    Finding(
                        "flips",
                        f"{method} {segment}: {len(ids)} question(s) went from hit to miss: {', '.join(ids)}",
                        "fail" if len(ids) >= FLIPS_TO_FAIL else "warn",
                    )
                )
            pairs = mrr.get((method, segment), [])
            if pairs:
                drop = (sum(b for b, _ in pairs) - sum(h for _, h in pairs)) / len(pairs)
                if drop > MRR_DROP_TO_WARN:
                    findings.append(
                        Finding("mrr", f"{method} {segment}: MRR fell by {drop:.3f}", "warn")
                    )
    return findings


Chunker = Callable[[Document], list[Chunk]]


def chunking_changes(
    base: Mapping[str, Document], base_chunks: Mapping[str, tuple[str, ...]], head_chunker: Chunker
) -> list[str]:
    """Articles of the base corpus that the head's code chunks differently.

    `base_chunks` is how the base's code chunked each article, recorded in the
    base snapshot by that code.
    """
    return sorted(
        doc_id for doc_id, doc in base.items()
        if tuple(c.text for c in head_chunker(doc)) != base_chunks.get(doc_id)
    )


def check_chunker_drift(
    base: Mapping[str, Document], base_chunks: Mapping[str, tuple[str, ...]], head_chunker: Chunker
) -> list[Finding]:
    """The same text must chunk the same way before and after the change.

    An incremental update re-chunks only the articles it touches, so a new
    chunker leaves the index split between old and new chunking, and the
    questions rarely notice: the prose around a mangled table still ranks.
    A chunker change needs a deliberate full reindex, so the CI stops it here.
    """
    changed = chunking_changes(base, base_chunks, head_chunker)
    if not changed:
        return []
    return [
        Finding(
            "chunker_drift",
            f"the change chunks {len(changed)} unchanged base article(s) differently, "
            f"such as {', '.join(changed[:3])}; a new chunker needs a full reindex, not an incremental update",
        )
    ]
