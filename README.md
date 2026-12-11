# Retrieval CI

Retrieval CI runs regression tests on a RAG index every time the documents or the indexing code change. It applies each change to the index the way a production pipeline would, compares the result with a clean rebuild, and runs 66 labelled questions against it. A pull request that would leave old or deleted content in search results fails before it is merged.

It runs on GitHub Actions with a small local embedding model: no API key, no model calls and no cost per run.

**[Try the demo](https://amithchatriki.github.io/retrieval-ci/)**: switch on a fault and watch the checks run in your browser, over the same index data and questions the CI uses.

## Why

When an incremental index update goes wrong, nothing errors. Search still returns chunks and a model still answers fluently, but the answer comes from last month's fee table or from a policy that was withdrawn. Accuracy numbers rarely show it, because the right chunk is usually still in the top 5. It just has the stale chunk next to it.

## What a failing pull request looks like

[Pull request #5](https://github.com/AmithChatriki/retrieval-ci/pull/5) raises the Kesar Pocket daily spending limit from ₹5,000 to ₹10,000 in one help article. It also carries a one-line bug in the update code: edited articles no longer retire their old version.

- The unit tests failed.
- The retrieval job failed with 18 findings: the edited article had two current versions, it no longer matched a clean rebuild, and chunks from its retired version appeared 16 times in the top 5 of 10 questions.
- Hit@5 did not change in any segment, and MRR fell by at most 0.025. A check on scores alone would have passed it.

After the fix in commit `1940d88`, both jobs passed and the comment on the pull request changed from FAIL to PASS. The pull request stays open as an example and is not meant to be merged.

## What it checks

| Check | Fails when |
|---|---|
| Current versions | An article has more than one current version, or a deleted article still has current chunks |
| Embedding model | Current chunks come from more than one embedding model, read from each chunk's recorded model rather than its vector size |
| Against a clean rebuild | An article the change touched differs, chunk for chunk, from a rebuild of the same corpus from scratch |
| Chunker drift | The change would chunk unchanged articles differently, which needs a deliberate full reindex |
| Stale results | A retired version or a deleted article appears in any question's top 5 |
| Flips | Two or more questions in one segment go from hit to miss (one is a warning) |

Questions are split into three segments: exact identifiers such as error codes, paraphrases, and questions whose answer only makes sense with its section heading. BM25 and dense retrieval are scored separately, since they fail in different ways. Each label names the article and section that answers it and the corpus versions it is valid for, so a correct edit does not read as a regression.

The base of every comparison is indexed by the base commit's own code, in the same CI run. There is no stored baseline file that a pull request could edit.

## How well it works

The evaluation harness applies every corpus version change and 20 hand-written edits, once with correct indexing and once with each of five faults switched on. Thresholds were tuned on the dev split; these are the held-out results from [eval/results/latest.md](eval/results/latest.md):

| Fault | Caught |
|---|---|
| Edited articles keep their old version current | 8 of 8 |
| Deleted articles keep their chunks | 3 of 3 |
| Changed articles embedded by a second model | 9 of 9 |
| Search ignores the current-version flag | 8 of 8 |
| Chunker splits table rows from their headings | 10 of 10 |

- Clean held-out runs: 0 of 22 failed, 2 warned.
- The same inputs give the same verdicts on a second run, and the same numbers on macOS and on the GitHub Actions runner.
- The whole harness takes 10 seconds on a laptop CPU. Search takes under 0.2 ms per query at p95; embedding a query takes about 6 ms.

The table-splitting fault was caught in only 1 of 9 runs before the chunker drift check was added: the prose around each broken table still ranked well enough. [eval/results/history.md](eval/results/history.md) records each change to the checks and what it did to these numbers.

## Run it

Needs Python 3.12 or later.

```
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
retrieval-ci lint-labels                       # labels against every corpus version
retrieval-ci check                             # index the corpus as it is now and run every check
retrieval-ci check --base v4 --head v5         # replay one version change
retrieval-ci check --base v4 --head v5 --fault no_retire
retrieval-ci evaluate                          # the full fault matrix, writes eval/results/
```

The first run downloads the two embedding models at the revisions pinned in `models.lock.json`.

## Limitations

- The corpus is synthetic: the help centre of Kesar Pay, a fictional payments company, 42 to 48 articles across six tagged versions. It was written to contain the kinds of change that break indexes, not to resemble any real company's documents.
- 66 questions is enough to gate on counts per segment, not to measure retrieval quality. Paraphrase questions are the weak segment, and one of them (q-006) is a known miss that rewording did not fix.
- Retrieval is exact search over records exported from LanceDB. A production index of millions of chunks would use the store's approximate search, and the checks would need to run against that path.
- Any chunker change fails the update, including a real improvement. That is deliberate: re-chunking should be a decision, but it means such a change needs a full reindex outside this check.

## Design documents

- [Decision record](docs/decision-record.md): what the CI does and the alternatives rejected
- [Evaluation design](docs/evaluation.md): corpus versions, labels, faults, gates
- [Threat model](docs/threat-model.md): what could make the CI pass when it should fail

## License

MIT. See [LICENSE](LICENSE).
