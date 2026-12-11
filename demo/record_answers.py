"""Record the answer card: what a model says from a correct top 5 and from a
faulted one, for a handful of questions where the fault puts stale content in
front of the answer.

    python demo/record_answers.py --dry-run   # show the selection and prompts, no calls
    python demo/record_answers.py             # call the API once per answer, write demo/answers.json

Needs ANTHROPIC_API_KEY in the environment or in .env at the project root.
The page never calls a model; it shows these recorded answers with the model,
date and commit they came from.
"""

import argparse
import json
import os
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from retrieval_ci.embedding import SentenceTransformerEmbedder, read_pin
from retrieval_ci.gitcorpus import load_all_versions
from retrieval_ci.harness import _questions_for, version_steps
from retrieval_ci.index import MemoryIndex
from retrieval_ci.ingest import Fault
from retrieval_ci.labels import load_questions
from retrieval_ci.run import build_base, check_update

ROOT = Path(__file__).resolve().parents[1]
MODEL = "claude-haiku-5-5"
# Faults whose harm a reader sees as a wrong fact, and how many questions each.
# mixed_embed and table_split mostly cost rank, which the page already shows.
FAULTS = {Fault.NO_RETIRE: 3, Fault.NO_CURRENT_FILTER: 3, Fault.ORPHAN_ON_DELETE: 2}
SYSTEM = (
    "You answer customer questions for the Kesar Pay help centre. Use only the help-centre "
    "excerpts in the message. Answer in at most two sentences. If the excerpts do not answer "
    "the question, say that."
)


def prompt(question: str, chunks: list[str]) -> str:
    excerpts = "\n\n".join(f"<excerpt>\n{c}\n</excerpt>" for c in chunks)
    return f"{excerpts}\n\nCustomer question: {question}"


def select(corpora, questions, embedder, fault_embedder):
    """Questions where the faulted top 5 ranks a retired or deleted chunk above
    the current answer. Preferred: the stale chunk is an older version of the
    answer's own article, so the two versions likely state different facts.
    Deterministic: ties go to step order, then question order."""
    candidates = []
    for s_i, update in enumerate(version_steps(corpora)):
        qs = _questions_for(update, questions)
        base = build_base(update.base, update.base_version, qs, embedder)
        clean = check_update(
            lambda name: MemoryIndex(), base, update.base, update.head, update.head_version, qs, embedder,
        )
        for fault in FAULTS:
            faulted = check_update(
                lambda name: MemoryIndex(), base, update.base, update.head, update.head_version,
                qs, embedder, frozenset({fault}), fault_embedder,
            )
            texts = {r.chunk_id: r.text for r in (*clean.records, *faulted.records)}
            for q_i, (c, f) in enumerate(zip(clean.results, faulted.results)):
                if c.method != "bm25" or c.hit_rank is None:
                    continue
                stale = [h for h in f.hits
                         if h.doc_id not in update.head or h.doc_version != update.head[h.doc_id].doc_version]
                if not stale or stale[0].rank >= (f.hit_rank or 6):
                    continue
                same_article = stale[0].doc_id in {e.doc_id for e in c.expected}
                q = next(q for q in qs if q.id == c.question_id)
                candidates.append(((not same_article, s_i, q_i), fault, {
                    "question_id": q.id, "question": q.text, "step": update.id, "fault": fault.value,
                    "method": "bm25",
                    "clean": {"chunks": [h.chunk_id for h in c.hits]},
                    "faulted": {"chunks": [h.chunk_id for h in f.hits]},
                    "_texts": {"clean": [texts[h.chunk_id] for h in c.hits],
                               "faulted": [texts[h.chunk_id] for h in f.hits]},
                }))
    picked = []
    for fault, wanted in FAULTS.items():
        for _, _, item in sorted((c for c in candidates if c[1] == fault), key=lambda c: c[0]):
            if sum(p["fault"] == fault.value for p in picked) >= wanted:
                break
            if all(p["question_id"] != item["question_id"] for p in picked):
                picked.append(item)
    return picked


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    embedder = SentenceTransformerEmbedder(read_pin("primary", ROOT / "models.lock.json"))
    fault_embedder = SentenceTransformerEmbedder(read_pin("fault", ROOT / "models.lock.json"))
    with tempfile.TemporaryDirectory() as workdir:
        corpora = load_all_versions(ROOT, Path(workdir))
    items = select(corpora, load_questions(ROOT / "eval" / "labels" / "questions.jsonl"), embedder, fault_embedder)

    for item in items:
        print(f"{item['question_id']} {item['step']} {item['fault']}: {item['question']}")
        print(f"  clean   {', '.join(item['clean']['chunks'])}")
        print(f"  faulted {', '.join(item['faulted']['chunks'])}")
    print(f"{len(items)} questions, {2 * len(items)} calls to {MODEL}")
    if args.dry_run:
        return 0

    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is not set (environment or .env)")
    import anthropic

    client = anthropic.Anthropic()
    served_model, tokens = None, {"input": 0, "output": 0}
    for item in items:
        texts = item.pop("_texts")
        for side in ("clean", "faulted"):
            response = client.messages.create(
                model=MODEL, max_tokens=1024, system=SYSTEM,
                messages=[{"role": "user", "content": prompt(item["question"], texts[side])}],
            )
            if response.stop_reason != "end_turn":
                raise SystemExit(f"{item['question_id']} ({side}) stopped with {response.stop_reason}; nothing written")
            item[side]["answer"] = "".join(b.text for b in response.content if b.type == "text").strip()
            served_model = response.model
            tokens["input"] += response.usage.input_tokens
            tokens["output"] += response.usage.output_tokens
        item.pop("question")

    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    out = {
        "model": served_model,
        "date": date.today().isoformat(),
        "commit": commit,
        "calls": 2 * len(items),
        "tokens": tokens,
        "note": (
            f"One call per answer, recorded as returned, with the five BM25 chunks as the only context: "
            f"{tokens['input']:,} input and {tokens['output']:,} output tokens in all. "
            f"The prompt is in demo/record_answers.py."
        ),
        "items": items,
    }
    (ROOT / "demo" / "answers.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote demo/answers.json: {out['calls']} answers from {served_model}, {tokens}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
