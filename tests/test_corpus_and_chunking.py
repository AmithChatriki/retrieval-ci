import pytest

from retrieval_ci.chunking import MAX_SECTION_CHARS, chunk_document
from retrieval_ci.corpus import CorpusError, Document, load_corpus, parse_document

from conftest import CORPUS


def test_v1_corpus_loads_42_articles_and_skips_the_readme():
    corpus = load_corpus(CORPUS)
    assert len(corpus) == 42
    assert all(doc.doc_version == 1 for doc in corpus.values())


def test_file_without_doc_id_is_not_an_article():
    assert parse_document("# Notes\n\nNo front matter here.\n", "notes.md") is None


def test_doc_id_must_be_a_slug():
    text = "---\ndoc_id: Fees Page\ntitle: t\ncategory: c\naudience: all\ndoc_version: 1\nupdated: 2026-01-01\n---\nbody\n"
    with pytest.raises(CorpusError, match="slug"):
        parse_document(text, "bad.md")


def test_duplicate_doc_id_is_rejected(tmp_path):
    article = "---\ndoc_id: fees\ntitle: t\ncategory: c\naudience: all\ndoc_version: 1\nupdated: 2026-01-01\n---\nbody\n"
    (tmp_path / "a.md").write_text(article)
    (tmp_path / "b.md").write_text(article)
    with pytest.raises(CorpusError, match="used by another file"):
        load_corpus(tmp_path)


def test_every_chunk_carries_title_and_section():
    doc = load_corpus(CORPUS)["lite-limits"]
    for chunk in chunk_document(doc):
        title, section = chunk.text.split("\n")[:2]
        assert title == "Kesar Lite limits"
        assert section == chunk.section


def test_a_table_row_stays_with_its_heading():
    chunks = chunk_document(load_corpus(CORPUS)["lite-limits"])
    payment = next(c for c in chunks if c.section == "Payment limits")
    assert "| Total spent in a day | ₹2,000 |" in payment.text
    assert "| Single payment | ₹500 |" in payment.text


def test_long_section_is_split_between_blocks_never_inside_a_table():
    table = "| a | b |\n|---|---|\n" + "".join(f"| row {i} | value {i} |\n" for i in range(60))
    prose = "\n\n".join("A paragraph of help text that runs for a while. " * 6 for _ in range(4))
    body = f"# Title\n\n## Big section\n\n{prose}\n\n{table}\n"
    doc = Document("big", "Title", "c", "all", 1, "2026-01-01", body)

    chunks = chunk_document(doc)

    assert len(chunks) > 1
    assert sum(c.text.count("| row ") for c in chunks) == 60
    assert sum(1 for c in chunks if "| row " in c.text) == 1
    heading = len("Title\nBig section\n\n")
    assert all(len(c.text) - heading <= MAX_SECTION_CHARS for c in chunks if "| row " not in c.text)
