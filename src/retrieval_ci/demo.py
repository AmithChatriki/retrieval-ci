"""Export what the browser demo needs to run the checks itself.

The demo runs chunking, ingest, retrieval and every check in JavaScript
(demo/engine.js). Only the embedding model stays in Python: the export
carries a vector for every chunk text the demo can produce, from both pinned
models, and for every question. Vectors are keyed by a hash of the chunk text,
so the browser finds them after chunking an article itself.

A second file, the parity file, records what the Python code produced for
every version step under every fault. tests/test_demo_parity.py runs the
JavaScript engine over the same export and expects the same findings, ranks
and hits.
"""

import base64
from collections.abc import Mapping
import numpy as np

from retrieval_ci.chunking import chunk_document
from retrieval_ci.corpus import Document
from retrieval_ci.embedding import Embedder
from retrieval_ci.harness import _fingerprint, _questions_for, version_steps
from retrieval_ci.checks import chunking_changes
from retrieval_ci.index import MemoryIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import Question
from retrieval_ci.run import build_base, check_update, head_chunker

EXPORT_FORMAT = 1
FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3


def text_key(text: str) -> str:
    """64-bit FNV-1a of the UTF-8 bytes, as 16 hex digits. demo/engine.js has
    the same function; it needs no async crypto API and is collision-checked
    on export."""
    h = FNV_OFFSET
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * FNV_PRIME) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def _pack(vectors: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(vectors, dtype="<f4").tobytes()).decode("ascii")


def _vector_table(texts: list[str], embedder: Embedder) -> dict:
    keys = [text_key(t) for t in texts]
    if len(set(keys)) != len(keys):
        raise ValueError("two chunk texts share a hash key; widen text_key")
    vectors = embedder.embed(texts)
    return {"model_id": embedder.model_id, "dims": int(vectors.shape[1]), "keys": keys, "data": _pack(vectors)}


def _question_json(q: Question) -> dict:
    return {
        "id": q.id,
        "text": q.text,
        "segment": q.segment,
        "expect": [
            {"doc_id": e.doc_id, "section": e.section, "from": e.first, "to": e.last} for e in q.expect
        ],
    }


def export(
    corpora: Mapping[int, Mapping[str, Document]],
    questions: list[Question],
    embedder: Embedder,
    fault_embedder: Embedder,
    meta: dict,
) -> tuple[dict, dict]:
    """Returns (demo data, parity expectations)."""
    docs: dict[str, Document] = {}
    for corpus in corpora.values():
        for doc in corpus.values():
            key = f"{doc.doc_id}@{doc.doc_version}"
            if key in docs and docs[key] != doc:
                raise ValueError(f"{key} differs between corpus versions; bump its doc_version")
            docs[key] = doc

    normal = [c.text for d in docs.values() for c in chunk_document(d)]
    split = [c.text for d in docs.values() for c in chunk_document(d, split_tables=True)]
    primary_texts = list(dict.fromkeys(normal + split))
    fault_texts = list(dict.fromkeys(normal))

    data = {
        "format": EXPORT_FORMAT,
        "meta": {**meta, "model": embedder.model_id, "fault_model": fault_embedder.model_id},
        "faults": [f.value for f in Fault],
        "questions": [_question_json(q) for q in questions],
        "docs": {
            key: {"doc_id": d.doc_id, "title": d.title, "category": d.category, "doc_version": d.doc_version,
                  "updated": d.updated, "body": d.body}
            for key, d in sorted(docs.items())
        },
        "versions": {
            str(v): sorted(f"{d.doc_id}@{d.doc_version}" for d in corpus.values())
            for v, corpus in sorted(corpora.items())
        },
        "vectors": {
            "primary": _vector_table(primary_texts, embedder),
            "fault": _vector_table(fault_texts, fault_embedder),
        },
        "query_vectors": _pack(embedder.embed([q.text for q in questions])),
    }
    return data, parity(corpora, questions, embedder, fault_embedder)


def _report_json(report) -> dict:
    return {
        "findings": [[f.check, f.severity, f.message] for f in report.findings],
        "outcomes": [[r.question_id, r.method, r.hit_rank] for r in report.results],
        "hits": [[h.chunk_id for h in r.hits] for r in report.results],
        "chunk_rows": report.chunk_rows,
    }


def parity(
    corpora: Mapping[int, Mapping[str, Document]],
    questions: list[Question],
    embedder: Embedder,
    fault_embedder: Embedder,
) -> dict:
    steps = []
    for update in version_steps(corpora):
        qs = _questions_for(update, questions)
        base = build_base(update.base, update.base_version, qs, embedder)
        runs = {}
        clean = None
        for fault in [None, *Fault]:
            faults = frozenset({fault}) if fault else frozenset()
            report = check_update(
                lambda name: MemoryIndex(), base, update.base, update.head, update.head_version,
                qs, embedder, faults, fault_embedder,
            )
            if fault is None:
                clean = report
            applicable = fault is not None and (
                _fingerprint(report) != _fingerprint(clean)
                or bool(chunking_changes(update.base, base.chunks, head_chunker(faults)))
            )
            runs[fault.value if fault else "none"] = {**_report_json(report), "applicable": applicable}
        steps.append({
            "id": update.id,
            "base_version": update.base_version,
            "head_version": update.head_version,
            "base_outcomes": [[o.question_id, o.method, o.hit_rank] for o in base.outcomes],
            "runs": runs,
        })
    return {"format": EXPORT_FORMAT, "steps": steps}


def with_meta_from_results(meta: dict, results: dict | None) -> dict:
    """Carry the recorded harness run into the page, labeled as recorded."""
    if not results:
        return meta
    return {**meta, "harness": {"meta": results["meta"], "summary": results["summary"]}}

