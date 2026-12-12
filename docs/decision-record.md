# ADR-001: Test every index update against a clean rebuild and a labeled question set

Status: Proposed, 2026-12-09

## Context

A RAG system's index changes whenever documents are added, edited or deleted. Most of those updates are incremental: new chunks are written, old ones should be retired, deleted documents should lose their chunks. When one of those steps is wrong, nothing errors. Retrieval keeps returning chunks, the model keeps answering fluently, and users get last year's fee or a policy that no longer exists.

Teams usually notice through complaints. Aggregate metrics rarely help: an index can hold 90% hit@5 overall while every question about one changed document fails.

The failures that cause this are few and well known:

- an upsert that writes the new version of a document without retiring the old one
- a delete that removes the source file but leaves its chunks in the index
- part of the corpus re-embedded with a different model
- a query path that forgets the `is_current` filter
- a chunker change that splits content the old chunker kept together, such as tables

All of them are bugs in the indexing pipeline, not in the model, so they can be tested without one.

This project also builds the RAG stack that later projects reuse: Erasure Proof deletes a person's data from it by `subject_ids`, and Injection Bench runs an agent over it.

## Decision

1. **The CI replays the update the way production would apply it.** On every change to the corpus, the ingest code or the labeled set, the job builds the index at the merge base, applies the head's corpus diff incrementally with the head's ingest code, and checks the result. Rebuilding from scratch on every run would hide exactly the bugs this project exists to catch, since they only appear in incremental updates.
2. **A clean rebuild at head is the reference.** The job also builds the head corpus from scratch. Invariant checks compare the incrementally updated index with the rebuild for every document the update added, edited or deleted: the same chunk IDs, content hashes and embedding model. Across the whole index they also require one current version per `doc_id`, no current chunks for deleted documents and one embedding model. Unchanged documents are not compared with the rebuild, because the update did not touch them; a change that needs every document re-indexed, such as a new chunker, is a separate decision. These checks need no queries, and the target is to catch every seeded case.
3. **Behavioral checks run the labeled questions.** For each question the job records the top-k chunks and their ranks on the updated index and on the base index. It fails when an old version or a deleted document appears in the top-k for a question whose answer changed, or when hit@k for any segment drops past its threshold. The report lists the individual questions that went from hit to miss, with the chunks retrieved and their ranks, not only the percentages.
4. **There is no stored baseline.** The base results are computed in the same job, on the same runner, from the merge base. A baseline file in the repo could be edited in the PR it is meant to judge, and a baseline taken from the previous commit lets a regression become the new normal.
5. **Store: LanceDB, embedded.** It keeps vectors, BM25 full-text search and scalar filters in one dataset on local disk, so CI needs no server and no secret. It deletes by predicate, which Erasure Proof needs. Each chunk row carries `chunk_id`, `doc_id`, `doc_version`, `section`, `text`, `content_hash`, `embed_model_id`, `is_current` and a `subject_ids` list, empty here, reserved for personal data in later projects. It is a list because one support ticket can name two customers. A retired version stays in the index with `is_current` set to false, so older versions can still be queried and compared. Physical deletion of rows is Erasure Proof's job.
6. **Embeddings: a small local model, pinned by name and revision.** Runs are deterministic, cost nothing and need no API key. Every chunk records the model that embedded it. The mixed-model check reads that field, not the vector length: two models with the same dimension produce vectors that fit the index and search without error, so a dimension check would pass while retrieval quietly degrades. The seeded fault uses two models of the same dimension for that reason.
7. **Both retrieval methods are tested, reported separately.** BM25 and dense search fail differently: exact identifiers depend on BM25, paraphrases on dense. One combined score would hide a failure in either. Both score the records exported from the index, with exact search and a tokenizer written in this project, rather than going through LanceDB's search. At a few hundred chunks exact scoring is cheap, and the browser demo can reproduce it exactly; matching LanceDB's own full-text tokenizer in JavaScript would not be practical. A production index of millions of chunks would use the store's approximate search, and the CI would test that path instead.
8. **No model in CI.** The checks test retrieval, which is deterministic and free to run. Claude is used offline only. The corpus and the paraphrase questions are drafted in a Claude chat session, with no API calls, and reviewed by hand before they join the repository. The API is used for one thing: recording answers for about 8 questions on a healthy and a faulty index for the demo, about 16 calls on the cheapest model tier. Those answers have to come from real calls through the pipeline, since the demo labels them as recorded runs.
9. **Labels carry a validity range.** Each labeled question names the expected `doc_id` and section, valid from one corpus version to another. A legitimate edit closes the old label and opens a new one in the same PR. Without this, every correct document update would read as a regression.
10. **The corpus is synthetic, with a scripted history.** It is the help centre and policy documents of a fictional company, tagged `v1` to `v6` in git. Each version after the first makes one kind of change: new documents, a changed fee, a deleted policy, a renamed product, reformatted tables. Every failure has to be seeded and labeled on purpose, and Erasure Proof needs synthetic personal records added to the same corpus later.
11. **Faults are flags in the ingest code.** The evaluation harness switches each fault on, applies a version change, and records whether the CI caught it. A set of clean, legitimate corpus changes runs the same way to measure false alarms.
12. **The checks work on plain records, not LanceDB calls.** Ingest is a function from one set of chunk records and a corpus diff to the next set. The same check code reads records from LanceDB in CI and from a JSON bundle in the browser demo, where a JavaScript port runs under a parity test against the Python results.
13. **A changed chunker fails the update.** The CI chunks the base corpus with the base code and with the head code; if any article chunks differently, the update fails and asks for a deliberate full reindex. An incremental update re-chunks only the articles it touches, so a new chunker leaves the index split between two chunkings. The first evaluation showed the questions alone catch this poorly: a chunker that broke tables into bare rows was caught in 1 of 9 applicable runs, because the prose around each table still ranked. This check catches any chunker change, including a real improvement, which is the point: re-chunking is a decision, not a side effect.

## Alternatives rejected

| Option | Why not |
|---|---|
| Rebuild the index from scratch on every run | Production updates are incremental. A clean rebuild is always correct, so it cannot show the bugs that matter. Kept as the reference to compare against. |
| Judge answer quality with an LLM grader in CI | Costs money per run, varies between runs, and needs an API key in CI. A retrieval miss is the cause worth catching, and it is deterministic. |
| Managed vector database on a free tier | Adds a secret to CI and a network dependency to every run, and free clusters are suspended when idle. The checks need nothing a managed store offers. |
| API embedding model | Choosing the best embedder is out of scope. It adds cost, a secret and run-to-run drift between provider model updates. |
| Stored baseline file | Can be edited in the PR it judges, and goes stale. Computing the base in the same job removes both problems. |
| Detect mixed embeddings by vector dimension | Two models with the same dimension pass a dimension check and still corrupt similarity scores. |
| A real public docs corpus with its own git history | More credible on first read, but its edits do not line up with the failure classes, so most changes would test nothing and the demo would have no clear story per version. |
| Rely on the questions to catch a chunker change | Measured: 1 of 9 applicable runs caught. A table split into rows still leaves the section's prose ranking. |
| One aggregate hit@k gate | An index can hold a high overall score while one segment fails completely. Gates are per segment, and per question flips are listed. |

## Consequences

- Each CI run indexes the corpus three times: base, incremental head, clean head. With a corpus of about 50 documents on a local model this is expected to take a few minutes on a standard runner. The evaluation measures it.
- The CI catches regressions on labeled questions only. A document no question touches can break unseen. Label coverage per document is reported so the gap is visible, and questions from real failures are added to the set.
- Thresholds on small segments are coarse. With about 22 questions per segment, one question is roughly 4.5 percentage points, so a segment gate is set in whole questions, not percentages.
- Results must be identical between runs for a gate to mean anything. The model revision is pinned, embedding runs on CPU, and ties in ranking break on `chunk_id`. The false-alarm rate on clean changes is a gating metric for that reason.
- Pull requests from forks get a read-only token, so the report goes to the job summary and an artifact. The PR comment is posted only for branches in the same repository.
- A PR that edits labels and corpus together is normal, since a fee change needs its label updated. The report lists every label change next to the results, and `eval/` is covered by CODEOWNERS.
- The demo needs every chunk variant of every version embedded with both models, plus every labeled question, exported ahead of time. Free-text dense search in the browser would need the embedding model running there and is left out of the first version. BM25 runs on any text.
