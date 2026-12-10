"""Read the corpus as it was at any git ref.

Corpus versions are git tags, so a CI run, the evaluation harness and the
tests can all check out exactly the version they need without touching the
working tree.
"""

import io
import re
import subprocess
import tarfile
from pathlib import Path

from retrieval_ci.corpus import Document, load_corpus

CORPUS_DIR = "corpus"
VERSION_TAG = re.compile(r"^v(\d+)$")


def export_corpus(repo: Path, ref: str, destination: Path) -> Path:
    """Write the corpus folder at `ref` into `destination` and return its path."""
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", ref, CORPUS_DIR],
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(destination, filter="data")
    return destination / CORPUS_DIR


def version_tags(repo: Path) -> list[int]:
    """Corpus versions tagged in the repository, in order."""
    tags = subprocess.run(
        ["git", "-C", str(repo), "tag", "--list", "v*"], check=True, capture_output=True, text=True
    ).stdout.split()
    return sorted(int(m.group(1)) for t in tags if (m := VERSION_TAG.match(t)))


def load_all_versions(repo: Path, workdir: Path) -> dict[int, dict[str, Document]]:
    return {
        v: load_corpus(export_corpus(repo, f"v{v}", workdir / f"v{v}"))
        for v in version_tags(repo)
    }


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def corpus_version(repo: Path, ref: str) -> int:
    """The version label for the corpus at `ref`.

    A tagged version is its own number. Anything else is labeled from the
    latest version tag it contains: the same number if the corpus is unchanged
    since that tag, the next one if the corpus has moved on, as in a pull
    request that edits articles.
    """
    tag = _git(repo, "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", ref)
    number = int(VERSION_TAG.match(tag).group(1))
    unchanged = _git(repo, "rev-parse", f"{ref}:{CORPUS_DIR}") == _git(repo, "rev-parse", f"{tag}:{CORPUS_DIR}")
    return number if unchanged else number + 1


def file_at(repo: Path, ref: str, path: str) -> str | None:
    result = subprocess.run(
        ["git", "-C", str(repo), "show", f"{ref}:{path}"], capture_output=True, text=True
    )
    return result.stdout if result.returncode == 0 else None


def short(repo: Path, ref: str) -> str:
    return _git(repo, "rev-parse", "--short", ref)
