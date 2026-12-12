"""The row stored in the index for each chunk.

Checks and retrieval work on these plain records, never on store calls, so the
same logic runs against LanceDB in CI and against a JSON export in the browser.
"""

import hashlib
from dataclasses import dataclass, field

import numpy as np

from retrieval_ci.chunking import Chunk


@dataclass(frozen=True)
class ChunkRecord:
    chunk_id: str
    doc_id: str
    doc_version: int
    section: str
    text: str
    content_hash: str
    embed_model_id: str
    is_current: bool
    vector: np.ndarray = field(compare=False, repr=False)
    # People a chunk mentions, for erasure in later projects. A list, because
    # one support ticket can name two customers. This corpus has none.
    subject_ids: tuple[str, ...] = ()


def chunk_id(doc_id: str, doc_version: int, ordinal: int) -> str:
    return f"{doc_id}@{doc_version}#{ordinal:02d}"


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def to_record(chunk: Chunk, vector: np.ndarray, embed_model_id: str) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=chunk_id(chunk.doc_id, chunk.doc_version, chunk.ordinal),
        doc_id=chunk.doc_id,
        doc_version=chunk.doc_version,
        section=chunk.section,
        text=chunk.text,
        content_hash=content_hash(chunk.text),
        embed_model_id=embed_model_id,
        is_current=True,
        vector=vector,
    )
