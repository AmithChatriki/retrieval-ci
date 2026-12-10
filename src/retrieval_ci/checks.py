"""Checks that decide whether an index update passes.

Every check returns findings rather than raising, so one run reports every
problem at once. A check that has nothing to inspect fails instead of passing:
an empty index contains no stale chunks, and that must not read as healthy.
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from retrieval_ci.corpus import Document
from retrieval_ci.evaluate import METHODS, QuestionResult
from retrieval_ci.labels import Question
from retrieval_ci.records import ChunkRecord


@dataclass(frozen=True)
class Finding:
    check: str
    message: str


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
