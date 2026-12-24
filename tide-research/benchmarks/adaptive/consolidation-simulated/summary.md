# Simulated benchmark

Dataset aekos-adaptive-v1, partition heldout.

| Baseline | Correct / cases | Calls | Simulated consumed CPU ms |
| --- | ---: | ---: | ---: |
| fixed-vector | 19 / 38 | 25 | 287 |
| fixed-bm25 | 21 / 38 | 25 | 168 |
| fixed-graphrag | 27 / 38 | 25 | 474 |
| fixed-hybrid | 23 / 38 | 39 | 360 |
| exact-first | 21 / 38 | 25 | 273 |
| adaptive | 37 / 38 | 40 | 524 |
| adaptive-no-fallback | 31 / 38 | 32 | 422 |
| adaptive-collect-all | 34 / 38 | 59 | 819 |

See cases.jsonl and failures.jsonl for 304 records and 91 flagged outcomes.
