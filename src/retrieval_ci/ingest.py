"""Turn a corpus into index operations.

Ingest never touches a store directly. It returns a list of operations, and an
index applies them. This keeps the logic that decides what changes, where the
bugs live, separate from the store that carries it out, and lets the same plan
run against LanceDB and against the in-memory index used by the demo.

Two paths exist, as in a production pipeline: `plan_rebuild` builds everything
from scratch, `plan_update` brings an existing index up to date with the
corpus. Most faults live only in the update path, because that is where these
bugs occur in practice: the bulk loader is right, the incremental job drifts.
TABLE_SPLIT is the exception. It is a bug in the chunker, which both paths
share, so a clean rebuild reproduces it and only the questions can catch it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from retrieval_ci.chunking import chunk_document
from retrieval_ci.corpus import Document
from retrieval_ci.embedding import Embedder
from retrieval_ci.records import ChunkRecord, to_record


class Fault(Enum):
    # The update writes a new version of a document and leaves the old one current.
    NO_RETIRE = "no_retire"
    # The update drops a deleted document from the source list but keeps its chunks.
    ORPHAN_ON_DELETE = "orphan_on_delete"
    # The update embeds changed chunks with a second model of the same dimension.
    MIXED_EMBED = "mixed_embed"
    # The query path forgets the is_current filter. The index itself is correct.
    NO_CURRENT_FILTER = "no_current_filter"
    # The chunker emits table rows on their own, without title, heading or header row.
    TABLE_SPLIT = "table_split"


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


def _embed_documents(docs: list[Document], embedder: Embedder, split_tables: bool) -> AddChunks:
    chunks = [chunk for doc in docs for chunk in chunk_document(doc, split_tables)]
    if not chunks:
        return AddChunks(records=())
    vectors = embedder.embed([c.text for c in chunks])
    return AddChunks(
        records=tuple(to_record(c, v, embedder.model_id) for c, v in zip(chunks, vectors))
    )


def plan_rebuild(
    corpus: Mapping[str, Document], embedder: Embedder, faults: frozenset[Fault] = frozenset()
) -> list[Operation]:
    return [_embed_documents(list(corpus.values()), embedder, Fault.TABLE_SPLIT in faults)]


def plan_update(
    indexed_versions: Mapping[str, int],
    corpus: Mapping[str, Document],
    embedder: Embedder,
    faults: frozenset[Fault] = frozenset(),
    fault_embedder: Embedder | None = None,
) -> list[Operation]:
    """`indexed_versions` maps each doc_id in the index to its current version.

    `fault_embedder` is the second model used by MIXED_EMBED.
    """
    changed = [
        doc
        for doc_id, doc in sorted(corpus.items())
        if indexed_versions.get(doc_id) != doc.doc_version
    ]
    if Fault.MIXED_EMBED in faults and fault_embedder is None:
        raise ValueError("the mixed_embed fault needs a fault_embedder")
    update_embedder = fault_embedder if Fault.MIXED_EMBED in faults else embedder
    operations: list[Operation] = [
        _embed_documents(changed, update_embedder, Fault.TABLE_SPLIT in faults)
    ]

    for doc in changed:
        if doc.doc_id not in indexed_versions and Fault.NO_RETIRE not in faults:
            operations.append(RetireOldVersions(doc.doc_id, doc.doc_version))

    if Fault.ORPHAN_ON_DELETE not in faults:
        for doc_id in sorted(indexed_versions.keys() - corpus.keys()):
            operations.append(DeleteDocument(doc_id))

    return operations
