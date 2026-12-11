"""The browser demo runs the checks in JavaScript. These tests hold it to the
Python results: same findings, same ranks, same hits, for every version step
under every fault."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import QUESTIONS, REPO
from retrieval_ci import demo
from retrieval_ci.labels import load_questions

NODE = shutil.which("node")
DEMO_DATA = REPO / "demo" / "data"
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _parity(directory: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [NODE, str(REPO / "demo" / "parity.mjs"), str(directory)], capture_output=True, text=True, timeout=600
    )


@pytest.fixture(scope="module")
def stand_in_export(tmp_path_factory, versions, hashing_embedder, hashing_fault_embedder):
    data, parity = demo.export(
        versions, load_questions(QUESTIONS), hashing_embedder, hashing_fault_embedder, {"commit": "test"}
    )
    out = tmp_path_factory.mktemp("demo-data")
    (out / "demo.json").write_text(json.dumps(data))
    (out / "parity.json").write_text(json.dumps(parity))
    return out, data, parity


@needs_node
def test_engine_matches_python_on_every_step_and_fault(stand_in_export):
    out, _, _ = stand_in_export
    result = _parity(out)
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]


def test_export_covers_every_fault_somewhere(stand_in_export):
    _, _, parity = stand_in_export
    for fault in demo.Fault:
        assert any(step["runs"][fault.value]["applicable"] for step in parity["steps"]), fault


def test_text_key_is_stable():
    # 64-bit FNV-1a of no bytes is the offset basis. demo/engine.js must agree,
    # or the page finds no vectors; the parity test above covers the rest.
    assert demo.text_key("") == "cbf29ce484222325"
    assert demo.text_key("₹10,000") == demo.text_key("₹10,000")
    assert demo.text_key("a") != demo.text_key("b")


@needs_node
@pytest.mark.skipif(not (DEMO_DATA / "parity.json").exists(), reason="no committed demo export")
def test_committed_export_matches_python():
    """The export committed for the page, made with the real model."""
    result = _parity(DEMO_DATA)
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]


@pytest.mark.skipif(not (DEMO_DATA / "demo.json").exists(), reason="no committed demo export")
def test_committed_export_is_current(versions):
    """Labels or corpus tags changed since the export: run `retrieval-ci export-demo` again."""
    data = json.loads((DEMO_DATA / "demo.json").read_text())
    assert [q["id"] for q in data["questions"]] == [q.id for q in load_questions(QUESTIONS)]
    assert data["questions"] == [demo._question_json(q) for q in load_questions(QUESTIONS)]
    assert sorted(map(int, data["versions"])) == sorted(versions)


@pytest.mark.skipif(not (REPO / "demo" / "dist" / "retrieval-ci.html").exists(), reason="no committed page")
def test_published_page_is_built_from_the_sources(tmp_path):
    """The committed page is what GitHub Pages serves. Rebuilding it from the
    sources must give the same file, or the published page is stale: run
    `python demo/build.py --release` and commit the result."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("demo_build", REPO / "demo" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    fresh = tmp_path / "retrieval-ci.html"
    build.main(release=True, out=fresh)
    committed = (REPO / "demo" / "dist" / "retrieval-ci.html").read_bytes()
    assert fresh.read_bytes() == committed
