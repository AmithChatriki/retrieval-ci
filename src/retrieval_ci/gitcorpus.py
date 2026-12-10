"""Read the corpus as it was at any git ref.

Corpus versions are git tags, so a CI run, the evaluation harness and the
tests can all check out exactly the version they need without touching the
working tree.
"""

import io
import subprocess
import tarfile
from pathlib import Path

CORPUS_DIR = "corpus"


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
