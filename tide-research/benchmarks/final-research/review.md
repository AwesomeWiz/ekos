# Independent replay and final gates

## Local reproduction

Use a clean isolated LF worktree at `b588b68b3618c3c247ad9506e3a5b631cc409411` with this uncommitted package copied under tide-research/benchmarks/final-research. The baseline alone does not contain FR1. Do not use the productization worktree or the application databases for experiments. The verification stage checks the original tracked tree and expects the package to be untracked. Hashes in [manifest](manifest.sha256) cover the included files except the manifest itself. They detect drift without authenticating an author.

Use Python 3.12.14, [measured packages](results/environment.json), installed backend dependencies, and the document_extraction package, tests/document_corpus.py, diagram_qualification_corpus and dependencies corresponding to Arnold's geometry revision `4a45e1624f8b9f467373298aa8a5179b4220b4b2` in a separate read-only directory. Check local dependency provenance before reuse. The productization benchmark has no automated dependency installation. BGE requires the previously cached local snapshot shown in [embedding.json](results/embedding.json). Qwen requires a local Ollama instance on loopback port 11434 with the [recorded model digest](results/ollama.json). Confirm CPU headroom and idle unrelated workloads. Do not use remote services. Place the external JSON outside the worktree as described in [references](references.md).

From the research worktree root in a fresh PowerShell process with dependencies on the Python path, assign local paths to the three variables below. The launcher is for public synthetic research only. It selects an in-memory application test database. No real connector, authorization or account configuration is needed.

```powershell
$fr = "tide-research\benchmarks\final-research"
& "$fr\replay.ps1" -Python $Python -Extractor $Extractor -Tatqa $Tatqa -Run replay01
```

Every run needs a new directory. The commands were executed as individual stages here. The bundled PowerShell wrapper was parser-checked. It has not been independently replayed end to end. If the 100k memory gate blocks, report missing scales rather than editing thresholds. Tests expecting the original full scale inventory should then fail. The optional -ApprovedPublicReceipts parameter expects the separately reviewed public-only summary files github.json, click.json and apache.json, spaces.json and documents.json. Leave unset when unavailable. Never pass credentials, tenant exports or a private data folder. Cards are review prompts only.

On the measurement machine the existing runtime was the parent checkout's .runtime Python 3.12, with .venv site-packages and .pytest_cache/t2/vendor plus .pytest_cache/t2/upstream and its tests. No private local directories are part of the package. In tide-research, use the same import path as replay.ps1. With FR_RUN unset, verify.py reads existing results and does not rerun inference. To regenerate analysis only, copy the raw JSON into a new FR_RUN directory excluding stats.json, figures.json and extra-figures.json. Run analysis.py and export.py there. The measurement stages refuse to overwrite existing JSON outputs.

```powershell
$env:PYTHONPATH = "$PWD\benchmarks\final-research;$PWD\tests;$PWD;$PWD\..\backend;$Extractor;$Extractor\tests;$env:PYTHONPATH"
& $Python benchmarks/final-research/verify.py
& $Python -m pytest -q -p no:cacheprovider benchmarks/final-research/test_fr.py
$env:TIDE_AT01_STRICT = "1"
$env:TIDE_AT01_STORE = "at01_store_adapter:real_store"
$env:TIDE_AT01_POLICY = "at01_policy_adapter:acquire"
$env:TIDE_AT01_ORACLE = "$PWD\..\tide-oracle\oracle_main.py"
& $Python -m pytest --import-mode=importlib -q -p no:cacheprovider tests/test_at01_integration.py integration-tests/test_task2.py integration-tests/test_task3.py integration-tests/test_knowledge_v3.py
```

For the fresh targeted run, tests/test_at01_integration.py exercised the five strict lanes. The application and research suites used separate processes. A first application probe omitted the autouse development fixture, so SQLite seeding failed before measurement. The final probe imports the same isolated runtime fixture as the backend suite. The initial graph test had a workflow-only catalog missing the two pull request nodes expected by the local graph adapter. The probe now includes both controlled records before testing invalidation. Neither failure was counted as a completed benchmark observation.

The independent Oracle reads an array of 94 neutral JSON inputs on stdin using Python -I. It returns a map by checkpoint ID. Compare the entire result, context and witness projections. Do not regenerate fixtures or derive labels from the candidate system. Separate tests/at01_harness.py packets from app data.

## Scoring and artifacts

- [Schema](row.schema.json) covers comparison, robust, wording, temporal, generation, schema-arm, dense-arm and full-arm rows. A timing repetition is not a new question. Status, reference, citations and failures are distinct. A false abstention excludes invalid API returns. The text rubric uses literal substring checks, including for numbers. Ambiguous phrasing or extra unsupported detail requires human review. Expected status mismatch can fail even with no cited release. Top-k outputs are analytical only.
- Common rows use trace bindings where provided. The V3 route is an intent proxy. For temporal rows, corpus counts base images, events are separate, and authority includes policy epoch. The answer object contains witnesses. Legacy adjuncts (V2, R5, serving, scale, recovery, workflows, application, placement and documents) retain their native formats. Empty list fields outside applicable tasks do not indicate measurement. Timing is in milliseconds unless units are in a field name. Clock resolution can zero short CPU samples. No claims about GPU energy or host peak resident memory.
- [Model controls](generation.py) include input packing and loopback time. Rankings for BGE are replayed from the same measured acquisition. A constrained output can still be wrong. Invalid model claims were never passed through an application release. No full model reasoning traces are retained. Initial unconstrained, schema-constrained, complete scope and dense runs each have one response per question. The latter three followed observation of malformed citations. There was no prompt optimization on hidden labels. V3 label scoring followed predictions. Generated perturbations are self-authored. Three-letter abbreviations were labeled for withholding and four-character prefixes for resolution.
- [Tables](results/tables.csv) use figure IDs mapping to results/*.svg. analysis.py reads comparison, temporal, robust, events, calibration, scale*, v2, generation arms, external, application, pairs, denial, evidence and simulation. export.py adds ownership, serving and document summaries. Bootstrap intervals are descriptive means over whole equal-sized scenes. P99 is descriptive over timing observations only. No null-hypothesis test or external generalization. Marginal medians and constructed cost projections are not empirical throughput. Tracing and background load can change absolute costs.
- ABL-BASE uses P1. ABL-INDEX contrasts scan, rebuild and reuse. ABL-MAINT toggles full refresh. ABL-ADAPT compares fixed/selective/heuristic/fitted policy. ABL-PROG uses B6. ABL-CONT removes prior text. Literal vs normalized also changes synonym handling. The supplementary wording_ablation.py isolates component correction by replacing only the wording component function with identity inside the offline test process. ABL-NUM and ABL-MODAL lack an equivalent rival numerical operator. ABL-SCHED uses simulation only. No security bypass is an ablation.

## Independent review procedure

Alen should act as evaluator with a separate author and blinded implementer. Preserve first failures, record checkout hashes, software and license versions, model and runtime identity, exact budgets, temperature, queue, cache and probe order. Freeze and separately sign inputs and gold before exposing inputs. Keep source family, entity and time partitions disjoint across tuning and evaluation. Balance factual, ambiguity, conflicting evidence, missing coverage, denied alternatives, timestamps, corrections, multi-attribute, negative and numerical examples. Record full witness alternatives, expected status, units, accepted paraphrases, contributor closure, required citations and valid/observed boundary instants. Independently adjudicate partial truth, hallucinated additions and citations at assertion level.

For synthetic eligible-only QA, blind.py accepts a JSON array of scenes. Each has scope equal to synthetic-eligible-only, id, records (V3 schema with unique id, kind, title, text and native attributes) and cases (unique id, question, optional previous). Do not include concealed records, expected answers or live data. The harness has no authority to construct an enterprise view. It runs B1, B6, P1 and no-history without label access. The evaluator owns a separate map from case IDs to status, values and sources. Retain ungraded predictions and hash them before opening labels.

```text
python benchmarks/final-research/blind.py predict inputs.json predictions.json
python benchmarks/final-research/blind.py grade predictions.json scored.json --labels sealed-gold.json
```

The independent team should separately arrange a fair full GraphRAG and learned Adaptive-RAG trial, engine-matched generation and typed tool baselines, graded explanations, alternate seeds, real ingestion, AC-1 through AC-11 and workload stress. Failure criteria include any denied release, missing witness, fabricated citation or unreported resource censoring.

## Remaining team gates

**Arnold** should supply immutable provider receipts, scope-qualified coverage including negative cases, authorized temporal revisions, extraction dependencies and reproducible geometry evidence. Confirm wildcard closure and source-specific epochs before evaluating multi-source completeness.

**Antony** should supply certified live snapshots, transitive contributor and document ACLs, recipient-bound composite C-17 release, concurrent withdrawal and dispatch tests, and admitted worker endpoints. Explicitly test denied influence through timing, counts, history and graph paths in the combined service.

**Alen** should independently author or adjudicate blind tests, verify the Oracle, review production A1 and confirm RTX 4050 eligibility. Slack still requires an approved workspace and channel handover.

**Abhishikth** should pin approved teammate commits, calibrate on development-only workloads, run deployment-level benchmarks and publish both failed and successful trials after approval.

For the CPU, RTX 4050 and M2 comparison, require owner approval, private CA, hostname-verified HTTPS, authenticated client credentials, model/runtime/hardware/quantization pins and synthetic-data admission. No Tailscale HTTP fallback. Check fresh health, capability, memory and cancellation receipts. Use an identical 120-job seeded arrival trace per policy, 150 ms spacing and 2 s deadline matching task3/workers.py. Split cold and resident runs. Rotate CPU-only, static, round-robin, capability, load and cost choices in at least three blocks. Verify answer equivalence, model identity, expiry, nonce and recipient on return. Capture failed and cancelled jobs as well as successes, queue, transfer, model loading, generation, host memory, utilization, deadline hits and recovery after denial and disconnection. Abort on stale authority. Use synthetic text first and authorized synthetic images only after separate vision approval. The current simulation has two fictional workers. Neither it nor a single Qwen call qualifies distributed inference or sharding.
