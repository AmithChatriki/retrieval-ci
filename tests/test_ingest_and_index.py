from dataclasses import replace

from retrieval_ci.checks import check_current_versions
from retrieval_ci.corpus import load_corpus
from retrieval_ci.index import LanceIndex, MemoryIndex, current_versions
from retrieval_ci.ingest import AddChunks, DeleteDocument, Fault, plan_rebuild, plan_update

from conftest import CORPUS, copy_corpus, raise_lite_daily_limit


def _fields(records):
    return [(r.chunk_id, r.doc_version, r.is_current, r.content_hash, r.embed_model_id) for r in records]


def _index_v1(embedder):
    index = MemoryIndex()
    index.apply(plan_rebuild(load_corpus(CORPUS), embedder))
    return index


def test_update_from_an_empty_index_matches_a_rebuild(hashing_embedder):
    corpus = load_corpus(CORPUS)
    rebuilt = _index_v1(hashing_embedder)
    updated = MemoryIndex()
    updated.apply(plan_update({}, corpus, hashing_embedder))
    assert _fields(updated.records()) == _fields(rebuilt.records())


def test_unchanged_corpus_produces_no_changes(hashing_embedder):
    index = _index_v1(hashing_embedder)
    before = _fields(index.records())
    index.apply(plan_update(current_versions(index.records()), load_corpus(CORPUS), hashing_embedder))
    assert _fields(index.records()) == before


def test_edited_document_retires_its_old_version(tmp_path, hashing_embedder):
    head = copy_corpus(tmp_path)
    raise_lite_daily_limit(head)
    index = _index_v1(hashing_embedder)

    index.apply(plan_update(current_versions(index.records()), load_corpus(head), hashing_embedder))

    lite = [r for r in index.records() if r.doc_id == "lite-limits"]
    assert {(r.doc_version, r.is_current) for r in lite} == {(1, False), (2, True)}
    assert check_current_versions(index.records(), load_corpus(head)) == []


def test_no_retire_fault_leaves_two_current_versions(tmp_path, hashing_embedder):
    head = copy_corpus(tmp_path)
    raise_lite_daily_limit(head)
    index = _index_v1(hashing_embedder)

    index.apply(
        plan_update(
            current_versions(index.records()), load_corpus(head), hashing_embedder,
            faults=frozenset({Fault.NO_RETIRE}),
        )
    )

    findings = check_current_versions(index.records(), load_corpus(head))
    assert [f.message for f in findings] == [
        "lite-limits has current chunks for versions [1, 2]; the corpus is at version 2"
    ]


def test_deleted_document_loses_every_row(tmp_path, hashing_embedder):
    head = copy_corpus(tmp_path)
    (head / "referral-terms.md").unlink()
    index = _index_v1(hashing_embedder)

    operations = plan_update(current_versions(index.records()), load_corpus(head), hashing_embedder)
    index.apply(operations)

    assert DeleteDocument("referral-terms") in operations
    assert not [r for r in index.records() if r.doc_id == "referral-terms"]


def test_lance_and_memory_indexes_hold_the_same_records(tmp_path, hashing_embedder):
    head = copy_corpus(tmp_path)
    raise_lite_daily_limit(head)
    (head / "referral-terms.md").unlink()
    base, edited = load_corpus(CORPUS), load_corpus(head)

    memory, lance = MemoryIndex(), LanceIndex(tmp_path / "lance")
    for index in (memory, lance):
        index.apply(plan_rebuild(base, hashing_embedder))
        index.apply(plan_update(current_versions(index.records()), edited, hashing_embedder))

    assert _fields(lance.records()) == _fields(memory.records())


def test_subject_ids_survive_a_round_trip_through_lancedb(tmp_path, hashing_embedder):
    # A ticket can name two customers, so the column holds a list; an empty
    # list must come back empty, not as None.
    records = _index_v1(hashing_embedder).records()[:3]
    tagged = [
        replace(records[0], subject_ids=("subj-a",)),
        replace(records[1], subject_ids=("subj-a", "subj-b")),
        records[2],
    ]
    lance = LanceIndex(tmp_path / "lance")
    lance.apply([AddChunks(records=tuple(tagged))])

    assert [r.subject_ids for r in lance.records()] == [("subj-a",), ("subj-a", "subj-b"), ()]
