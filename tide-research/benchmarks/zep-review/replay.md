# Component replay · Windows

Use an isolated copy of AEKOS e11c2dc7d1f09d222a80a94b78f0b65aa1b89e7b with the new zep-review folder alongside final-research. Review the code first. Use CPython 3.12.14 and [the existing environment](../final-research/results/environment.json). Set ZEP_CACHE to a dedicated absolute cache directory outside Git. All scripts write exclusive new output files in the working directory. Run from an empty scratch folder. Never point the experiments at a live database.

- Clone [Graphiti](https://github.com/getzep/graphiti/tree/946db6bd543ae45aa657bf855afd8d8a64ef1e16) tag v1.0.1 into ZEP_CACHE/graphiti. Verify git rev-parse HEAD equals 946db6bd543ae45aa657bf855afd8d8a64ef1e16. Use the source directly on PYTHONPATH. The compatible client used here was openai 1.109.1. The initial 3.76.1 no-dependencies import lacked httpx2 and was excluded from the active path by giving 1.109.1 precedence. Other packages included neo4j 6.3.1, pydantic 2.13.5, httpx 0.28.1, posthog 8.20.1, certifi 2026.11.20, JPype1 1.8.1, jiter 0.21.0, distro 1.9.0 and sniffio 1.3.1. No external model credential is needed.
- Local input [cleaned oracle JSON](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_oracle.json) belongs at ZEP_CACHE/lme.json. SHA-256 821a2034d219ab45846873dd14c14f12cfe7776e73527a483f9dac095d38620c. Original paper PDF SHA-256 d26f7eb599540e8b14d75e7efda58a07661abbb1b864e58323b5768475a15d42. Source texts and raw benchmark remain outside the report directory.
- temporal.py uses the existing Neo4j Desktop 2026.11.0 library cache and Zulu 25 JRE on this host. Use licensed local resources. A temporary database is created through DatabaseManagementServiceBuilder, no Bolt connection or application credentials. A 64 MiB page cache and 768 MiB maximum Java heap were configured. The JVM emitted an Unsafe deprecation warning. The first attempt stopped at the invalidation probe because the fixture omitted created_at. The completed run specifies observation order on both edges and reruns the comparisons. Absolute expiry clocks come from Graphiti’s actual runtime. Only expiry presence is scored.
- extraction.py requires loopback Ollama 0.40.25 with the [FR1 digest](../final-research/results/ollama.json). No remote fallback. A nonsecret local client placeholder satisfies SDK configuration. Only extraction methods use the partial clients bundle. No Graphiti driver, ranking or full ingestion service is constructed. Check model availability and terminate on a digest mismatch. Record any output variation.
- lme.py uses the locally cached [BGE snapshot](../final-research/results/embedding.json) and two CPU threads. Full-context model downloads are unnecessary.

From the repository root, with the isolated interpreter and dependencies selected, set the cache and scratch paths first. The example uses the original local cache layout. Omit the client and vendor path entries when all pinned dependencies are in the interpreter environment.

```powershell
$repo = (Get-Location).Path
$bench = "$repo\tide-research\benchmarks\zep-review"
$cache = $env:ZEP_CACHE
$env:PYTHONPATH = "$cache\graphiti;$cache\client;$cache\vendor;$repo\tide-research;$repo\tide-research\tests;$repo\backend;$env:PYTHONPATH"
$env:HF_HUB_OFFLINE = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:POSTHOG_DISABLED = "true"
$env:GRAPHITI_TELEMETRY_ENABLED = "false"
Set-Location $scratch
python "$bench\temporal.py"
python "$bench\extraction.py"
python "$bench\lme.py"
```

For measurement review without any model or database run, execute `python -B verify.py` from the supplied zep-review directory. It validates the recorded counts and historical files against the published revision. Runtime variation is expected. Local latency values are descriptive only.
