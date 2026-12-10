"""BM25 and dense retrieval over index records.

Both run over records exported from the index rather than through the store's
own search. The corpus is a few hundred chunks, so exact scoring is cheap, and
it keeps every step reproducible in the browser demo: LanceDB's full-text
tokenizer would have to be reimplemented in JavaScript to match it.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np

from retrieval_ci.records import ChunkRecord

TOKEN = re.compile(r"[a-z0-9]+(?:[.,/-][a-z0-9]+)*")
STOPWORDS = frozenset(
    "a an and are as at be by can do does for from how i if in is it its my of on or "
    "the to what when where which who will with you your".split()
)
BM25_K1 = 1.2
BM25_B = 0.75
# Scores are rounded before ranking so that last-bit differences between
# numeric libraries cannot reorder near-ties. Remaining ties go to chunk_id.
SCORE_DECIMALS = 6


def tokenize(text: str) -> list[str]:
    """Keeps identifiers whole: E-1020, 2,000 and 1.5 are single tokens."""
    return [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]


@dataclass(frozen=True)
class Hit:
    rank: int
    chunk_id: str
    doc_id: str
    doc_version: int
    section: str
    is_current: bool
    score: float
    # Whether the chunk text names its own section, as every chunk from a
    # correct chunker does: title on the first line, section heading on the second.
    carries_heading: bool


class Retriever:
    def __init__(self, records: list[ChunkRecord], current_only: bool = True):
        self._records = [r for r in records if r.is_current or not current_only]
        self._tokens = [tokenize(r.text) for r in self._records]
        self._term_counts = [Counter(t) for t in self._tokens]
        self._avg_len = (
            sum(len(t) for t in self._tokens) / len(self._tokens) if self._tokens else 0.0
        )
        doc_freq = Counter(term for counts in self._term_counts for term in counts)
        n = len(self._records)
        self._idf = {
            term: math.log((n - df + 0.5) / (df + 0.5) + 1.0) for term, df in doc_freq.items()
        }
        self._matrix = (
            np.stack([r.vector for r in self._records]) if self._records else np.zeros((0, 0))
        )

    def bm25(self, query: str, k: int) -> list[Hit]:
        terms = tokenize(query)
        scores = []
        for counts, tokens in zip(self._term_counts, self._tokens):
            norm = BM25_K1 * (1 - BM25_B + BM25_B * len(tokens) / self._avg_len)
            score = 0.0
            for term in terms:
                tf = counts.get(term, 0)
                if tf:
                    score += self._idf[term] * tf * (BM25_K1 + 1) / (tf + norm)
            scores.append(score)
        return self._top(scores, k, require_positive=True)

    def dense(self, query_vector: np.ndarray, k: int) -> list[Hit]:
        if not self._records:
            return []
        return self._top((self._matrix @ query_vector).tolist(), k, require_positive=False)

    def _top(self, scores: list[float], k: int, require_positive: bool) -> list[Hit]:
        ranked = sorted(
            (
                (round(score, SCORE_DECIMALS), record)
                for score, record in zip(scores, self._records)
                if score > 0 or not require_positive
            ),
            key=lambda pair: (-pair[0], pair[1].chunk_id),
        )
        return [
            Hit(
                rank=i + 1,
                chunk_id=r.chunk_id,
                doc_id=r.doc_id,
                doc_version=r.doc_version,
                section=r.section,
                is_current=r.is_current,
                score=score,
                carries_heading=r.text.split("\n", 2)[1:2] == [r.section],
            )
            for i, (score, r) in enumerate(ranked[:k])
        ]
