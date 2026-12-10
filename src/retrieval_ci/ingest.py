"""Turn a corpus into index operations.

Ingest never touches a store directly. It returns a list of operations, and an
index applies them. This keeps the logic that decides what changes, where the
bugs live, separate from the store that carries it out, and lets the same plan
run against LanceDB and against the in-memory index used by the demo.

Two paths exist, as in a production pipeline: `plan_rebuild` builds everything
from scratch, `plan_update` brings an existing index up to date with the
corpus. Faults are injected only into the update path, because that is where
these bugs occur in practice: the bulk loader is right, the incremental job
drifts.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from retrieval_ci.chunking import chunk_document
from retrieval_ci.corpus import Document
from retrieval_ci.embedding import Embedder
from retrieval_ci.records import ChunkRecord, to_record


class Fault(Enum):
    NO_RETIRE = "no_retire"


@dataclass(frozen=True)
class AddChunks:
    records: tuple[ChunkRecord, ...]


@dataclass(frozen=True)
class RetireOldVersions:
    """Mark every row of the document that is not `current_version` as not current."""

    doc_id: str
    current_version: int


@dataclass(frozen=True)
class DeleteDocument:
    doc_id: str


Operation = AddChunks | RetireOldVersions | DeleteDocument


def _embed_documents(docs: list[Document], embedder: Embedder) -> AddChunks:
    chunks = [chunk for doc in docs for chunk in chunk_document(doc)]
    if not chunks:
        return AddChunks(records=())
    vectors = embedder.embed([c.text for c in chunks])
    return AddChunks(
        records=tuple(to_record(c, v, embedder.model_id) for c, v in zip(chunks, vectors))
    )


def plan_rebuild(corpus: Mapping[str, Document], embedder: Embedder) -> list[Operation]:
    return [_embed_documents(list(corpus.values()), embedder)]


def plan_update(
    indexed_versions: Mapping[str, int],
    corpus: Mapping[str, Document],
    embedder: Embedder,
    faults: frozenset[Fault] = frozenset(),
) -> list[Operation]:
    """`indexed_versions` maps each doc_id in the index to its current version."""
    changed = [
        doc
        for doc_id, doc in sorted(corpus.items())
        if indexed_versions.get(doc_id) != doc.doc_version
    ]
    operations: list[Operation] = [_embed_documents(changed, embedder)]

    for doc in changed:
        if doc.doc_id in indexed_versions and Fault.NO_RETIRE not in faults:
            operations.append(RetireOldVersions(doc.doc_id, doc.doc_version))

    for doc_id in sorted(indexed_versions.keys() - corpus.keys()):
        operations.append(DeleteDocument(doc_id))

    return operations
