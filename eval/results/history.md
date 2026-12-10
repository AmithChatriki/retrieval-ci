# Results history

One row per change to the checks, gates or labels, measured on the full matrix: 25 updates, each run cleanly and under 5 faults. Catch rates are held-out, caught of applicable. The current full report is in [latest.md](latest.md).

| # | Date | Commit | Change | no_retire | orphan_on_delete | mixed_embed | no_current_filter | table_split | Clean runs failed / warned (held-out) | Kept |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-10 | `7bdad55` | Baseline: invariants, stale results and a flip gate of 2 per segment | 8 of 8 | 3 of 3 | 9 of 9 | 8 of 8 | 1 of 4 | 0 / 2 | Yes, as the baseline. `table_split` failed its gate: 1 of 9 caught across both splits. |
| 2 | 2026-12-10 | `f9790c6` plus this change | Added the chunker drift check; a faulty run counts as applicable when it changes how the code chunks the base corpus | 8 of 8 | 3 of 3 | 9 of 9 | 8 of 8 | 10 of 10 | 0 / 2 | Yes. Every held-out gate passes; clean-run warnings unchanged. |
