"""Each fault does exactly the damage it is meant to, and nothing else."""

from retrieval_ci.chunking import chunk_document
from retrieval_ci.index import MemoryIndex, current_versions
from retrieval_ci.ingest import Fault, plan_rebuild, plan_update


def _update(versions, embedder, base, head, faults, fault_embedder=None):
    index = MemoryIndex()
    index.apply(plan_rebuild(versions[base], embedder))
    index.apply(
        plan_update(current_versions(index.records()), versions[head], embedder, faults, fault_embedder)
    )
    return index.records()


def test_orphan_on_delete_keeps_every_chunk_of_the_withdrawn_offers(versions, hashing_embedder):
    clean = _update(versions, hashing_embedder, 3, 4, frozenset())
    faulty = _update(versions, hashing_embedder, 3, 4, frozenset({Fault.ORPHAN_ON_DELETE}))
    withdrawn = {"cashback-terms", "referral-terms", "welcome-offer-terms"}
    assert not [r for r in clean if r.doc_id in withdrawn]
    assert {r.doc_id for r in faulty if r.doc_id in withdrawn and r.is_current} == withdrawn


def test_mixed_embed_uses_the_second_model_only_for_changed_documents(
    versions, hashing_embedder, hashing_fault_embedder
):
    records = _update(
        versions, hashing_embedder, 2, 3, frozenset({Fault.MIXED_EMBED}), hashing_fault_embedder
    )
    by_model = {}
    for r in records:
        if r.is_current:
            by_model.setdefault(r.embed_model_id, set()).add(r.doc_id)
    assert by_model[hashing_fault_embedder.model_id] == {
        "card-fees", "lite-limits", "schedule-of-charges", "wallet-to-bank-transfer"
    }
    assert len(next(iter(records)).vector) == hashing_fault_embedder.dims


def test_table_split_emits_rows_without_their_header_or_heading(versions):
    doc = versions[3]["lite-limits"]
    chunks = chunk_document(doc, split_tables=True)
    row = next(c for c in chunks if "Total spent in a day" in c.text)
    assert row.text == "| Total spent in a day | ₹5,000 |"
    assert row.section == "Payment limits"
    assert not any(c.text.startswith("| Limit |") for c in chunks)


def test_table_split_leaves_documents_without_tables_alone(versions):
    doc = versions[3]["wallet-dormancy"]
    assert chunk_document(doc, split_tables=True) == chunk_document(doc)
