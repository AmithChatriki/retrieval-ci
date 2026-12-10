"""Rules every labeled question set must satisfy, checked across all corpus versions.

A label set that breaks these rules produces numbers that look meaningful and
are not: an "identifier" question whose key term appears in ten chunks does
not test exact matching, and a "paraphrase" that repeats the article's words
does not test semantic search.
"""

from collections import defaultdict
from collections.abc import Mapping

from retrieval_ci.chunking import chunk_document
from retrieval_ci.corpus import Document
from retrieval_ci.labels import Question
from retrieval_ci.retrieval import tokenize

# An identifier question needs a term found in this many other documents at most.
# Counted by document, not chunk: every chunk carries its article's title, so a
# term from the title appears in every chunk of that article.
IDENTIFIER_MAX_OTHER_DOCS = 2
# A paraphrase may share at most this share of its terms with a target chunk.
PARAPHRASE_MAX_OVERLAP = 0.3
MIN_QUESTIONS_PER_CHANGED_DOC = 2

Corpora = Mapping[int, Mapping[str, Document]]


def _chunk_tokens(corpus: Mapping[str, Document]) -> dict[tuple[str, str], set[str]]:
    tokens: dict[tuple[str, str], set[str]] = defaultdict(set)
    for doc in corpus.values():
        for chunk in chunk_document(doc):
            tokens[(doc.doc_id, chunk.section)] |= set(tokenize(chunk.text))
    return tokens


def _changed_docs(before: Mapping[str, Document], after: Mapping[str, Document]) -> dict[str, str]:
    """doc_id -> "added", "edited" or "deleted" between two versions."""
    changes = {d: "added" for d in after.keys() - before.keys()}
    changes |= {d: "deleted" for d in before.keys() - after.keys()}
    changes |= {
        d: "edited" for d in before.keys() & after.keys() if before[d].body != after[d].body
    }
    return changes


def lint(questions: list[Question], corpora: Corpora) -> list[str]:
    versions = sorted(corpora)
    tokens = {v: _chunk_tokens(corpora[v]) for v in versions}
    problems: list[str] = []

    for q in questions:
        q_terms = set(tokenize(q.text))
        if not q_terms:
            problems.append(f"{q.id}: no searchable terms")
            continue
        answerable = [v for v in versions if q.expected_at(v)]
        if not answerable:
            problems.append(f"{q.id}: not answerable in any version")
        for v in answerable:
            targets = {(e.doc_id, e.section) for e in q.expected_at(v)}
            missing = sorted(t for t in targets if t not in tokens[v])
            if missing:
                problems.append(f"{q.id} v{v}: target section not found: {missing}")
                continue
            if q.segment == "identifier":
                target_docs = {doc_id for doc_id, _ in targets}
                rare = [
                    term for term in q_terms
                    if any(term in tokens[v][t] for t in targets)
                    and len({doc for (doc, _), toks in tokens[v].items()
                             if doc not in target_docs and term in toks})
                    <= IDENTIFIER_MAX_OTHER_DOCS
                ]
                if not rare:
                    problems.append(f"{q.id} v{v}: no term is rare outside the target documents")
            if q.segment == "paraphrase":
                for t in sorted(targets):
                    overlap = len(q_terms & tokens[v][t]) / len(q_terms)
                    if overlap >= PARAPHRASE_MAX_OVERLAP:
                        problems.append(
                            f"{q.id} v{v}: shares {overlap:.0%} of its terms with {t[0]} / {t[1]}"
                        )

    targeted_docs = {e.doc_id for q in questions for e in q.expect}
    all_docs = set().union(*(corpora[v].keys() for v in versions))
    for doc_id in sorted(all_docs - targeted_docs):
        problems.append(f"coverage: {doc_id} is not the target of any question")

    for before, after in zip(versions, versions[1:]):
        for doc_id, change in sorted(_changed_docs(corpora[before], corpora[after]).items()):
            # A deleted document is covered by questions that expected it just before deletion.
            at = before if change == "deleted" else after
            count = sum(1 for q in questions if doc_id in {e.doc_id for e in q.expected_at(at)})
            if count < MIN_QUESTIONS_PER_CHANGED_DOC:
                problems.append(
                    f"coverage: {doc_id} is {change} in v{before} to v{after} "
                    f"but only {count} question(s) target it at v{at}"
                )
    return problems
