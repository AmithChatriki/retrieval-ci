"""Labeled questions, each valid for a range of corpus versions."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

SEGMENTS = ("identifier", "paraphrase", "context")
VERSION = re.compile(r"^v(\d+)$")


def parse_version(tag: str) -> int:
    match = VERSION.match(tag)
    if not match:
        raise ValueError(f"corpus version {tag!r} is not of the form v1, v2, ...")
    return int(match.group(1))


@dataclass(frozen=True)
class Expectation:
    doc_id: str
    section: str
    first: int
    last: int | None  # None: still valid in the latest version

    def covers(self, version: int) -> bool:
        return self.first <= version and (self.last is None or version <= self.last)


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    segment: str
    expect: tuple[Expectation, ...]

    def expected_at(self, version: int) -> tuple[Expectation, ...]:
        """Every chunk that answers the question at this version.

        Help centres repeat facts, such as a fee on its own page and in the
        schedule of charges, so more than one chunk can be correct. An empty
        tuple means the corpus no longer answers the question.
        """
        return tuple(e for e in self.expect if e.covers(version))


def _parse(line: str, line_no: int) -> Question:
    raw = json.loads(line)
    if raw["segment"] not in SEGMENTS:
        raise ValueError(f"line {line_no}: segment {raw['segment']!r} is not one of {SEGMENTS}")
    expect = tuple(
        Expectation(
            doc_id=e["doc_id"],
            section=e["section"],
            first=parse_version(e["from"]),
            last=parse_version(e["to"]) if e["to"] is not None else None,
        )
        for e in raw["expect"]
    )
    return Question(id=raw["id"], text=raw["text"], segment=raw["segment"], expect=expect)


def load_questions(path: Path) -> list[Question]:
    questions = [
        _parse(line, i)
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if line.strip()
    ]
    ids = [q.id for q in questions]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"duplicate question ids: {', '.join(duplicates)}")
    return questions
