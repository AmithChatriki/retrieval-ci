<!-- retrieval-ci -->
## Retrieval CI: FAIL

Base `4b9e751` (corpus v6) to head `cd2f189` (corpus v7). 18 failure(s), 0 warning(s), 175 chunk rows after the update.

### Findings

| | Check | Detail |
|---|---|---|
| FAIL | `current_versions` | lite-limits has current chunks for versions [3, 4]; the corpus is at version 4 |
| FAIL | `against_rebuild` | lite-limits: 3 current chunk(s) not in a clean rebuild, 0 chunk(s) from the rebuild missing |
| FAIL | `stale_results` | q-001 (bm25) rank 1: lite-limits@3#02 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-008 (dense) rank 1: lite-limits@3#02 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-008 (dense) rank 4: lite-limits@3#01 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-021 (bm25) rank 4: lite-limits@3#02 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-025 (bm25) rank 4: lite-limits@3#02 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-025 (dense) rank 4: lite-limits@3#02 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-026 (bm25) rank 1: lite-limits@3#02 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-026 (dense) rank 5: lite-limits@3#02 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-030 (bm25) rank 1: lite-limits@3#01 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-041 (bm25) rank 5: lite-limits@3#01 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-048 (dense) rank 5: lite-limits@3#00 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-063 (dense) rank 3: lite-limits@3#01 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-066 (bm25) rank 2: lite-limits@3#01 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-066 (bm25) rank 4: lite-limits@3#02 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-066 (dense) rank 1: lite-limits@3#01 is version 3, retired by version 4 |
| FAIL | `stale_results` | q-066 (dense) rank 3: lite-limits@3#02 is version 3, retired by version 4 |

### Retrieval by segment

| Method | Segment | hit@5 base | hit@5 head | MRR base | MRR head |
|---|---|---|---|---|---|
| bm25 | identifier | 19 of 20 | 19 of 20 | 0.875 | 0.867 |
| bm25 | paraphrase | 6 of 19 | 6 of 19 | 0.168 | 0.166 |
| bm25 | context | 19 of 20 | 19 of 20 | 0.698 | 0.689 |
| dense | identifier | 19 of 20 | 19 of 20 | 0.787 | 0.787 |
| dense | paraphrase | 14 of 19 | 14 of 19 | 0.518 | 0.518 |
| dense | context | 18 of 20 | 18 of 20 | 0.712 | 0.687 |
