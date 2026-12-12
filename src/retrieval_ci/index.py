"""Indexes that apply ingest operations.

`LanceIndex` is the store the CI runs against. `MemoryIndex` holds the same
records in a list; it backs the browser demo's export and the unit tests. A
test applies the same operations to both and expects the same records.
"""

from dataclasses import replace
from pathlib import Path
from typing import Protocol

import lancedb
import numpy as np
import pyarrow as pa

from retrieval_ci.ingest import AddChunks, DeleteDocument, Operation, RetireOldVersions
from retrieval_ci.records import ChunkRecord

TABLE = "chunks"


class Index(Protocol):
    def apply(self, operations: list[Operation]) -> None: ...

    def records(self) -> list[ChunkRecord]: ...


def current_versions(records: list[ChunkRecord]) -> dict[str, int]:
    """The version an update should compare against, per document.

    If a broken update left two current versions, the highest wins, which is
    what an incremental job reading its own index would see.
    """
    versions: dict[str, int] = {}
    for r in records:
        if r.is_current:
            versions[r.doc_id] = max(r.doc_version, versions.get(r.doc_id, r.doc_version))
    return versions


class MemoryIndex:
    def __init__(self) -> None:
        self._records: dict[str, ChunkRecord] = {}

    def apply(self, operations: list[Operation]) -> None:
        for op in operations:
            match op:
                case AddChunks(records=records):
                    for r in records:
                        self._records[r.chunk_id] = r
                case RetireOldVersions(doc_id=doc_id, current_version=keep):
                    for cid, r in list(self._records.items()):
                        if r.doc_id == doc_id and r.doc_version != keep and r.is_current:
                            self._records[cid] = replace(r, is_current=False)
                case DeleteDocument(doc_id=doc_id):
                    self._records = {
                        cid: r for cid, r in self._records.items() if r.doc_id != doc_id
                    }

    def records(self) -> list[ChunkRecord]:
        return sorted(self._records.values(), key=lambda r: r.chunk_id)


class LanceIndex:
    def __init__(self, path: Path) -> None:
        self._db = lancedb.connect(str(path))
        self._table = self._db.open_table(TABLE) if self._db.table_exists([TABLE]) else None

    def apply(self, operations: list[Operation]) -> None:
        for op in operations:
            match op:
                case AddChunks(records=records) if records:
                    rows = pa.Table.from_pylist(
                        [to_row(r) for r in records], schema=schema(len(records[0].vector))
                    )
                    if self._table is None:
                        self._table = self._db.create_table(TABLE, data=rows)
                    else:
                        self._table.add(rows)
                case RetireOldVersions(doc_id=doc_id, current_version=keep) if self._table:
                    self._table.update(
                        where=f"doc_id = '{doc_id}' AND doc_version != {keep}",
                        values={"is_current": False},
                    )
                case DeleteDocument(doc_id=doc_id) if self._table:
                    self._table.delete(f"doc_id = '{doc_id}'")

    def records(self) -> list[ChunkRecord]:
        if self._table is None:
            return []
        rows = self._table.to_arrow().to_pylist()
        return sorted((from_row(row) for row in rows), key=lambda r: r.chunk_id)


# The row conversion is public so a project that reads this table directly,
# such as one that searches every stored version, decodes rows the same way.
def schema(dim: int) -> pa.Schema:
    return pa.schema(
        [
            ("chunk_id", pa.string()),
            ("doc_id", pa.string()),
            ("doc_version", pa.int32()),
            ("section", pa.string()),
            ("text", pa.string()),
            ("content_hash", pa.string()),
            ("embed_model_id", pa.string()),
            ("is_current", pa.bool_()),
            ("subject_ids", pa.list_(pa.string())),
            ("vector", pa.list_(pa.float32(), dim)),
        ]
    )


def to_row(r: ChunkRecord) -> dict:
    return {
        "chunk_id": r.chunk_id,
        "doc_id": r.doc_id,
        "doc_version": r.doc_version,
        "section": r.section,
        "text": r.text,
        "content_hash": r.content_hash,
        "embed_model_id": r.embed_model_id,
        "is_current": r.is_current,
        "subject_ids": list(r.subject_ids),
        "vector": r.vector.tolist(),
    }


def from_row(row: dict) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=row["chunk_id"],
        doc_id=row["doc_id"],
        doc_version=row["doc_version"],
        section=row["section"],
        text=row["text"],
        content_hash=row["content_hash"],
        embed_model_id=row["embed_model_id"],
        is_current=row["is_current"],
        vector=np.asarray(row["vector"], dtype=np.float32),
        subject_ids=tuple(row["subject_ids"]),
    )
