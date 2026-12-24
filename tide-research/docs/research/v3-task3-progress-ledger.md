# Task 3 engineering ledger

Verified consolidation cba5c77d64f338ef272a6f15b5e5566ca494149b, empty staging area, two worktrees. Fetched origin without merging. Task 2 archive matched 20105dead1ee3ecf799441e8c1dfcde6d5c37bf40ecb0d21b0f46ab4e7d98e77 and 78 entries. Its 7 edits and 27 additions match the previous report. Verified 30 manifest entries. New .pytest_cache/task3-pre.zip contains 105 byte-checked UTF-8 files, SHA256 fcc44b248aea0fe87813ccfe88e7c356599a29d62d4aed287e070b25b6ac6be9. Recover by extracting to scratch alongside HEAD. Excludes both unrelated docs under docs/ and the December 20 architecture audit.

Repeated benchmarks.task2.transfer.run against pinned geometry before changes and asserted exact equality with the original JSON. Four missing locator pages, ten uncertain, zero edges. No authority or transport changes.

## Execution and reproduction

From D:\PROJECTS\EKOS on Windows, CPython 3.12.14, pytest 9.1.1, Node 24.22.1, npm 11.19.1, Vitest 5.0.1 and Vite 7.3.6. Use a scratch copy with all local source files. Preserve frozen inputs. Task 3 programs use exclusive creation. Keep prior output JSON outside the replay output directory. See the Task 2 ledger for exact pinned extraction dependencies and export via benchmarks/task2/prepare.py. This run reused those exports. No downloads of model weights.

```powershell
git fetch origin --no-tags
git worktree list
git status --porcelain -uall
git diff --check
$py=(Resolve-Path '.runtime/python/cpython-3.12.14-windows-x86_64-none/python.exe').Path
$base="$pwd/.venv/Lib/site-packages"
$deps="$base;$pwd/.pytest_cache/t2/vendor;$pwd/.pytest_cache/t2/upstream;$pwd/.pytest_cache/t2/upstream/tests"
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH="$deps;$pwd/tide-research"
& $py -m pytest -q -rs --tb=short -p no:cacheprovider .pytest_cache/t2/upstream/tests
$env:PYTHONPATH=$base
Push-Location .pytest_cache/t2/temporal/tide-research
& $py -m pytest -q -p no:cacheprovider --tb=short tests/test_coverage_registry.py
Pop-Location
$env:PYTHONPATH="$deps;$pwd/tide-research;$pwd/tide-research/tests"
$bge="$HOME/.cache/huggingface/hub/models--BAAI--bge-base-en-v1.5/snapshots/a5beb1e3e68b9ab74eb54cfd186867f64f240e1a"
Push-Location tide-research
& $py -m pytest -q --tb=short -p no:cacheprovider --import-mode=importlib integration-tests/test_task3.py tests/test_team_integrity.py
& $py -m benchmarks.conversation.evaluate_v2 --output ../.pytest_cache/t3/v2.json
& $py -m benchmarks.conversation.evaluate_v3 $bge ../.pytest_cache/t3/v3.json
& $py -m benchmarks.task3.scale
& $py -m benchmarks.task3.recovery
& $py -m benchmarks.task3.geometry
& $py -m benchmarks.task3.candidates
& $py -m benchmarks.task3.workers
& $py -m benchmarks.task3.compare ../.pytest_cache/t3/v3.json
& $py -m benchmarks.task3.replay
$env:PYTHONPATH=$deps
& $py verify_team.py --all
Pop-Location
$env:PYTHONPATH="$base;$pwd/tide-research;$pwd/.pytest_cache/t2/vendor;$pwd/.pytest_cache/t2/upstream;$pwd/.pytest_cache/t2/upstream/tests"
$env:POSTGRES_URL='sqlite:///:memory:'
Push-Location backend
& $py -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp=../.pytest_cache/t3/verified-backend
Pop-Location
Push-Location frontend
npm.cmd test -- --maxWorkers=1
npm.cmd run build
Pop-Location
$env:PYTHONPATH="$base;$pwd/tide-research"
& $py -m pip install --disable-pip-version-check --only-binary=:all: --retries 1 --target .pytest_cache/t3/ui playwright
$env:PYTHONPATH+=";$pwd/.pytest_cache/t3/ui"
& $py -m benchmarks.conversation.browser_smoke --workflows --output tide-research/benchmarks/task3/lifecycle.json --executable 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

Use a new empty t3 directory for each replay. Pytest owns its basetemp. Use the existing backend and frontend development dependencies. Playwright resolved to 1.66.1 with greenlet 3.5.6. Browser fixture is single process per run. browser.json predates the timing middleware and registry correction. lifecycle.json is the final run. No live source or service configuration is required.

For the synthetic model check only, in a disposable PowerShell session with the base and research paths above and port 11441 free, use the following. Keep the original Ollama instance separate.

```powershell
$env:OLLAMA_HOST='127.0.0.1:11441'
$env:OLLAMA_NO_CLOUD='1'
$env:OLLAMA_NOPRUNE='1'
$env:OLLAMA_VULKAN='false'
$env:HIP_VISIBLE_DEVICES='-1'
$env:CUDA_VISIBLE_DEVICES='-1'
$env:OLLAMA_CONTEXT_LENGTH='2048'
$env:OLLAMA_NUM_PARALLEL='1'
$env:OLLAMA_MAX_LOADED_MODELS='1'
if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains 11441) {throw 'occupied'}
$proc=Start-Process ollama -ArgumentList serve -WindowStyle Hidden -PassThru -RedirectStandardOutput .pytest_cache/t3/oll.out -RedirectStandardError .pytest_cache/t3/oll.err
try {
  Start-Sleep 4
  if ($proc.HasExited) {throw 'serve failed'}
  (Invoke-RestMethod http://127.0.0.1:11441/api/tags).models | Select-Object name,digest
  & $py -m benchmarks.task3.workers --loopback
} finally {
  if (!$proc.HasExited) {Stop-Process -Id $proc.Id}
}
```

## Corrections and evidence

The first maintenance pilot supplied partition-local keys with global locators. The existing source check rejected this and the fixture now uses partition-local locators. Round-robin over an empty pool initially failed with a key error. Empty eligibility now produces explicit unavailability. Scratch replay first compared Python tuples to JSON arrays. Normalizing container types restored equality. A local results reader required explicit UTF-8. The first inspection of a prior Python file required BOM-aware decoding. No source changed for either encoding issue.

The original browser path lacked Playwright. The earlier cache contained only greenlet. Sandbox pip access failed, then isolated installation succeeded. First backend run passed 231 with 5 skips. Initial full research run had 890 passes, 7 skips and one frozen R8 inventory failure after extending the registry enum. Restored the exact original registry, reused versioned research definitions and kept every integrity expectation unchanged. Focused tests including the frozen inventory passed 30. Final backend repeated 231/5. Final research passed 891/7. Logs are under ignored .pytest_cache/t3 in research.log, verified.log, backend.log, verified-backend.log, vitest.log and extraction.log. No timing threshold or test selection changed to obtain a pass. Runs overlapped on this CPU. Use the qualification report for final totals.

The final verify_team.py --all command exited successfully. Independent Oracle passed 3,241 in 133.36 s. The research suite included strict fresh AT01. The final browser stage trace is lifecycle.json. ARNOLD reference exports passed 77 extraction and 23 coverage tests. The final inventory includes six edits relative to the checkpoint, 29 additions and three excluded documents. No publishing actions occurred.
