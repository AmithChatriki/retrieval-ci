"""The pinned embedding model.

Models are pinned to a Hugging Face commit, recorded in models.lock.json by
`retrieval-ci pin-model`. Without the pin, an upstream update to the model would
change every score and every CI verdict with no change in this repository.

Two models are pinned. `primary` builds the index. `fault` is used only by the
mixed_embed fault: a second model with the same 384 dimensions, so its vectors
fit the index and search without error, which is exactly what makes a
half-re-embedded index hard to notice.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

MODELS = {
    "primary": "sentence-transformers/all-MiniLM-L6-v2",
    "fault": "sentence-transformers/paraphrase-MiniLM-L6-v2",
}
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


def read_pin(role: str = "primary", lock_file: Path = LOCK_FILE) -> ModelPin:
    if not lock_file.exists():
        raise FileNotFoundError(
            f"{lock_file} not found. Run `retrieval-ci pin-model` once to record the model revisions."
        )
    data = json.loads(lock_file.read_text())
    if role not in data:
        raise KeyError(f"{lock_file} has no {role!r} model. Run `retrieval-ci pin-model` again.")
    return ModelPin(name=data[role]["name"], revision=data[role]["revision"])


def pin_models(lock_file: Path = LOCK_FILE) -> dict[str, ModelPin]:
    from huggingface_hub import HfApi

    api = HfApi()
    pins = {role: ModelPin(name, api.model_info(name).sha) for role, name in MODELS.items()}
    lock_file.write_text(
        json.dumps({r: {"name": p.name, "revision": p.revision} for r, p in pins.items()}, indent=2)
        + "\n"
    )
    return pins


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
