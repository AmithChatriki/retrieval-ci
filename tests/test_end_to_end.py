"""The full run: index v1, apply an edit as an update, check the result.

Runs with the stand-in embedder everywhere, and again with the real model when
it has been pinned.
"""

import pytest

from retrieval_ci.index import LanceIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import load_questions
from retrieval_ci.run import run

from conftest import CORPUS, QUESTIONS, copy_corpus, raise_lite_daily_limit


@pytest.fixture(params=["hashing", pytest.param("model", marks=pytest.mark.model)])
def embedder(request):
    return request.getfixturevalue(f"{request.param}_embedder")


def _run_update(tmp_path, embedder, faults=frozenset()):
    head = copy_corpus(tmp_path)
    raise_lite_daily_limit(head)
    return run(
        index=LanceIndex(tmp_path / "index"),
        corpus_dir=head,
        version=1,
        questions=load_questions(QUESTIONS),
        embedder=embedder,
        base_dir=CORPUS,
        faults=faults,
    )


def test_clean_update_passes(tmp_path, embedder):
    report = _run_update(tmp_path, embedder)
    assert report.passed, report.findings


def test_no_retire_is_caught_by_the_invariant_and_by_the_questions(tmp_path, embedder):
    report = _run_update(tmp_path, embedder, faults=frozenset({Fault.NO_RETIRE}))

    checks = {f.check for f in report.findings}
    assert checks == {"current_versions", "stale_results"}
    stale = [f.message for f in report.findings if f.check == "stale_results"]
    # The question about the Lite daily limit now sees the old ₹2,000 chunk.
    assert any(m.startswith("q-008 ") and "lite-limits@1#" in m for m in stale)

