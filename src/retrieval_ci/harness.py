"""Measure the CI as a detector: run every update cleanly and under every fault.

An update is either a step between tagged corpus versions or one of the clean
scenarios in eval/scenarios.yaml. Each update runs once with correct ingest
and once per fault. A faulty run is applicable when the fault changed the
index, the search results, or how the code chunks the base corpus, compared
with the clean run; it then measures the catch rate. A faulty run that changed
none of these is a clean run in disguise, and joins the correct runs in
measuring false alarms.
"""

import statistics
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from retrieval_ci.corpus import Document, parse_document
from retrieval_ci.embedding import Embedder
from retrieval_ci.index import MemoryIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import Question, parse_version
from retrieval_ci.records import ChunkRecord
from retrieval_ci.retrieval import Retriever
from retrieval_ci.checks import chunking_changes
from retrieval_ci.run import RunReport, build_base, check_update, head_chunker

# Version steps tuned on (dev) and reported on (held-out), as in docs/evaluation.md.
HELD_OUT_FROM = 4
SCENARIO_UPDATED = "2026-07-01"

# Which failing checks point the reviewer at the right cause for each fault.
EXPECTED_CHECKS = {
    Fault.NO_RETIRE: {"current_versions", "against_rebuild", "stale_results"},
    Fault.ORPHAN_ON_DELETE: {"current_versions", "against_rebuild", "stale_results"},
    Fault.MIXED_EMBED: {"embedding_model", "against_rebuild", "flips"},
    Fault.NO_CURRENT_FILTER: {"stale_results", "flips"},
    Fault.TABLE_SPLIT: {"chunker_drift", "flips"},
}


@dataclass(frozen=True)
class Update:
    id: str
    split: str
    description: str
    base_version: int
    base: Mapping[str, Document]
    head_version: int
    head: Mapping[str, Document]
    withdrawn: frozenset[str] = frozenset()


def version_steps(corpora: Mapping[int, Mapping[str, Document]]) -> list[Update]:
    versions = sorted(corpora)
    return [
        Update(
            id=f"v{a}-v{b}",
            split="held-out" if a >= HELD_OUT_FROM else "dev",
            description=f"Corpus v{a} to v{b}",
            base_version=a, base=corpora[a], head_version=b, head=corpora[b],
            withdrawn=frozenset(corpora[a].keys() - corpora[b].keys()),
        )
        for a, b in zip(versions, versions[1:])
    ]


def load_scenarios(path: Path, corpora: Mapping[int, Mapping[str, Document]]) -> list[Update]:
    updates = []
    for raw in yaml.safe_load(path.read_text(encoding="utf-8")):
        version = parse_version(raw["base"])
        head = dict(corpora[version])
        withdrawn = set()
        for change in raw["changes"]:
            if "edit" in change:
                doc = head[change["edit"]]
                body = doc.body
                for old, new in change["replace"]:
                    if body.count(old) != 1:
                        raise ValueError(f"{raw['id']}: text to replace in {doc.doc_id} must occur once: {old[:60]!r}")
                    body = body.replace(old, new)
                head[doc.doc_id] = replace(
                    doc, body=body, doc_version=doc.doc_version + 1, updated=SCENARIO_UPDATED
                )
            elif "add" in change:
                doc = parse_document(change["add"], source=raw["id"])
                if doc is None or doc.doc_id in head:
                    raise ValueError(f"{raw['id']}: an added article needs a new doc_id")
                head[doc.doc_id] = doc
            elif "delete" in change:
                del head[change["delete"]]
                withdrawn.add(change["delete"])
            else:
                raise ValueError(f"{raw['id']}: unknown change {sorted(change)}")
        updates.append(
            Update(
                id=raw["id"], split=raw["split"], description=raw["description"],
                base_version=version, base=corpora[version], head_version=version, head=head,
                withdrawn=frozenset(withdrawn),
            )
        )
    return updates


def _questions_for(update: Update, questions: list[Question]) -> list[Question]:
    """A withdrawn article stops being a correct answer. Scenarios keep the
    base's version number, so this is how their labels learn about a delete."""
    if not update.withdrawn:
        return questions
    return [
        replace(q, expect=tuple(e for e in q.expect if e.doc_id not in update.withdrawn))
        for q in questions
    ]


def _fingerprint(report: RunReport) -> tuple:
    index = tuple(sorted((r.chunk_id, r.is_current, r.embed_model_id, r.content_hash) for r in report.records))
    results = tuple((r.question_id, r.method, tuple(h.chunk_id for h in r.hits)) for r in report.results)
    return index, results


@dataclass(frozen=True)
class Run:
    update: str
    split: str
    fault: str | None  # None for the run with correct ingest
    applicable: bool
    passed: bool
    warned: bool
    failing_checks: tuple[str, ...]
    attributed: bool


def run_matrix(
    updates: list[Update],
    questions: list[Question],
    embedder: Embedder,
    fault_embedder: Embedder,
    progress=lambda message: None,
) -> list[Run]:
    runs: list[Run] = []
    for update in updates:
        qs = _questions_for(update, questions)
        base = build_base(update.base, update.base_version, qs, embedder)

        def check(faults: frozenset[Fault]) -> RunReport:
            return check_update(
                lambda name: MemoryIndex(), base, update.base,
                update.head, update.head_version, qs, embedder, faults, fault_embedder,
            )

        clean = check(frozenset())
        runs.append(_run(update, None, True, clean))
        for fault in Fault:
            faults = frozenset({fault})
            report = check(faults)
            applicable = _fingerprint(report) != _fingerprint(clean) or bool(
                chunking_changes(update.base, base.chunks, head_chunker(faults))
            )
            runs.append(_run(update, fault, applicable, report))
        progress(f"{update.id}: done")
    return runs


def _run(update: Update, fault: Fault | None, applicable: bool, report: RunReport) -> Run:
    failing = tuple(sorted({f.check for f in report.failures}))
    return Run(
        update=update.id,
        split=update.split,
        fault=fault.value if fault else None,
        applicable=applicable,
        passed=report.passed,
        warned=bool(report.warnings),
        failing_checks=failing,
        attributed=bool(fault) and bool(EXPECTED_CHECKS[fault] & set(failing)),
    )


def is_deterministic(update: Update, questions: list[Question], embedder: Embedder) -> bool:
    def once() -> tuple:
        qs = _questions_for(update, questions)
        report = check_update(
            lambda name: MemoryIndex(), build_base(update.base, update.base_version, qs, embedder),
            update.base, update.head, update.head_version, qs, embedder,
        )
        return _fingerprint(report), tuple(report.findings)

    return once() == once()


def query_latency_ms(
    records: list[ChunkRecord], questions: list[Question], embedder: Embedder
) -> dict[str, dict[str, float]]:
    """Search time per query, p50 and p95. Query embedding is timed separately,
    since the model call dominates and does not depend on the index."""
    retriever = Retriever(records)
    timings: dict[str, list[float]] = {"bm25": [], "dense": [], "embed_query": []}
    for q in questions:
        start = time.perf_counter()
        vector = embedder.embed([q.text + " "])[0]  # trailing space defeats the embedding cache
        timings["embed_query"].append(time.perf_counter() - start)
        start = time.perf_counter()
        retriever.bm25(q.text, 5)
        timings["bm25"].append(time.perf_counter() - start)
        start = time.perf_counter()
        retriever.dense(vector, 5)
        timings["dense"].append(time.perf_counter() - start)
    return {
        name: {
            "p50": statistics.median(values) * 1000,
            "p95": statistics.quantiles(values, n=20)[-1] * 1000,
        }
        for name, values in timings.items()
    }


# Gates from docs/evaluation.md, judged on the held-out split.
# Faults with a deterministic check behind them must be caught every time.
INVARIANT_FAULTS = {Fault.NO_RETIRE, Fault.ORPHAN_ON_DELETE, Fault.MIXED_EMBED, Fault.TABLE_SPLIT}
BEHAVIOUR_MISSES_ALLOWED = 1
ATTRIBUTION_MIN = 0.9
CLEAN_WARNINGS_ALLOWED = 2


def summarize(runs: list[Run], deterministic: bool) -> dict:
    summary: dict = {"faults": {}, "clean": {}, "gates": {}, "deterministic": deterministic}
    for split in ("dev", "held-out"):
        in_split = [r for r in runs if r.split == split]
        for fault in Fault:
            applicable = [r for r in in_split if r.fault == fault.value and r.applicable]
            caught = [r for r in applicable if not r.passed]
            summary["faults"].setdefault(fault.value, {})[split] = {
                "applicable": len(applicable),
                "caught": len(caught),
                "attributed": sum(r.attributed for r in caught),
                "missed": [r.update for r in applicable if r.passed],
            }
        clean = [r for r in in_split if r.fault is None or not r.applicable]
        summary["clean"][split] = {
            "runs": len(clean),
            "failed": [f"{r.update}/{r.fault or 'correct'}" for r in clean if not r.passed],
            "warned": [f"{r.update}/{r.fault or 'correct'}" for r in clean if r.passed and r.warned],
        }

    held = summary["faults"]
    gates = summary["gates"]
    for fault in Fault:
        h = held[fault.value]["held-out"]
        allowed = 0 if fault in INVARIANT_FAULTS else BEHAVIOUR_MISSES_ALLOWED
        gates[f"catch {fault.value}"] = h["applicable"] - h["caught"] <= allowed and h["applicable"] > 0
    caught = sum(held[f.value]["held-out"]["caught"] for f in Fault)
    attributed = sum(held[f.value]["held-out"]["attributed"] for f in Fault)
    gates["attribution"] = caught > 0 and attributed / caught >= ATTRIBUTION_MIN
    clean = summary["clean"]["held-out"]
    gates["false alarms, fail"] = not clean["failed"]
    gates["false alarms, warn"] = len(clean["warned"]) <= CLEAN_WARNINGS_ALLOWED
    gates["determinism"] = deterministic
    return summary


def format_markdown(summary: dict, meta: dict) -> str:
    lines = [
        "# Evaluation results",
        "",
        f"Run {meta['date']} on commit `{meta['commit']}`, corpus tags v1 to v{meta['latest']}, "
        f"model `{meta['model']}` (fault model `{meta['fault_model']}`).",
        "",
        "## Catch rate by fault",
        "",
        "| Fault | Dev: caught of applicable | Held-out: caught of applicable | Held-out: attributed | Missed (held-out) |",
        "|---|---|---|---|---|",
    ]
    for fault, by_split in summary["faults"].items():
        d, h = by_split["dev"], by_split["held-out"]
        lines.append(
            f"| `{fault}` | {d['caught']} of {d['applicable']} | {h['caught']} of {h['applicable']} "
            f"| {h['attributed']} of {h['caught']} | {', '.join(h['missed']) or 'none'} |"
        )
    lines += ["", "## False alarms on clean runs", "", "| Split | Clean runs | Failed | Warned |", "|---|---|---|---|"]
    for split, c in summary["clean"].items():
        lines.append(
            f"| {split} | {c['runs']} | {len(c['failed'])}: {', '.join(c['failed']) or 'none'} "
            f"| {len(c['warned'])}: {', '.join(c['warned']) or 'none'} |"
        )
    lines += ["", "## Query latency", "", "| Step | p50 | p95 |", "|---|---|---|"]
    for step, t in meta["latency_ms"].items():
        lines.append(f"| {step} | {t['p50']:.2f} ms | {t['p95']:.2f} ms |")
    lines += ["", "## Gates (held-out)", "", "| Gate | Result |", "|---|---|"]
    for gate, ok in summary["gates"].items():
        lines.append(f"| {gate} | {'pass' if ok else 'FAIL'} |")
    lines += ["", f"Model spend per run: $0. Harness wall time: {meta['seconds']:.0f} s.", ""]
    return "\n".join(lines)
