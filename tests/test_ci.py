import subprocess

import pytest

from retrieval_ci.gitcorpus import corpus_version
from retrieval_ci.index import MemoryIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import load_questions
from retrieval_ci.prreport import MARKER, format_pr_report, label_changes
from retrieval_ci.run import build_base, check_update

from conftest import QUESTIONS, REPO


@pytest.fixture
def clone(tmp_path):
    path = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(REPO), str(path)], check=True)
    # Start from the v6 tag, so the tests hold whatever has landed on main since.
    subprocess.run(["git", "-C", str(path), "checkout", "-q", "-b", "test", "v6"], check=True)
    for key, value in (("user.email", "ci@example.com"), ("user.name", "ci")):
        subprocess.run(["git", "-C", str(path), "config", key, value], check=True)
    return path


def _commit(repo, path, text, message):
    (repo / path).write_text(text)
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", message], check=True)


def test_a_tag_is_its_own_version(clone):
    assert corpus_version(clone, "v3") == 3


def test_a_commit_that_edits_the_corpus_is_the_next_version(clone):
    article = clone / "corpus" / "kyc-full.md"
    _commit(clone, "corpus/kyc-full.md", article.read_text().replace("well lit", "well-lit"), "fix")
    assert corpus_version(clone, "HEAD") == 7


def test_a_commit_that_leaves_the_corpus_alone_keeps_its_version(clone):
    plan = clone / "eval" / "corpus-plan.md"
    _commit(clone, "eval/corpus-plan.md", plan.read_text() + "\n", "plan")
    assert corpus_version(clone, "HEAD") == 6


def test_label_changes_are_listed_by_id():
    base = '{"id": "q-001", "text": "a"}\n{"id": "q-002", "text": "b"}\n'
    head = '{"id": "q-001", "text": "a, reworded"}\n{"id": "q-003", "text": "c"}\n'
    assert label_changes(base, head) == {"added": ["q-003"], "removed": ["q-002"], "changed": ["q-001"]}
    assert label_changes(None, head)["added"] == ["q-001", "q-003"]


def test_pr_report_for_a_broken_update(versions, hashing_embedder):
    questions = load_questions(QUESTIONS)
    base = build_base(versions[2], 2, questions, hashing_embedder)
    report = check_update(
        lambda name: MemoryIndex(), base, versions[2], versions[3], 3, questions, hashing_embedder,
        frozenset({Fault.NO_RETIRE}),
    )
    text = format_pr_report(report, base, "aaaaaaa", "bbbbbbb", {"added": [], "removed": [], "changed": ["q-008"]}, [])

    assert text.startswith(MARKER)
    assert "## Retrieval CI: FAIL" in text
    assert "Base `aaaaaaa` (corpus v2) to head `bbbbbbb` (corpus v3)" in text
    assert "| FAIL | `current_versions` |" in text
    assert "changed: q-008" in text
    assert "| bm25 | identifier |" in text
