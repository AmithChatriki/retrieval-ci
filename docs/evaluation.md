# Evaluation design: Retrieval CI

The headline number is the catch rate: the share of faulty index updates that the CI fails. It is reported next to the false-alarm rate on clean updates, because a CI that fails every change catches every fault.

Three things are measured: the CI as a detector (does it fail the right updates, for the right reason), the retrieval readings it relies on (are they stable enough to gate on), and the demo (does the browser port give the same verdicts as the Python CI).

## The corpus

The help centre and policy documents of a fictional payments company, written as Markdown with front matter (`doc_id`, `title`, `category`, `audience`, `doc_version`, `updated`). A third of the documents carry tables, because tables are where chunking goes wrong, and several pages carry worked examples whose figures must change when a fee changes. All of it is synthetic.

The corpus has six versions, tagged in git. Each version after the first makes one kind of change:

| Version | Change | Documents | What it exercises |
|---|---|---|---|
| v1 | Base corpus | 42 | Initial build |
| v2 | New product line added | +6 (48) | Additions; new content competing with old for rank |
| v3 | Fees and limits changed, in prose and in tables | 4 edited | Retirement of old versions; answers that change |
| v4 | Three policies withdrawn | 3 deleted (45) | Deletes |
| v5 | A product renamed everywhere it appears | 14 edited | Identifier questions whose exact term changes; one change touching a third of the corpus |
| v6 | Fee tables reformatted, facts unchanged | 5 edited | Chunking of tables; edits that should change nothing |

On top of the tagged versions there are 20 small clean scenarios in `eval/scenarios.yaml`: patches a real docs team would make, such as fixing a hyphen, adding an FAQ section, moving a section, adding a table row, adding an article, or withdrawing a page and folding its content into another. Each is applied to one of the tagged versions. When a scenario withdraws an article, questions stop expecting that article as an answer. They exist to measure false alarms and to give each fault more places to show up.

That gives 25 updates in total: 5 version transitions and 20 scenarios.

## Labeled questions

Stored as JSONL in `eval/labels/questions.jsonl`:

```json
{"id": "q-031", "text": "What is the daily limit for Lite wallet transfers?",
 "segment": "context",
 "expect": [
   {"doc_id": "lite-wallet-limits", "section": "Daily limits", "from": "v1", "to": "v2"},
   {"doc_id": "lite-wallet-limits", "section": "Daily limits", "from": "v3", "to": null}
 ],
 "changed_value": {"v2": "INR 2,000", "v3": "INR 5,000"}}
```

`expect` names every chunk that answers the question, each valid for a range of versions. More than one entry can be valid at once, because the corpus repeats some facts on purpose: a card fee is on the card fees page and in the schedule of charges, and either is a correct retrieval. A version with no valid entry means the corpus no longer answers the question, as for a withdrawn policy. `changed_value` is optional: the old and new values of a fact that changes, used to check the recorded answers in the demo.

### Segments

| Segment | What a question looks like | Which retrieval method it leans on |
|---|---|---|
| Identifier | Contains an exact term from the target chunk: an error code, a plan name, a fee name | BM25 |
| Paraphrase | Asks for the same fact in different words from the document | Dense |
| Context | The answering chunk only makes sense with its heading or table header, such as a table row whose product name sits in the section title | Both; depends on the chunker carrying headings into chunks |

Two rules are checked by a script, not by eye. Every identifier question contains at least one token that appears in its target chunk and in no more than 2 other documents. Rarity is counted by document, not chunk, because every chunk carries its article's title. Every paraphrase question shares less than 30% of its content words with its target chunk.

### Size

- 22 questions per segment, 66 in total.
- Every document is the target of at least one question in at least one version.
- Every document changed in a version transition is the target of at least 2 questions, so each change has something to detect it.

Questions are drafted in a Claude chat session from the corpus text, with no API calls, then reviewed by hand. A question that fails either script rule, or whose label is ambiguous on reading, is rewritten or dropped.

## Faults

Each fault is a flag in the incremental ingest path. The clean rebuild path never reads the flags, which matches how these bugs appear in practice: the bulk loader is correct, the incremental job drifts.

| Fault | What the buggy update does | Applies when the update | Expected to be caught by |
|---|---|---|---|
| `no_retire` | Writes the new version of a document and leaves the old one marked current | Edits a document | Invariant (one current version per `doc_id`); behavioral (old version in top 5) |
| `orphan_on_delete` | Removes a deleted document from the source list but not its chunks | Deletes a document | Invariant (no chunks for deleted documents); behavioral (deleted document retrievable) |
| `mixed_embed` | Embeds changed chunks with a second model of the same dimension | Adds or edits a document | Invariant (one `embed_model_id`); behavioral (dense hit@5 drop) |
| `no_current_filter` | Query path drops the `is_current` filter | Any update that leaves retired versions in the index | Behavioral only. The index and the chunking are correct, so every other check passes. |
| `table_split` | Chunker splits tables into bare rows, without the title, heading or header row | Always: it is a change to the code, so it is present whatever the update touches | Chunker drift (the base corpus chunks differently under the head's code); behavioral (context questions flip). The clean rebuild uses the same chunker, so the rebuild comparison cannot see it. |

The CI has three layers, and the last two faults show why. Invariant checks compare the updated index with a rebuild that runs the same head code, so a bug in the query path or in the chunker itself looks correct to them. A chunker drift check compares how the base and head code chunk the same base text, which catches any chunker change. A query-path bug changes neither the index nor the chunking, so only the questions can see it.

The chunker drift check was added after the first evaluation. With questions alone, `table_split` was caught in 1 of 9 applicable runs: breaking a table into rows leaves the prose around it, with its heading, still ranking. See `eval/results/history.md`.

### The test matrix

Every fault is run on every one of the 25 updates: 125 runs. A run is **applicable** when the fault actually changes the index, the query results, or how the code chunks the base corpus, compared with correct ingest. Applicable runs measure catch rate. A run where the fault changes nothing, such as `orphan_on_delete` on an update with no deletes, joins the clean set alongside the 25 correct updates and measures false alarms.

## Metrics

| Metric | Definition |
|---|---|
| Catch rate | Applicable faulty runs that the CI fails, per fault. Reported as counts ("14 of 15"), since the counts are too small for rates to mean much. |
| Attribution | Of the caught runs, the share where at least one failing check is one the table above expects for that fault. A catch through an unrelated check still fails the update, but points the reviewer at the wrong cause. |
| False-alarm rate | Clean runs that the CI fails or warns on. |
| hit@1, hit@5, MRR | Per segment and per retrieval method, on the base and updated indexes. A hit is a chunk from an expected section at the document's current version. For context questions the chunk must also carry its section heading in its text: a bare table row from the right section cannot answer the question, because the reader cannot tell what the row is about. These are readings the CI gates on, not targets for retrieval quality. |
| Flips | Questions that hit at k=5 on the base index and miss on the updated index, or the reverse, listed by ID. |
| Determinism | The same commit run twice gives identical rankings and verdicts. |
| Query latency | p50 and p95 per retrieval method, measured locally. |
| CI wall time | p95 over the evaluation runs on a standard GitHub-hosted Linux runner. |
| Cost per run | Model spend per CI run. Expected to be zero, since CI uses a local embedding model and no LLM. Reported so the claim is checked, not assumed. |
| Demo parity | The browser port's top 5 and verdicts match the Python CI on every one of the 125 runs plus the 25 clean updates. |

## CI gates

These are the rules the CI itself applies to an update. Provisional until the first baseline run, and set on the dev split only (see below).

| Check | Fails the update when | Warns when |
|---|---|---|
| Invariants | Any invariant is violated | Never; invariants are exact |
| Preconditions | The index is empty, a current document has no chunks, or any labeled question did not run | Never |
| Stale or withdrawn content | A retired version or a deleted document appears in the top 5 for any labeled question | Never |
| Segment flips | 2 or more questions in one segment flip from hit to miss at k=5, for either method | 1 question flips |
| MRR | Never on its own | MRR drops by more than 0.05 in any segment |

Flip gates are set in whole questions. With 22 questions in a segment, one question is about 4.5 percentage points, so a percentage threshold would really be a question count anyway, and saying so is clearer.

## Pass thresholds for the CI as a detector

| Gate | Threshold |
|---|---|
| Catch rate, `no_retire`, `orphan_on_delete`, `mixed_embed`, `table_split` | Every applicable run |
| Catch rate, `no_current_filter` | All but at most 1 applicable run |
| Attribution | 90% or higher of caught runs |
| False alarms, fail | 0 clean runs |
| False alarms, warn | 2 clean runs or fewer |
| Determinism | No differences |
| CI wall time, p95 | 10 minutes or less |
| Demo parity | No differences |

Faults with a deterministic check behind them must always be caught: an exact check that misses is a bug in the check. The behavior-only fault depends on a labeled question touching the affected content, so one miss is tolerated and each miss is written up as a coverage gap.

## Dev and held-out split

The 25 updates are split by update, not by run, so a fault and its clean counterpart never land on different sides.

- **Dev:** transitions v1 to v2, v2 to v3, v3 to v4, and 12 scenarios. Gates are tuned here.
- **Held-out:** transitions v4 to v5, v5 to v6, and 8 scenarios. Run only to report results, and every run is logged.

The held-out scenarios are picked so that every fault has at least 3 applicable runs there, including at least one delete for `orphan_on_delete` and at least one table edit for `table_split`.

## The demo answer card

For 8 questions whose answer changes between versions, the cheapest Claude model is called once with the top 5 chunks from the correct index and once with the top 5 from an index built under `no_retire`: 16 calls in total, recorded with the model name, date and commit. Each answer is checked in code for `changed_value`: does the faulty-index answer state the old value? The card shows the answers as recorded, with that check's result. The model name and price are confirmed in the current Anthropic docs before the run.

## Reporting

- `eval/results/latest.md` and `latest.json`: run date, commit, corpus tag, and every table above.
- `eval/results/history.md`: one row per change to the checks, gates or labels, with the metrics it moved and whether it was kept.
- `eval/results/coverage.md`: questions per document and per changed document in each transition, so uncovered content is visible.
