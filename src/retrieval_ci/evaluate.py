"""Run the labeled questions against an index and score the results."""

from collections.abc import Mapping
from dataclasses import dataclass

from retrieval_ci.corpus import Document
from retrieval_ci.embedding import Embedder
from retrieval_ci.labels import SEGMENTS, Expectation, Question
from retrieval_ci.records import ChunkRecord
from retrieval_ci.retrieval import Hit, Retriever

TOP_K = 5
METHODS = ("bm25", "dense")


@dataclass(frozen=True)
class Outcome:
    """What a question scored, without the hits: enough to compare against later.
    This is what the base snapshot stores."""

    question_id: str
    segment: str
    method: str
    answerable: bool
    hit_rank: int | None


@dataclass(frozen=True)
class QuestionResult:
    question_id: str
    segment: str
    method: str
    expected: tuple[Expectation, ...]
    hits: tuple[Hit, ...]
    # Rank of the first chunk from an expected section at the document's
    # current version. An older version of the right section is a miss: it
    # holds the old answer. For context questions the chunk must also carry its
    # section heading, since their answers mean nothing without it.
    hit_rank: int | None

    @property
    def answerable(self) -> bool:
        return bool(self.expected)

    @property
    def outcome(self) -> Outcome:
        return Outcome(self.question_id, self.segment, self.method, self.answerable, self.hit_rank)


def run_questions(
    records: list[ChunkRecord],
    questions: list[Question],
    corpus: Mapping[str, Document],
    version: int,
    embedder: Embedder,
    current_only: bool = True,
) -> list[QuestionResult]:
    """`current_only=False` is the no_current_filter fault in the query path."""
    retriever = Retriever(records, current_only=current_only)
    query_vectors = embedder.embed([q.text for q in questions])
    results = []
    for question, vector in zip(questions, query_vectors):
        expected = question.expected_at(version)
        for method in METHODS:
            hits = retriever.bm25(question.text, TOP_K) if method == "bm25" else retriever.dense(vector, TOP_K)
            results.append(
                QuestionResult(
                    question_id=question.id,
                    segment=question.segment,
                    method=method,
                    expected=expected,
                    hits=tuple(hits),
                    hit_rank=_hit_rank(hits, expected, corpus, question.segment == "context"),
                )
            )
    return results


def _hit_rank(
    hits: list[Hit],
    expected: tuple[Expectation, ...],
    corpus: Mapping[str, Document],
    needs_heading: bool,
) -> int | None:
    wanted = {(e.doc_id, e.section) for e in expected}
    for hit in hits:
        doc = corpus.get(hit.doc_id)
        if (
            doc
            and (hit.doc_id, hit.section) in wanted
            and hit.doc_version == doc.doc_version
            and (hit.carries_heading or not needs_heading)
        ):
            return hit.rank
    return None


@dataclass(frozen=True)
class SegmentScore:
    method: str
    segment: str
    questions: int
    hit_at_1: int
    hit_at_5: int
    mrr: float


def score(results: "list[QuestionResult] | list[Outcome]") -> list[SegmentScore]:
    """Counts, not rates: with a few dozen questions a segment, counts are what the gates use."""
    scores = []
    for method in METHODS:
        for segment in SEGMENTS:
            answerable = [
                r for r in results if r.method == method and r.segment == segment and r.answerable
            ]
            if not answerable:
                continue
            ranks = [r.hit_rank for r in answerable]
            scores.append(
                SegmentScore(
                    method=method,
                    segment=segment,
                    questions=len(answerable),
                    hit_at_1=sum(1 for rank in ranks if rank == 1),
                    hit_at_5=sum(1 for rank in ranks if rank is not None),
                    mrr=sum(1 / rank for rank in ranks if rank) / len(ranks),
                )
            )
    return scores
