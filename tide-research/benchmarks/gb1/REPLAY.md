# GB-1 replay and custody

Use isolated, clean LF worktrees at these exact revisions. Do not install into a running application's environment.

|Input|Revision|
|---|---|
|AEKOS final-integration|d48e4a3028c49d52b6aedef42f987120929e05a9|
|research-benchmarking with GB-1 added locally|a2535e4e18c0c251f2651a62499ced581d8dfd81|
|[Graphiti source, Apache-2.0](https://github.com/getzep/graphiti/tree/946db6bd543ae45aa657bf855afd8d8a64ef1e16)|v1.0.1 · 946db6bd543ae45aa657bf855afd8d8a64ef1e16|

## Recorded runtime

Windows 11 build 26300, CPython 3.12.14, SQLite 3.53.1. Neo4j Desktop cached Enterprise libraries 2026.11.0 with DatabaseManagementServiceBuilder, Zulu 25.0.5.1, JPype1 1.8.1. One new temporary home per trial, 1 GiB maximum JVM heap and 96 MiB page cache. Embedded transactions for structured and metadata runs. The official Python driver connected to an ephemeral authenticated 127.0.0.1 Bolt listener using a fresh random password. The operational Neo4j server is never a target.

The existing [Zep environment](../zep-review/replay.md) was reused. Source import takes priority over installed packages. Active versions included neo4j 6.3.1, openai 1.109.1 (local protocol client), pydantic 2.13.5, httpx 0.28.1, posthog 8.20.1, tenacity 9.1.4, torch 2.14.0, sentence-transformers 5.7.0, transformers 5.17.0, numpy 2.5.3 and scipy 1.18.1. These are measured package versions, not a complete wheel lock. No model weights or external corpora are included.

Only the optional official run uses Ollama 0.40.25 on 127.0.0.1:11434, qwen3:1.7b digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7 and local BAAI/bge-base-en-v1.5 snapshot a5beb1e3e68b9ab74eb54cfd186867f64f240e1a, 768 normalized dimensions, CPU, two Torch threads. Model digest checked, remote prompts disabled, telemetry disabled, HTTP client ignores proxy environment and redirects are not required. Use only offline snapshot files. No API keys required. Official model outputs, timestamps, UUIDs, timeouts and costs can vary.

## Commands

In a fresh PowerShell process under the research root with the existing local caches and sibling final-integration checkout, run

~~~powershell
Set-Location tide-research/benchmarks/gb1
python -B verify.py
python -B ../zep-review/verify.py
.\replay.ps1 -Destination (Join-Path $env:TEMP 'gb1-fresh')
~~~

For the synthetic model run use another empty destination and add -WithLocalModel. This explicitly calls the local model. The script requires a new directory. Do not point it at GB-1. Run under the account owning the Neo4j cache with access to a disposable local scratch directory. The script assumes the existing .runtime, .venv and .pytest_cache/zep-audit layout from the original study. Set paths per the source if reproducing on another machine. No online dependency resolution or automatic resource provisioning. Use only licensed local libraries.

For a single isolated sample after environment setup, run the corresponding command from a new results directory with $gb pointing to this source folder and $py to the selected interpreter.

~~~powershell
& $py "$gb/structured.py" graph 1000 run-graph-1000.json
& $py "$gb/structured.py" tide 1000 run-tide-1000.json
& $py "$gb/structured.py" stats 1000 run-stats-1000.json
& $py "$gb/metadata.py" graph 32
& $py "$gb/metadata.py" v3 32
~~~

The full replay writes the primary run and two additional 1K and one additional 10K and 100K trials. Each fresh process starts a new database. The script serializes jobs for future replay. During exploration the first structured sweep overlapped some local model and metadata work. Later sweeps used separate processes with a different order. Machine load, JVM optimization and OS cache were uncontrolled. Do not compute superiority, confidence intervals over repeated requests or causal speedups from this sample. The individual programs were executed. The convenience wrapper was syntax checked.

## Genuine evidence boundary

[exchange.py](exchange.py) supplies a label-free feed contract for batches and queries plus a metadata adapter. Its round-trip test enforces equality to the controlled generators and rejects mutation, external payloads and attached gold. Both engines consume the same Version and Request objects. The narrow January UTC date representation, registry resource convention and metadata namespace belong only to this generator. Never truncate, rename, concatenate or hash production IDs into that convention to force compatibility.

Before genuine replay require an approved export, lossless native IDs and revisions, frozen time resolution and authority lineage, complete source inventory, projection checks, full contributor permissions and final composite claim. An approved adapter must preserve missingness, denials, event sequence and original resource provenance through both renderers. Replace the synthetic issuer only after joint review. Keep the raw corpus, identities and release log outside Git. Neither the adapter nor local evidence confers access.

## Independent adjudication

The [existing G1 handover](../final-research/gap/review.md) remains authoritative for the 96-case exercise. GB-1's generated labels and all prior pilots are development data. The separate twelve-service temporal proposal in [Zep protocol](../zep-review/protocol.md) also remains prospective.

1. Alen and a second reviewer author twelve new scenes of eight cases using the unchanged [input](../final-research/gap/input.schema.json) and [gold](../final-research/gap/gold.schema.json) schemas. Include the mandated ambiguity, conflicts, missing targets and prior-turn cases. Keep answers, rationales and excluded witnesses in a separate evaluator environment.
2. Freeze code, input, models, budgets, scoring and configurations before execution. Check the 126-file G1 manifest on the original LF baseline. Sign the hashes independently. The implementation team receives no gold. Preserve the six rankers, six candidate limits, three byte budgets and three readers.
3. In the prediction environment follow review.md, run matched.py with the input only, validate the [prediction format](../final-research/gap/result.schema.json) and seal blind.json. In the evaluator environment independently verify all seals, then run judge.py with predictions and gold, validating the [score format](../final-research/gap/scores.schema.json).
4. Publish denominators, paired scene effects, leave-one-scene-out sensitivity, failures, exclusions and disagreements. No hidden labels were used in GB-1. No GB-1 arm is silently added to the frozen 324 G1 configurations. For a future Graphiti extension, seal separate predictions and preregister an operation eligibility map and equivalent output translator before seeing any independent labels.
