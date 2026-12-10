"""Load help-centre articles from a corpus directory."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

# doc_ids end up inside LanceDB filter expressions, so they are restricted to
# characters that never need quoting.
DOC_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    category: str
    audience: str
    doc_version: int
    updated: str
    body: str


class CorpusError(ValueError):
    pass


def parse_document(text: str, source: str) -> Document | None:
    """Return None for files that are not articles, such as the folder README."""
    match = FRONT_MATTER.match(text)
    if not match:
        return None
    meta = yaml.safe_load(match.group(1)) or {}
    if "doc_id" not in meta:
        return None

    doc_id = str(meta["doc_id"])
    if not DOC_ID_PATTERN.match(doc_id):
        raise CorpusError(f"{source}: doc_id {doc_id!r} is not a lowercase slug")
    missing = [k for k in ("title", "category", "audience", "doc_version", "updated") if k not in meta]
    if missing:
        raise CorpusError(f"{source}: front matter is missing {', '.join(missing)}")

    return Document(
        doc_id=doc_id,
        title=str(meta["title"]),
        category=str(meta["category"]),
        audience=str(meta["audience"]),
        doc_version=int(meta["doc_version"]),
        # YAML reads an unquoted date as a date object; keep the ISO string.
        updated=str(meta["updated"]),
        body=text[match.end():],
    )


def load_corpus(directory: Path) -> dict[str, Document]:
    docs: dict[str, Document] = {}
    for path in sorted(directory.glob("*.md")):
        doc = parse_document(path.read_text(encoding="utf-8"), source=path.name)
        if doc is None:
            continue
        if doc.doc_id in docs:
            raise CorpusError(f"{path.name}: doc_id {doc.doc_id!r} is used by another file")
        docs[doc.doc_id] = doc
    if not docs:
        raise CorpusError(f"{directory}: no articles with a doc_id")
    return docs
