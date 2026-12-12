"""Replay real corpus transitions with each fault and check what catches it.

Runs with the stand-in embedder everywhere, and again with the real models
once they have been pinned. Faults that an invariant can see must be caught by
that invariant with either embedder; the two behaviour-only faults are measured
by the evaluation harness, since whether a question flips depends on the model.
"""

import pytest

from retrieval_ci.index import MemoryIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import load_questions
from retrieval_ci.run import build_base, check_update

from conftest import QUESTIONS


@pytest.fixture(params=["hashing", pytest.param("model", marks=pytest.mark.model)])
def embedders(request):
    return (
        request.getfixturevalue(f"{request.param}_embedder"),
        request.getfixturevalue(f"{request.param}_fault_embedder"),
    )


def _update(versions, embedders, base, head, *faults):
    embedder, fault_embedder = embedders
    questions = load_questions(QUESTIONS)
    return check_update(
        lambda name: MemoryIndex(),
        build_base(versions[base], base, questions, embedder), versions[base],
        versions[head], head, questions, embedder, frozenset(faults), fault_embedder,
    )


def _checks(report, severity="fail"):
    return {f.check for f in report.findings if f.severity == severity}


@pytest.mark.parametrize("base,head", [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6)])
def test_every_clean_version_change_passes(versions, embedders, base, head):
    report = _update(versions, embedders, base, head)
    assert report.passed, report.failures


def test_no_retire_is_caught_by_invariant_and_questions(versions, embedders):
    report = _update(versions, embedders, 2, 3, Fault.NO_RETIRE)
    assert {"current_versions", "against_rebuild", "stale_results"} <= _checks(report)


def test_orphan_on_delete_is_caught(versions, embedders):
    report = _update(versions, embedders, 3, 4, Fault.ORPHAN_ON_DELETE)
    assert {"current_versions", "against_rebuild"} <= _checks(report)


def test_mixed_embed_is_caught_by_the_model_id_not_the_vector_size(versions, embedders):
    report = _update(versions, embedders, 2, 3, Fault.MIXED_EMBED)
    assert {"embedding_model", "against_rebuild"} <= _checks(report)


def test_no_current_filter_leaves_every_invariant_passing(versions, embedders):
    report = _update(versions, embedders, 2, 3, Fault.NO_CURRENT_FILTER)
    invariants = {"current_versions", "embedding_model", "against_rebuild", "preconditions"}
    assert not invariants & _checks(report)
    assert "stale_results" in _checks(report)


def test_table_split_is_invisible_to_the_rebuild_but_caught_as_chunker_drift(versions, embedders):
    report = _update(versions, embedders, 2, 3, Fault.TABLE_SPLIT)
    assert not {"current_versions", "embedding_model", "against_rebuild"} & _checks(report)
    assert "chunker_drift" in _checks(report)


def test_chunker_drift_fires_even_when_the_update_touches_no_table(versions, embedders):
    report = _update(versions, embedders, 3, 4, Fault.TABLE_SPLIT)
    assert "chunker_drift" in _checks(report)


def test_a_saved_base_gives_the_same_verdict_as_one_built_in_process(versions, embedders, tmp_path):
    from retrieval_ci.run import load_base, save_base

    embedder, fault_embedder = embedders
    questions = load_questions(QUESTIONS)
    base = build_base(versions[2], 2, questions, embedder)
    save_base(base, tmp_path / "base.json")

    def verdict(state):
        report = check_update(
            lambda name: MemoryIndex(), state, versions[2], versions[3], 3, questions, embedder,
            frozenset({Fault.NO_RETIRE}), fault_embedder,
        )
        return [(f.check, f.message, f.severity) for f in report.findings]

    assert verdict(load_base(tmp_path / "base.json")) == verdict(base)


def test_a_format_1_snapshot_from_the_base_still_loads(versions, hashing_embedder, tmp_path):
    # CI loads a snapshot written by the base branch's code, which on the
    # first run after the format change still writes subject_id.
    import json

    from retrieval_ci.run import load_base, save_base

    base = build_base(versions[2], 2, load_questions(QUESTIONS), hashing_embedder)
    path = tmp_path / "base.json"
    save_base(base, path)
    data = json.loads(path.read_text())
    data["format"] = 1
    for row in data["records"]:
        del row["subject_ids"]
        row["subject_id"] = None
    path.write_text(json.dumps(data))

    loaded = load_base(path)
    assert loaded.records == base.records
    assert all(r.subject_ids == () for r in loaded.records)
