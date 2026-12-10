"""The pinned embedding model.

The model is pinned to a Hugging Face commit, recorded in models.lock.json by
`retrieval-ci pin-model`. Without the pin, an upstream update to the model would
change every score and every CI verdict with no change in this repository.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
LOCK_FILE = Path("models.lock.json")


class Embedder(Protocol):
    model_id: str

    def embed(self, texts: list[str]) -> np.ndarray:
        """Unit-length vectors, one row per text."""
        ...


@dataclass(frozen=True)
class ModelPin:
    name: str
    revision: str

    @property
    def model_id(self) -> str:
        return f"{self.name}@{self.revision[:12]}"


def read_pin(lock_file: Path = LOCK_FILE) -> ModelPin:
    if not lock_file.exists():
        raise FileNotFoundError(
            f"{lock_file} not found. Run `retrieval-ci pin-model` once to record the model revision."
        )
    data = json.loads(lock_file.read_text())
    return ModelPin(name=data["name"], revision=data["revision"])


def pin_model(name: str = DEFAULT_MODEL, lock_file: Path = LOCK_FILE) -> ModelPin:
    from huggingface_hub import HfApi

    pin = ModelPin(name=name, revision=HfApi().model_info(name).sha)
    lock_file.write_text(json.dumps({"name": pin.name, "revision": pin.revision}, indent=2) + "\n")
    return pin


class SentenceTransformerEmbedder:
    def __init__(self, pin: ModelPin):
        from sentence_transformers import SentenceTransformer

        self.model_id = pin.model_id
        # CPU only: GPU kernels can differ in the last bits between runs, and a
        # CI verdict has to come out the same every time.
        self._model = SentenceTransformer(pin.name, revision=pin.revision, device="cpu")
        # A CI run indexes the same chunks up to three times, so vectors are
        # reused by content within a run.
        self._cache: dict[str, np.ndarray] = {}

    def embed(self, texts: list[str]) -> np.ndarray:
        missing = list(dict.fromkeys(t for t in texts if t not in self._cache))
        if missing:
            vectors = self._model.encode(
                missing, batch_size=32, normalize_embeddings=True, convert_to_numpy=True
            )
            self._cache.update(zip(missing, vectors.astype(np.float32)))
        return np.stack([self._cache[t] for t in texts])
