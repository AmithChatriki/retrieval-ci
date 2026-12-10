import hashlib
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from retrieval_ci.embedding import LOCK_FILE, SentenceTransformerEmbedder, read_pin
from retrieval_ci.gitcorpus import export_corpus
from retrieval_ci.retrieval import tokenize

REPO = Path(__file__).resolve().parents[1]
# Tests run against corpus v1 as tagged, whatever version the working tree is at.
CORPUS = export_corpus(REPO, "v1", Path(tempfile.mkdtemp(prefix="retrieval-ci-v1-")))
QUESTIONS = REPO / "eval" / "labels" / "questions.jsonl"


class HashingEmbedder:
    """Deterministic stand-in for the real model: hashed bag of tokens.

    Good enough to exercise ingest and checks without downloading weights.
    Retrieval quality is measured only with the real model.
    """

    model_id = "test/hashing-64"
    dims = 64

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dims), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in tokenize(text):
                bucket = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dims
                out[row, bucket] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)


@pytest.fixture(scope="session")
def hashing_embedder() -> HashingEmbedder:
    return HashingEmbedder()


@pytest.fixture(scope="session")
def model_embedder() -> SentenceTransformerEmbedder:
    lock = REPO / LOCK_FILE
    if not lock.exists():
        pytest.skip("models.lock.json not found; run `retrieval-ci pin-model` first")
    return SentenceTransformerEmbedder(read_pin(lock))


def copy_corpus(tmp_path: Path) -> Path:
    target = tmp_path / "corpus"
    shutil.copytree(CORPUS, target)
    return target


def raise_lite_daily_limit(corpus_dir: Path) -> None:
    """The kind of edit v3 makes: one figure in a table changes, the version goes up."""
    path = corpus_dir / "lite-limits.md"
    text = path.read_text()
    edited = text.replace("doc_version: 1", "doc_version: 2").replace(
        "| Total spent in a day | ₹2,000 |", "| Total spent in a day | ₹5,000 |"
    )
    assert edited != text
    path.write_text(edited)
