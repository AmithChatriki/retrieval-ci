"""Split an article into chunks along its section headings.

A chunk is one `##` section. The article title and the section heading are
written into the chunk text, because many sections, tables especially, mean
nothing without them: a row reading "Total spent in a day | ₹2,000" only
answers a question about Kesar Lite if the chunk says it is about Kesar Lite.
"""

import re
from dataclasses import dataclass

from retrieval_ci.corpus import Document

# Sections longer than this are split on blank lines. Tables are never split.
MAX_SECTION_CHARS = 1500
INTRO_SECTION = "Overview"


@dataclass(frozen=True)
class Chunk:
    doc_id: str
    doc_version: int
    ordinal: int
    section: str
    text: str


def _sections(body: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = [(INTRO_SECTION, [])]
    for line in body.splitlines():
        if line.startswith("# "):
            continue  # the title is added to every chunk instead
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        else:
            sections[-1][1].append(line)
    joined = [(name, "\n".join(lines).strip()) for name, lines in sections]
    return [(name, text) for name, text in joined if text]


def _blocks(section_text: str) -> list[str]:
    """Paragraphs and lists split on blank lines; a table stays one block."""
    blocks = re.split(r"\n\s*\n", section_text)
    return [b.strip() for b in blocks if b.strip()]


def _pack(blocks: list[str]) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    for block in blocks:
        if current and len("\n\n".join(current + [block])) > MAX_SECTION_CHARS:
            parts.append("\n\n".join(current))
            current = []
        current.append(block)
    if current:
        parts.append("\n\n".join(current))
    return parts


def chunk_document(doc: Document) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section, text in _sections(doc.body):
        parts = [text] if len(text) <= MAX_SECTION_CHARS else _pack(_blocks(text))
        for part in parts:
            chunks.append(
                Chunk(
                    doc_id=doc.doc_id,
                    doc_version=doc.doc_version,
                    ordinal=len(chunks),
                    section=section,
                    text=f"{doc.title}\n{section}\n\n{part}",
                )
            )
    return chunks
