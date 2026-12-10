from dataclasses import replace

from retrieval_ci.checks import check_preconditions, check_stale_results
from retrieval_ci.corpus import load_corpus
from retrieval_ci.evaluate import QuestionResult
from retrieval_ci.labels import load_questions
from retrieval_ci.retrieval import Hit

from conftest import CORPUS, QUESTIONS


def _result(*hits):
    return QuestionResult("q-001", "identifier", "bm25", (), tuple(hits), None)


def _hit(rank, doc_id, version):
    return Hit(rank, f"{doc_id}@{version}#01", doc_id, version, "s", True, 1.0, True)


def test_retired_version_in_top_5_is_stale():
    corpus = load_corpus(CORPUS)
    corpus_v2 = {**corpus, "lite-limits": replace(corpus["lite-limits"], doc_version=2)}
    findings = check_stale_results([_result(_hit(1, "lite-limits", 2), _hit(3, "lite-limits", 1))], corpus_v2)
    assert [f.message for f in findings] == [
        "q-001 (bm25) rank 3: lite-limits@1#01 is version 1, retired by version 2"
    ]


def test_deleted_document_in_top_5_is_stale():
    findings = check_stale_results([_result(_hit(2, "withdrawn-offer", 1))], load_corpus(CORPUS))
    assert [f.message for f in findings] == ["q-001 (bm25) rank 2: withdrawn-offer@1#01 is a deleted document"]


def test_empty_index_fails_preconditions():
    corpus = load_corpus(CORPUS)
    findings = check_preconditions([], corpus, load_questions(QUESTIONS), [])
    messages = [f.message for f in findings]
    assert "the index is empty" in messages
    assert "lite-limits is in the corpus but has no current chunks" in messages
    assert "q-001 did not run with bm25" in messages


def test_a_bare_table_row_is_not_a_hit_for_a_context_question():
    from retrieval_ci.evaluate import _hit_rank
    from retrieval_ci.labels import Expectation

    corpus = load_corpus(CORPUS)
    expected = (Expectation("lite-limits", "Payment limits", 1, None),)
    row = Hit(1, "lite-limits@1#01", "lite-limits", 1, "Payment limits", True, 1.0, False)
    whole = Hit(2, "lite-limits@1#02", "lite-limits", 1, "Payment limits", True, 0.9, True)

    assert _hit_rank([row, whole], expected, corpus, needs_heading=True) == 2
    assert _hit_rank([row, whole], expected, corpus, needs_heading=False) == 1
