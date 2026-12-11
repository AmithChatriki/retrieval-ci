"""Assemble the demo as one self-contained page.

The engine, the page script, the fonts and the data are inlined, so the page
works offline and always shows the export that is in the repo:

    retrieval-ci export-demo     # demo/data/demo.json, with the pinned models
    python demo/build.py         # demo/dist/retrieval-ci.html

demo/exhibit.json (the recorded pull request) and demo/answers.json (the
recorded model answers) are inlined when present. Pass --release to refuse a
build without them.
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
        "/*@EXHIBIT@*/": inline_json(optional("exhibit.json", release)),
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
