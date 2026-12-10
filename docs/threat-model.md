# Threat model: Retrieval CI

## Scope

Retrieval CI exists to stop a silent failure: an index update that makes retrieval worse without any error. The main adversary is accident, a correct-looking change to ingest code or the corpus that breaks retrieval. The second is a contributor, honest or not, who makes a failing check pass by changing the test instead of the code. Attacks on the model, on the runner's infrastructure or on GitHub itself are out of scope.

The corpus is synthetic. No real personal data enters the repository, the CI or the demo.

## Assets

| ID | Asset | Why it matters |
|---|---|---|
| A1 | Labeled question set and its validity ranges | Defines what "correct retrieval" means. Editing it changes the verdict without changing the system. |
| A2 | Check logic and per-segment thresholds | A loosened threshold turns a failure into a pass. |
| A3 | Index state after an update | The thing under test. |
| A4 | CI verdict and report | Merge decisions rest on it. A report that is wrong in either direction gets ignored. |
| A5 | Pinned embedding model and dependencies | A changed model or library changes every score. |
| A6 | Recorded demo data: CI runs and model answers | Published on the portfolio site as evidence. |
| A7 | Anthropic API key | Used locally for one job: recording about 16 demo answers. Questions and corpus are drafted without it. |

## Trust boundaries

| ID | Boundary | What crosses it |
|---|---|---|
| TB1 | Pull request author to CI runner | Code, corpus and label changes that the runner executes and judges. |
| TB2 | Fork to repository | Code from outside the repository, run by the repository's workflow. |
| TB3 | Package and model registries to runner | Python packages and embedding model weights downloaded at run time. |
| TB4 | Corpus text to model (offline recording only) | Document text placed in a prompt to record demo answers. |
| TB5 | Recorded data to public site | Results shown to visitors as genuine runs. |

## Data flow

Pull request opened, workflow starts, runner checks out the merge base and the head, base index is built from the base corpus, head ingest code applies the corpus diff to a copy of it, head corpus is also rebuilt from scratch, invariant checks compare the updated index with the rebuild, labeled questions run against the base and updated indexes, report is written to the job summary and an artifact (and a PR comment for same-repository branches), job passes or fails.

## Threats

| ID | Threat | Boundary | Mitigation | Residual |
|---|---|---|---|---|
| T1 | A retrieval regression on content no labeled question covers | TB1 | Label coverage per document reported; questions added from every real failure | Unlabeled content can still break unseen. |
| T2 | Labels edited in the same PR to match a regression | TB1 | `eval/` under CODEOWNERS; the report lists every label added, closed or changed next to the results | A reviewer who approves without reading the list. |
| T3 | Thresholds loosened in the same PR | TB1 | Thresholds live in `eval/`, under CODEOWNERS; the report prints any threshold change at the top | Same as T2. |
| T4 | Baseline edited or allowed to drift | TB1 | No stored baseline; the base is computed from the merge base in the same job | None expected. |
| T5 | Non-deterministic results cause false alarms, and people learn to ignore the CI | TB1 | Pinned model revision, CPU embedding, ties broken on `chunk_id`; false-alarm rate on clean changes is a gating metric | Library updates that change numerics, caught by a pinned lock file. |
| T6 | A check passes vacuously: an empty index has no stale chunks | TB1 | Each check asserts its preconditions (index row count, every labeled question executed, every current document indexed) and fails if they do not hold | None expected. |
| T7 | Aggregate score hides a failing segment | TB1 | Gates per segment and per retrieval method; per-question flips listed | Very small segments, where one question moves the rate a lot. Gates are set in whole questions. |
| T8 | Fork PR runs code with a write token or secrets | TB2 | `pull_request` trigger only, never `pull_request_target`; the workflow holds no secrets; read-only token for forks | None expected. |
| T9 | Embedding model weights change or disappear upstream | TB3 | Model pinned by revision, cached between runs, hash checked after download | Registry outage blocks CI until the cache is warm. |
| T10 | Compromised Python dependency runs on the runner | TB3 | Lock file with hashes; few dependencies; no secrets on the runner to steal | A compromised pinned version. |
| T11 | Corpus text steers the model during answer recording | TB4 | Recording runs locally on a corpus written and reviewed for this project; document text is placed in the prompt as delimited data | Low, since the corpus is controlled. |
| T12 | Recorded results shown as live | TB5 | Every demo panel shows where its numbers come from; recorded files carry model, date and commit SHA, and the demo build fails if any is missing | None expected. |
| T13 | API key leaks | TB1 | Key in a local `.env` only, ignored by git; never used in CI; GitHub secret scanning on | A key pasted into a file by hand. |

## What it can and cannot do

It can show that an incremental index update matches a clean rebuild, that no retired or deleted content is still retrievable, and that retrieval for every labeled question and segment is no worse than at the merge base. It reports the failing questions with the chunks retrieved and their ranks.

It cannot judge answer quality, catch regressions on content no labeled question covers, choose the best embedding model or chunking strategy, or test a production index it never sees. It tests changes against a baseline, not the baseline's own quality.
