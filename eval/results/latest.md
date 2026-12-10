# Evaluation results

Run 2026-12-10 on commit `7bdad55`, corpus tags v1 to v6, model `sentence-transformers/all-MiniLM-L6-v2@1110a243fdf4` (fault model `sentence-transformers/paraphrase-MiniLM-L6-v2@c9a2bfebc254`).

## Catch rate by fault

| Fault | Dev: caught of applicable | Held-out: caught of applicable | Held-out: attributed | Missed (held-out) |
|---|---|---|---|---|
| `no_retire` | 11 of 11 | 8 of 8 | 8 of 8 | none |
| `orphan_on_delete` | 2 of 2 | 3 of 3 | 3 of 3 | none |
| `mixed_embed` | 13 of 13 | 9 of 9 | 9 of 9 | none |
| `no_current_filter` | 11 of 11 | 8 of 8 | 8 of 8 | none |
| `table_split` | 0 of 5 | 1 of 4 | 1 of 1 | v5-v6, s16, s17 |

## False alarms on clean runs

| Split | Clean runs | Failed | Warned |
|---|---|---|---|
| dev | 48 | 0: none | 4: v1-v2/correct, v1-v2/no_retire, v1-v2/orphan_on_delete, v1-v2/no_current_filter |
| held-out | 28 | 0: none | 2: v5-v6/correct, v5-v6/orphan_on_delete |

## Query latency

| Step | p50 | p95 |
|---|---|---|
| bm25 | 0.12 ms | 0.17 ms |
| dense | 0.09 ms | 0.11 ms |
| embed_query | 5.60 ms | 6.28 ms |

## Gates (held-out)

| Gate | Result |
|---|---|
| catch no_retire | pass |
| catch orphan_on_delete | pass |
| catch mixed_embed | pass |
| catch no_current_filter | pass |
| catch table_split | FAIL |
| attribution | pass |
| false alarms, fail | pass |
| false alarms, warn | pass |
| determinism | pass |

Model spend per run: $0. Harness wall time: 10 s.
