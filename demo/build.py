"""Assemble the demo as one self-contained page.

The engine, the page script, the fonts and the data are inlined, so the page
works offline and always shows the export that is in the repo:

    retrieval-ci export-demo     # demo/data/demo.json, with the pinned models
    python demo/build.py         # demo/dist/retrieval-ci.html

demo/exhibit/ holds the pull request exhibit: the CI reports downloaded from
the workflow runs, unedited, and pr5.json naming the runs they came from. They
are parsed here, so the page shows exactly what the CI posted.
demo/answers.json holds the recorded model answers. Both are inlined when
present; pass --release to refuse a build without them.
"""

import base64
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent


def inline_json(obj) -> str:
    # "</" inside inlined JSON could close the script element early.
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def optional(name: str, release: bool):
    path = HERE / name
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if release:
        raise SystemExit(f"demo/{name} is missing; a release build needs it")
    print(f"note: demo/{name} not found; its section shows a placeholder")
    return None


def parse_report(text: str) -> dict:
    """A Retrieval CI pull request report, as written by prreport.format_pr_report."""
    verdict = re.search(r"^## Retrieval CI: (PASS|FAIL)$", text, re.M)
    header = re.search(r"^Base `(\w+)` \(corpus v(\d+)\) to head `(\w+)` \(corpus v(\d+)\)\. (.+)$", text, re.M)
    if not verdict or not header:
        raise SystemExit("an exhibit report is not in the Retrieval CI report format")
    findings = re.findall(r"^\| (FAIL|WARN) \| `(\w+)` \| (.+) \|$", text, re.M)
    scores = re.findall(
        r"^\| (bm25|dense) \| (\w+) \| (\d+) of (\d+) \| (\d+) of (\d+) \| ([\d.]+) \| ([\d.]+) \|$", text, re.M
    )
    return {
        "passed": verdict.group(1) == "PASS",
        "base": header.group(1), "base_version": int(header.group(2)),
        "head": header.group(3), "head_version": int(header.group(4)),
        "summary": header.group(5),
        "findings": [{"severity": s.lower(), "check": c, "message": m} for s, c, m in findings],
        "scores": [
            {"method": m, "segment": g, "base": int(b), "head": int(h), "questions": int(n),
             "mrr_base": float(mb), "mrr_head": float(mh)}
            for m, g, b, n, h, _, mb, mh in scores
        ],
    }


def exhibit(release: bool):
    meta_path = HERE / "exhibit" / "pr5.json"
    if not meta_path.exists():
        if release:
            raise SystemExit("demo/exhibit/pr5.json is missing; a release build needs it")
        print("note: demo/exhibit/ not found; its section shows a placeholder")
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    for run in meta["runs"]:
        run.update(parse_report((HERE / "exhibit" / run.pop("report")).read_text(encoding="utf-8")))
    return meta


def main(release: bool) -> None:
    page = (HERE / "page.html").read_text(encoding="utf-8")
    data_path = HERE / "data" / "demo.json"
    if not data_path.exists():
        raise SystemExit("demo/data/demo.json not found; run `retrieval-ci export-demo` first")
    data = json.loads(data_path.read_text(encoding="utf-8"))
    if release and "harness" not in data["meta"]:
        raise SystemExit("the export carries no harness results; run `retrieval-ci evaluate` and export again")

    # The engine is an ES module for Node and the parity test; the page loads
    # it as a classic script, so its exports become plain declarations.
    engine = re.sub(r"^export ", "", (HERE / "engine.js").read_text(encoding="utf-8"), flags=re.M)
    replacements = {
        "/*@ENGINE@*/": engine,
        "/*@PAGE@*/": (HERE / "page.js").read_text(encoding="utf-8"),
        "/*@DATA@*/": inline_json(data),
        "/*@EXHIBIT@*/": inline_json(exhibit(release)),
        "/*@ANSWERS@*/": inline_json(optional("answers.json", release)),
    }
    for font in sorted((HERE / "fonts").glob("*.woff2")):
        replacements[f"/*@FONT {font.stem}@*/"] = base64.b64encode(font.read_bytes()).decode("ascii")

    for marker, value in replacements.items():
        if page.count(marker) != 1:
            raise SystemExit(f"{marker} must appear exactly once in page.html")
        page = page.replace(marker, value)
    leftover = re.findall(r"/\*@[^@]+@\*/", page)
    if leftover:
        raise SystemExit(f"page.html has markers with nothing to fill them: {', '.join(leftover)}")

    out = HERE / "dist" / "retrieval-ci.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} ({len(page.encode()) // 1024} KB)")


if __name__ == "__main__":
    main(release="--release" in sys.argv[1:])
