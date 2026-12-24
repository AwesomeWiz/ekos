# Master Task 2 progress

WP0 verified cba5c77d64f338ef272a6f15b5e5566ca494149b on feature/abhishikth-phase2-intelligence-consolidation. Prior archive SHA256 4433619d35de7fe5b0d1bc2b23b408ae5ecf1faf71024f804334d808557604d4 and V3 delta 5 edited + 23 added verified. New .pytest_cache/task2-pre.zip contains 78 accepted paths, CRC and bytes checked, SHA256 20105dead1ee3ecf799441e8c1dfcde6d5c37bf40ecb0d21b0f46ab4e7d98e77. Recover individual paths by extracting to scratch first. No guide changes. Fetched origin, historical references unchanged.

WP1 inspected owner proposals and documented recommendations in v3-task2-integration-handover.md. WP2–WP5 implemented snapshot checks, AT01-only temporal execution, reverse closure and eligible postings. WP6–WP12 added native PDF ingestion through Arnold's package, V3 adapters, arithmetic, diagram reconstruction, synthetic interpretation rejection and authenticated application integration. WP13 stored results and the input/code manifest under benchmarks/task2. WP14 verification record follows.

## Reproduction

Use a fresh isolated copy of the complete working tree including uncommitted files, with the local Git objects available. Run from the repository root. The benchmark programs create results exclusively. Before replay in scratch, keep supplied result JSON in a separate comparison directory. Leave frozen V2, V3, AT01 and Oracle files alone. The local scratch cache is not a distribution dependency.

```powershell
$py=(Resolve-Path '.runtime/python/cpython-3.12.14-windows-x86_64-none/python.exe').Path
$base="$pwd/.venv/Lib/site-packages"
$env:PYTHONPATH="$base;$pwd/tide-research"
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:PYTHONDONTWRITEBYTECODE='1'
& $py tide-research/benchmarks/task2/prepare.py
& $py -m pip install --disable-pip-version-check --retries 1 --only-binary=:all: --target .pytest_cache/t2/vendor -r .pytest_cache/t2/upstream/requirements-extraction.txt
$deps="$base;$pwd/.pytest_cache/t2/vendor;$pwd/.pytest_cache/t2/upstream;$pwd/.pytest_cache/t2/upstream/tests"
$env:PYTHONPATH="$deps;$pwd/tide-research"
& $py -m pytest -q -rs --tb=short -p no:cacheprovider .pytest_cache/t2/upstream/tests
$env:PYTHONPATH=$base
Push-Location .pytest_cache/t2/temporal/tide-research
& $py -m pytest -q -p no:cacheprovider --tb=short tests/test_coverage_registry.py
Pop-Location
$env:PYTHONPATH="$deps;$pwd/tide-research;$pwd/tide-research/tests"
Push-Location tide-research
& $py -m pytest -q --tb=short -rs -p no:cacheprovider --import-mode=importlib integration-tests/test_task2.py integration-tests/test_knowledge_v3.py
& $py -m benchmarks.task2.qualification
& $py -m benchmarks.task2.controls
& $py -m benchmarks.task2.transfer
& $py -m benchmarks.task2.scale "$HOME/.cache/huggingface/hub/models--BAAI--bge-base-en-v1.5/snapshots/a5beb1e3e68b9ab74eb54cfd186867f64f240e1a"
$env:PYTHONPATH=$deps
& $py verify_team.py --all
Pop-Location
$env:PYTHONPATH="$deps;$pwd/tide-research"
$env:POSTGRES_URL='sqlite:///:memory:'
Push-Location backend
& $py -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp=../.pytest_cache/t2/backend-final
Pop-Location
Push-Location frontend
npm.cmd test -- --maxWorkers=1
npm.cmd run build
Pop-Location
git diff --check
```

## Evidence and recovery

- Fetched origin without merging. Initial sandbox package download denied, approved isolated installation succeeded. First two partial exports missed diagram_qualification_corpus and pdfium_reference. Corrected prepare.py. Unmodified upstream extraction and geometry suite passed 77 tests with one ReportLab deprecation warning. Coverage export initially lacked frozen issue JSON, producing 21 passes, one failure and one error. Included the original fixture directory in the isolated export and all 23 passed. Two passing tests reproduce existing unsafe ledger behavior.
- Focused authenticated FastAPI test passed. Original complete backend suite passed 230 with 5 opt-in skips. Frontend passed 60 with 2 live backend opt-in skips. Vite and TypeScript production build passed. No new browser qualification.
- The first complete research run after digest hardening had 840 passes, 7 skips and 22 failures from a local variable shadowing the manifest function. Renamed it to extraction. All 25 focused cases passed. Full verify_team.py --all then passed 862 with 7 skips in 301.55 s and the isolated Oracle passed 3,241 in 152.74 s. Four skips require disposable Neo4j and three require explicit live models. The 94 × 5 strict fresh comparisons are included in that research run. No guarded acceptance.
- After reviewing the wildcard characterization, restricted the internal temporal operator to a publisher-bound single fixture partition and added a wrong-source empty control. This tightening occurred during the full run. Reran the temporal matrix, qualification experiment and 35 combined focused V3 tests on the final version. The full count alone should not be used as specific evidence for the last tightening. Earlier qualification output is archived in ignored .pytest_cache/t2/pre-binding-results.json. No retries changed timing limits. A pilot crop generator incorrectly supplied two coordinates and was corrected to an actual four-coordinate PDF crop box.
- Local logs are .pytest_cache/t2/research.log, research-final.log, backend.log, backend-final.log and vitest.log. The pinned extractor and temporary dependencies are ignored. Benchmark wall and process CPU measurements overlapped local regression activity. Do not infer production latency.
- Final backend rerun after digest binding passed 230 with 5 skips in 212.31 s. The two warnings concern the Starlette test client and ReportLab deprecations. The skips require explicit qualified model, cached BGE or disposable Neo4j infrastructure. No new live services were provisioned. Verified all 30 manifest hashes and the exact 7 edited and 27 added paths against the checkpoint. Index empty and git diff --check clean.

Next step for review is to inspect transfer-results.json against Arnold's original generated pages and decide the transitive geometry mapping with Arnold and Antony. No production enablement or Task 3 execution is implied.
