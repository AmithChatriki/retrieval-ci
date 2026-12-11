<!-- retrieval-ci -->
## Retrieval CI: PASS

Base `4b9e751` (corpus v6) to head `bd88dc8` (corpus v7). 0 failure(s), 0 warning(s), 175 chunk rows after the update.

### Retrieval by segment

| Method | Segment | hit@5 base | hit@5 head | MRR base | MRR head |
|---|---|---|---|---|---|
| bm25 | identifier | 19 of 20 | 19 of 20 | 0.875 | 0.875 |
| bm25 | paraphrase | 6 of 19 | 6 of 19 | 0.168 | 0.168 |
| bm25 | context | 19 of 20 | 19 of 20 | 0.698 | 0.698 |
| dense | identifier | 19 of 20 | 19 of 20 | 0.787 | 0.787 |
| dense | paraphrase | 14 of 19 | 14 of 19 | 0.518 | 0.518 |
| dense | context | 18 of 20 | 18 of 20 | 0.712 | 0.712 |
