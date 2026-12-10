from dataclasses import replace

from retrieval_ci.gitcorpus import load_all_versions
from retrieval_ci.labels import SEGMENTS, load_questions
from retrieval_ci.lint import lint

from conftest import QUESTIONS, REPO


def test_labeled_questions_pass_every_rule_in_every_version(tmp_path):
    corpora = load_all_versions(REPO, tmp_path)
    assert lint(load_questions(QUESTIONS), corpora) == []


def test_segments_are_the_same_size():
    questions = load_questions(QUESTIONS)
    sizes = {s: sum(1 for q in questions if q.segment == s) for s in SEGMENTS}
    assert len(set(sizes.values())) == 1, sizes


def test_a_paraphrase_that_copies_the_article_is_rejected(tmp_path):
    corpora = load_all_versions(REPO, tmp_path)
    q005 = next(q for q in load_questions(QUESTIONS) if q.id == "q-005")
    copied = replace(q005, text="When does a wallet become dormant after no transaction?")
    assert any("shares" in p for p in lint([copied], {1: corpora[1]}))
