from retrieval_ci import harness
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import load_questions

from conftest import QUESTIONS, REPO

SCENARIOS = REPO / "eval" / "scenarios.yaml"


def test_every_scenario_applies_to_its_base_version(versions):
    updates = harness.load_scenarios(SCENARIOS, versions)
    assert len(updates) == 20
    assert {u.split for u in updates} == {"dev", "held-out"}
    for u in updates:
        changed = {d for d in u.base.keys() | u.head.keys() if u.base.get(d) != u.head.get(d)}
        assert changed, u.id


def test_held_out_gives_every_fault_room_to_show(versions):
    updates = harness.load_scenarios(SCENARIOS, versions) + harness.version_steps(versions)
    held = [u for u in updates if u.split == "held-out"]
    assert sum(1 for u in held if u.withdrawn) >= 3


def test_a_withdrawn_article_stops_being_an_answer(versions):
    s07 = next(u for u in harness.load_scenarios(SCENARIOS, versions) if u.id == "s07")
    q054 = next(q for q in harness._questions_for(s07, load_questions(QUESTIONS)) if q.id == "q-054")
    assert q054.expect == ()


def test_matrix_on_one_step(versions, hashing_embedder, hashing_fault_embedder):
    step = [u for u in harness.version_steps(versions) if u.id == "v3-v4"]
    runs = harness.run_matrix(step, load_questions(QUESTIONS), hashing_embedder, hashing_fault_embedder)
    by_fault = {r.fault: r for r in runs}
    assert by_fault[None].passed
    orphan = by_fault[Fault.ORPHAN_ON_DELETE.value]
    assert orphan.applicable and not orphan.passed and orphan.attributed
    # v3 to v4 only deletes, but a changed chunker is in the code whatever the update touches.
    table_split = by_fault[Fault.TABLE_SPLIT.value]
    assert table_split.applicable and not table_split.passed and table_split.attributed
