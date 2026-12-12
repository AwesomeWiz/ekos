# R3 · Adaptive retrieval benchmark

R3 evaluates the existing standalone planner through its public `Query`, `Strategy`, `Registry`, `Planner.run` and `Outcome` interfaces. It also measures the existing scoped vector path on a separate local corpus. The design follows Master §9 and AT04 on bounded routing and preserves TIDE’s registered query and complete-witness contract. [R2 architecture](adaptive-planner-architecture.md) · [R2 evaluation design](adaptive-planner-evaluation.md) · [Phase 2 master](../../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) · [TIDE specification](../../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx)

## Dataset and labeling

`aekos-adaptive-v1` has **114 cases across 24 families**, split into 38 development, 38 tuning and 38 held-out cases. The 90 ranked, availability and control cases come from 18 artifact families. Six additional families supply 24 exact or exact-abstention cases. Whole project/artifact families are assigned to a partition. Questions and case IDs are unique across splits. Templates and stress patterns recur across industries because their behavior is under test. There is no seed-driven question generation or held-out calibration in v1.

| Categories | Cases |
| --- | --- |
| Exact ownership, issue list, issue count, resolver | 5, 4, 4, 5 |
| Historical, lexical, semantic, multi-hop | 9, 6, 12, 4 |
| Multi-part, cross-document, visual, table, database | 12, 5, 6, 5, 4 |
| Unanswerable, ambiguous, authorization, conflict | 3, 3, 7, 4 |
| Missing capability or certification, provider failure, budget exhaustion | 9, 3, 4 |

Questions, exact expected rows, counts and witness aliases were authored for the fixtures without consulting planner output. The loader expands exact aliases into tenant, fact/version and source/version identities. It instantiates source snapshots independently of that projection. Rankings come from per-profile scripted responses. Ranked fixture labels include authored reference values and profile-derived status, route and evidence IDs. Their correctness is definitionally limited to the fixtures. Each case has an independently stated **set of admissible routes**, not a required first route, and expected status plus evidence criteria. An accepted terminal status can fail relevance or witness comparison. The golden comparator is regression-tested by changing a returned count and deleting a witness. These labels have no external reviewer or Alen validation. One pre-final run caught missing workflow mapping revisions in the authored membership inputs. The inputs were corrected across all splits while the original hand labels and planner stayed fixed. [Case catalog](../../benchmarks/adaptive/catalog_v1.py) · [Dataset assembly](../../benchmarks/adaptive/dataset.py)

## Experiments and reproducibility

Run from `tide-research` with Python 3.12. Levels A and B use the standard library plus the existing research packages. Level C requires the existing backend dependencies and a complete local BGE snapshot. Pass `--model-dir` to select an explicit snapshot. It also recognizes the workspace cache. Missing weights or dependencies produce an unavailable result.

```powershell
python -m benchmarks.adaptive --dataset aekos-adaptive-v1 --mode routing --partition all --output ../.pytest_cache/r3-routing
python -m benchmarks.adaptive --mode simulated --partition heldout --seed 20261211 --sensitivity --output ../.pytest_cache/r3-simulated
python -m benchmarks.adaptive --mode measured --partition heldout --seed 20261211 --output ../.pytest_cache/r3-measured
python -m pytest -q --strict-config --strict-markers benchmarks/adaptive/tests
```

Add repeated `--baseline` options to select controls. `--prices CPU WALL TOKENS INFERENCES`, `--max-steps`, `--max-evidence`, `--disable ROUTE`, `--utility-shift ROUTE=POINTS` and `--cost-error` configure replays. Use a separate output directory per configuration. The runner exports `manifest.json`, `summary.json`, `summary.md`, `cases.jsonl`, `failures.jsonl`, and, for fixture runs, `labels.jsonl`. Sensitivity cases are exported separately. The manifest includes the base Git SHA, hashes of the worktree implementation, dataset version, capability/cost configuration, allocations, seed and environment. These runs used base `3694bc1daeb96163f2ec2bf6111d4d9d11127bdb` with the uncommitted benchmark files.

- **Level A** replays all fixture partitions and checks admissibility, authorization, time, modality, exactness, reservation limits, termination and released evidence. It omits cost and timing outputs.
- **Level B** repeats the pairing on held-out cases with scripted evidence and synthetic consumed or reserved resources. It reserves 125% of nominal CPU and elapsed time, estimates the full amount of applicable target work, and charges modeled consumption for the actual targets requested. Token and inference slots use configured maxima. A virtual clock keeps routing comparisons deterministic. Host timings for execution of the fixture planner are reported separately from modeled retrieval costs.
- **Level C** measures the unmodified `SemanticSearchService` with its real BGE embedding and Chroma providers. The separate corpus has 17 synthetic documents and 12 hand-judged requests over three allowlisted resources. Tenant and resource predicates run inside the provider. Two foreign-tenant and one restricted-resource document act as canaries. The service/model/index are local and isolated. Setup, warm-up and query measurement have distinct boundaries. [Existing semantic search](../../../backend/services/semantic_search_service.py) · [Measured corpus and runner](../../benchmarks/adaptive/measured.py)

Fixed controls use one of vector, BM25 or GraphRAG, or both BM25 and vector in fixed order. Every control routes supported exact requests through the same fresh evaluator. The exact-first control uses BM25 for ranked identifier requests and vector for other ranked requests. Adaptive uses the R2 score, with variants for one permitted call and unconditional eligible calls. Unconditional adaptive retains the same scope and budgets. Fixed hybrids and other scripted modes use identical fixtures, resource caps and evidence scoring. The one-call control limits invocations intentionally. The future TIDE-enabled control is recorded as unavailable. The GraphRAG comparison in A/B is scripted. The frozen Phase 1 source at `8bf84f9` is the real future comparison. [Baseline implementation](../../benchmarks/adaptive/replay.py)

## Observations

Level A ran **912 case/control executions** with zero observed violations of eligibility, authorization, exactness contract, time, modality, reservations or bounded termination. Adaptive matched 114 terminal-status labels, preserved the rows or count and complete witnesses on all **21** expected exact successes, and got **33/33** abstentions and **4/4** conflict cases correct. Independent evidence scoring dropped the adaptive result to **111/114**. A vector decoy filled a named evidence slot on `watermark/producer`, `floor-safety/threshold` and `identity-broker/claim`. Each received a heuristically sufficient status despite zero relevant evidence. The 60 expected ranked successes yielded mean need coverage, fixture precision and fixture recall of **95%**. These are evidence-label outcomes.

| Held-out control | Correct / 38 | Calls | Simulated consumed CPU ms |
| --- | ---: | ---: | ---: |
| Fixed vector | 19 | 25 | 287 |
| Fixed BM25 | 21 | 25 | 168 |
| Fixed GraphRAG fixture | 27 | 25 | 474 |
| Fixed hybrid | 23 | 39 | 360 |
| Exact-first | 21 | 25 | 273 |
| Adaptive | 37 | 40 | 524 |
| Adaptive, one call | 31 | 32 | 422 |
| Adaptive, all eligible | 34 | 59 | 819 |

Adaptive used 676 simulated CPU ms of reservations, 524 simulated CPU ms of consumption, 750 modeled elapsed ms, 570 configured tokens and seven modeled inference calls. Host overhead for the fixture planner was roughly **0.22 ms P50** and **0.42 ms P95** elapsed. Process CPU on this host was quantized and is included in the raw records. Held-out ranked precision and recall were both 18/19 under the fixture rubric. Per-category results, all failure records and planned/called strategy IDs are in the exports.

Adaptive used **84 fewer simulated CPU ms** than fixed GraphRAG on 17 common correct answers, **12 fewer** than fixed hybrid on 14, and **27 more** than BM25 on 12. Each set is defined by paired correct answers for the two named methods. These conditional costs do not estimate performance across the whole workload. The full adaptive run spent more modeled CPU than any fixed control and covered more cases.

### Conditional retrieval on six held-out multi-part and cross-document cases

| Method | Correct | Acquired relevant need coverage | Released need coverage | Calls | Duplicate observed hits | Simulated CPU ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One adaptive call | 3 / 6 | 75% | 50% | 6 | 0 | 113 |
| Conditional adaptive | 6 / 6 | 100% | 100% | 9 | 0 | 149 |
| Fixed BM25/vector hybrid | 5 / 6 | 91.7% | 83.3% | 12 | 3 | 134 |
| All eligible adaptive calls | 6 / 6 | 100% | 100% | 19 | 14 | 304 |

Conditional retrieval corrected three abstentions at a modeled cost of 36 CPU ms relative to one call. The unconditional adaptive control spent a further 155 CPU ms with no added coverage on these six cases. Acquired coverage uses judged matching synthetic snippets inside the harness. Released coverage counts only evidence returned after checks.

### Ablations and sensitivity

- **Eligibility, time, modality and conflict.** Non-executing analyses on the 114 cases found 83 inadmissible top selections when checking only route availability and modeled cost/utility, six from dropping the temporal filter, 11 from dropping the modality filter and four conflict responses that would be treated as useful evidence if conflict were ignored. The exploratory choices were scored without calling those providers. Authorization checks stayed enabled.
- **Sufficiency.** An offline first-batch threshold of one-half admitted 18 held-out cases with four false accepts. Full declared need coverage admitted 15 with one false accept. A named slot can contain an irrelevant snippet at either threshold. The conflict/authorization guards remain outside the threshold decision.
- **Ranking and availability.** Zero cost weights resolved 38/38 at 616 modeled CPU ms. Higher CPU or elapsed weights changed 15 first routes each, matched 37/38 and spent 434 modeled CPU ms. Increased token weight changed two first routes and spent 503 modeled CPU ms. A 100-point vector utility bonus changed three routes and spent 539 modeled CPU ms. Removing vector changed 12 first routes and spent 458 modeled CPU ms with 37/38 correct because the fixtures have substitutes. At one and two planned steps the outcome fell to 31/38 and 35/38 respectively. These are sensitivity runs on frozen labels. They do not select new defaults.
- **Forecast errors.** Five independent perturbation seeds, 20261211–20261215, paired all 38 requests against nominal allocations. Uniform timing-estimate errors within ±20% changed zero to one first route per replay, kept 37/38 correct, and produced no modeled reservation overrun with the 25% headroom. At ±50%, 10–12 calls per seed exceeded their estimate and the executor rejected the result. Correct outcomes fell to 26–27 of 38, with mean 26.4 and a descriptive 95% t interval of 25.7–27.1 across seeds. That interval describes perturbation variation on this fixed fixture set.

### Measured vector pilot

On Windows 11, CPU-only, two Torch threads, local BGE snapshot `a5beb1e3e68b9ab74eb54cfd186867f64f240e1a`, Chroma 1.5.9, sentence-transformers 5.7.0 and Torch 2.14.0, one warm-up pass preceded three measured passes over 12 questions. **36 measured calls** had Recall@3 **1.00**, Precision@3 **0.333** and top-1 hit rate **1.00**, with zero observed forbidden documents and zero failed calls. Each question has one judged relevant document. Query process CPU was **406.3 ms P50 / 562.5 ms P95** and query wall latency was **200.8 ms P50 / 350.4 ms P95**. CPU sums thread work. The final setup run including model load, embeddings and index writes took **45.05 s wall / 16.42 s CPU**. These 12 repeated questions establish that the scoped vector lane can be run and audited locally. They provide no estimate of production answer quality. There was no model generation or token measurement. The remaining measured controls were unavailable.

## Hypotheses and integration gates

| Hypothesis | Evidence and remaining test |
| --- | --- |
| H1 lower cost at comparable quality | Some paired comparisons favor adaptive in simulation. BM25 wins on modeled CPU for its common correct answers and the broader adaptive run costs more. Test preregistered quality floors and pooled coverage using real providers, common source snapshots, comparable index/update costs and the same answer evaluation, including B1. Budget and provider quality differences are confounders. |
| H2 conditional retrieval adds support | Six authored compound cases show value when secondary evidence is complementary. All-eligible calls repeated observations without improving coverage. Real independent evidence judgments and more varied query families are needed. Correlated or irrelevant secondary retrieval can erase the advantage. |
| H3 eligibility-first enforces declared constraints | No observed release, routing or termination violations in 912 fixture executions, with explicit negative controls and complete exact fixture witnesses. Guard response remains conditional on trusted metadata. Real signed coverage, policy revocation, dispatch races and Alen’s independent AT01 oracle remain necessary. |
| H4 usefulness with cost error | The tested moderate perturbation was stable under padded allocations. Larger underestimates caused safe rejection and lower coverage. This is sensitive to headroom and modeled per-call costs. Validate calibrated predictions, variance and drift from observed providers before applying the result in production. |

The runner is ready for vetted local provider experiments. Broader comparison requires Arnold’s certified views and temporal/structured retrieval, Alen’s independent judgments and multimedia/provenance adapters, Antony’s scope policy and final dispatch seal, and Abhishikth’s matched GraphRAG and ranking/evidence evaluation design. Keep measured retrieval distinct from answer production and model judging. Use independent families or real corpus slices, comparable scopes and deadlines, and paired uncertainty across held-out corpus blocks. Full M1 and AT01 remain open, along with M2 and formal M3 approval.

Verification executed 19 benchmark tests, 52 existing planner tests, 111 passing TIDE tests with four adapter/oracle skips, and 166 passing isolated backend tests with the existing Starlette/httpx deprecation warning. From the repository root, the regression commands were:

```powershell
python -m pytest -q -rs --strict-config --strict-markers tide-research/benchmarks/adaptive/tests -o cache_dir=.pytest_cache/r3-benchmark-tests
python -m pytest -q -rs --strict-config --strict-markers tide-research/planner-tests tide-research/tests -o cache_dir=.pytest_cache/r3-regression
python -m pytest -q backend/tests -o cache_dir=.pytest_cache/r3-backend --basetemp <unique-test-root>
git diff --exit-code 8bf84f9 -- backend frontend docker
```

The backend used a disposable SQLite `POSTGRES_URL`, a test-only `JWT_SECRET` and a unique pytest base directory, as documented for M1.5. Git tree comparisons against `8bf84f9` for backend, frontend and Docker and against the checkout for the exact evaluator and planner passed. [Isolated backend procedure and skips](../m1-5-at01-readiness.md)
