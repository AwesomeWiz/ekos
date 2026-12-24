# V3 progress, 24 December 2026

WP0 verified cba5c77d64f338ef272a6f15b5e5566ca494149b on feature/abhishikth-phase2-intelligence-consolidation. Fetched origin. All relevant refs match phase2-intelligence-consolidation.md. Local ignored .pytest_cache/v3-pre.zip contains 55 relative files, SHA256 4433619d35de7fe5b0d1bc2b23b408ae5ecf1faf71024f804334d808557604d4. CRC and bytes checked. Recover by extracting to scratch and comparing before copying individual files. Excludes unrelated audit and two handovers. Prior v1 supplies fixture bindings and v2 runs automatic matching with repeated families. Retain both as historical controls.

WP1 design recorded. WP2–WP8 implemented under intelligence and integration-tests. WP9 implemented as an opt-in application port. WP10 isolated synthetic inference and WP11 comparative run completed. Exact 28-file delta verified against the implementation report and checkpoint. 50 of 55 checkpoint files remain byte-identical. The other five changes are listed in the report. Three unrelated pre-existing documents remain outside the delta. Both corpus manifests verified. No modified paths in the independent Oracle, AT01 fixture tree, TIDE executor, C-09 guards or historical tracked results. Index empty and git diff --check clean.

## Commands and failures

Run from repository root in PowerShell. Use fresh temporary paths for reruns. The following shorthand uses the same interpreter and paths as the run.

```powershell
$py=(Resolve-Path '.runtime/python/cpython-3.12.14-windows-x86_64-none/python.exe').Path
$env:PYTHONPATH="$pwd/.venv/Lib/site-packages;$pwd/tide-research"
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:POSTGRES_URL='sqlite:///:memory:'
Set-Location backend
& $py -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp=../.pytest_cache/v3-back tests/test_knowledge_chat.py
& $py -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp=../.pytest_cache/v3-back-full
Set-Location ../frontend
npm.cmd test -- --maxWorkers=1
npm.cmd run build
Set-Location ../tide-research
& $py -m pytest -q --tb=short -p no:cacheprovider integration-tests/test_knowledge_v3.py
& $py -m benchmarks.conversation.evaluate_v3 "$HOME/.cache/huggingface/hub/models--BAAI--bge-base-en-v1.5/snapshots/a5beb1e3e68b9ab74eb54cfd186867f64f240e1a" benchmarks/conversation/results/v3-comparative.json
& $py -m benchmarks.conversation.audit_v3
$env:PYTHONPATH="D:/PROJECTS/EKOS/.venv/Lib/site-packages"
& $py verify_team.py --all
```

freeze_v3 was run once before implementation. Never regenerate the frozen inputs. Results use exclusive creation. For reproduction use a scratch output path and compare against frozen results. The replay audit reads the original paired JSON.

R4 used the same interpreter from tide-research with the research path available. Command was python -m benchmarks.conversation.model_v2 --port 11441 --isolated-no-cloud --runtime 0.40.25 --digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7 --output benchmarks/conversation/results/v3-local-qualified.json. Only invoke against a disposable loopback Ollama with cloud disabled, installed model directory, no pruning, CPU profile and verified readiness. Earlier attempts on 11439 had readiness and discovery failures. The final diagnostic showed the Vulkan watchdog timeout and CPU fallback. Both disposable listeners are closed.

- Focused research initially 5 passed and 1 failed. The zero-based excerpt marker was rejected by verification. Fixed to one-based, 6 passed, then 10 passed including four draft mutations.
- Backend isolated test initially failed with a missing sources key because the unchanged development knowledge guard returned 503 outside demo mode. Corrected the test admission and asserted production 503. No changes to the guard. Complete run 229 passed and 5 skipped in 283.31 s. Skips were three isolated model or combined model/store tests and two disposable Neo4j tests. One FastAPI TestClient dependency warning.
- Initial parallel frontend run 57 passed, 3 failed and 2 skipped. The captured tail showed an unsupported DOM matcher also rejected by tsc. Two other failure details were not retained. Eight concurrent workers spent about 13 s each starting, so the final run used one worker. After the matcher correction 60 passed, 2 skipped in 69.03 s. Production TypeScript and Vite build passed. No claim that resource contention alone explains earlier failures.
- Comparative run 2,250 rows including 150 paired cases. R2 replay matched B5 outputs on 150/150. See v3-research-evaluation.md for denominators and limitations. Focused checks overlap full regressions.

WP12 completed with exit code 0. Research passed 837 with 7 skips in 398.97 s, including 470 strict fresh AT01 comparisons from 94 checkpoints across five configured lanes. Four live disposable Neo4j tests and three opt-in model tests were skipped. The separate independent Oracle suite passed 3,241 in 133.78 s. The two frontend skips are live backend opt-ins. No guarded acceptance is inferred. Local logs are .pytest_cache/v3-back.log, v3-vitest.log and v3-research.log. No commit, push, merge or guide edits.

Next executable step after review is to preserve the current delta, run audit_v3.audit() in memory against the saved results, and obtain independently labeled challenge families using v3-integration-handover.md. Continue with equal-budget scoped fetch and separate acquisition timing. Keep the provider disconnected pending cross-team approval. Do not regenerate existing fixtures.
