"""The report a pull request sees: a PR comment and the job summary."""

import json

from retrieval_ci.evaluate import METHODS
from retrieval_ci.labels import SEGMENTS
from retrieval_ci.run import BaseState, RunReport

# Lets the workflow find and update its own comment instead of adding a new one.
MARKER = "<!-- retrieval-ci -->"


def label_changes(base_jsonl: str | None, head_jsonl: str) -> dict[str, list[str]]:
    def parse(text: str | None) -> dict[str, dict]:
        if not text:
            return {}
        return {q["id"]: q for q in (json.loads(line) for line in text.splitlines() if line.strip())}

    base, head = parse(base_jsonl), parse(head_jsonl)
    return {
        "added": sorted(head.keys() - base.keys()),
        "removed": sorted(base.keys() - head.keys()),
        "changed": sorted(q for q in base.keys() & head.keys() if base[q] != head[q]),
    }


def format_pr_report(
    report: RunReport,
    base: BaseState,
    base_ref: str,
    head_ref: str,
    labels: dict[str, list[str]],
    notes: list[str],
) -> str:
    failures, warnings = len(report.failures), len(report.warnings)
    verdict = "FAIL" if failures else "PASS"
    lines = [
        MARKER,
        f"## Retrieval CI: {verdict}",
        "",
        f"Base `{base_ref}` (corpus v{base.version}) to head `{head_ref}` (corpus v{report.version}). "
        f"{failures} failure(s), {warnings} warning(s), {report.chunk_rows} chunk rows after the update.",
        "",
    ]
    if any(labels.values()):
        lines += [
            "**Labels changed in this pull request.** Check these before trusting the verdict:",
            "",
            *(f"- {kind}: {', '.join(ids)}" for kind, ids in labels.items() if ids),
            "",
        ]
    if report.findings:
        lines += ["### Findings", "", "| | Check | Detail |", "|---|---|---|"]
        lines += [
            f"| {f.severity.upper()} | `{f.check}` | {f.message} |" for f in report.findings
        ]
        lines.append("")

    flipped = _flipped(report, base)
    if flipped:
        lines += ["### Questions that went from hit to miss", ""]
        for r in flipped:
            wanted = " or ".join(f"`{e.doc_id}` / {e.section}" for e in r.expected)
            got = ", ".join(f"{h.rank}. `{h.chunk_id}`" for h in r.hits) or "nothing"
            lines.append(f"- **{r.question_id}** ({r.method}, {r.segment}): expected {wanted}; got {got}")
        lines.append("")

    lines += [
        "### Retrieval by segment",
        "",
        "| Method | Segment | hit@5 base | hit@5 head | MRR base | MRR head |",
        "|---|---|---|---|---|---|",
    ]
    base_scores = {(s.method, s.segment): s for s in report.base_scores}
    for s in report.scores:
        b = base_scores.get((s.method, s.segment))
        lines.append(
            f"| {s.method} | {s.segment} | {f'{b.hit_at_5} of {b.questions}' if b else 'n/a'} "
            f"| {s.hit_at_5} of {s.questions} | {f'{b.mrr:.3f}' if b else 'n/a'} | {s.mrr:.3f} |"
        )
    if notes:
        lines += ["", *(f"> {n}" for n in notes)]
    return "\n".join(lines) + "\n"


def _flipped(report: RunReport, base: BaseState):
    hits_at_base = {(o.question_id, o.method) for o in base.outcomes if o.answerable and o.hit_rank}
    order = {m: i for i, m in enumerate(METHODS)} | {s: i for i, s in enumerate(SEGMENTS)}
    return sorted(
        (
            r for r in report.results
            if r.answerable and r.hit_rank is None and (r.question_id, r.method) in hits_at_base
        ),
        key=lambda r: (order[r.method], order[r.segment], r.question_id),
    )
