# Reproducing the integration run

Use PowerShell at the repository root with the existing Windows environment. See [sanitized measurements](team-measurements-v1.json) for package versions, source commits, BGE parameters and invalidations. Run the core with Python 3.12 and pytest via verify_team.py without --all. Use the R8 environment for the full run. The script supplies AT01 strict mode, both adapters and the isolated oracle entry, then exports label-free packets into a temporary directory for the oracle suite. No credentials or remote inference required.

~~~powershell
$py=(Resolve-Path '.runtime/python/cpython-3.12.14-windows-x86_64-none/python.exe').Path
$env:PYTHONPATH=(Resolve-Path '.venv/Lib/site-packages').Path
$env:AEKOS_R4_LIVE='1'
& $py tide-research/verify_team.py --all
& $py -m pytest -q --tb=short -p no:cacheprovider tide-research/integration-tests/test_team.py

$env:TIDE_AT01_STRICT='1'
$env:TIDE_AT01_STORE='at01_store_adapter:real_store'
$env:TIDE_AT01_POLICY='at01_policy_adapter:acquire'
$env:TIDE_AT01_ORACLE=(Resolve-Path tide-oracle/oracle_main.py).Path
& $py -m pytest -q -s -rs -p no:cacheprovider --tb=short tide-research/tests/test_at01_integration.py tide-research/tests/test_team_differential.py tide-research/model-tests/test_local_inference.py

New-Item -ItemType Directory -Force .pytest_cache | Out-Null
$run = '.pytest_cache/team-' + [Guid]::NewGuid().ToString('N')
$env:POSTGRES_URL = 'sqlite:///' + ($PWD.Path.Replace([char]92, [char]47) + '/' + $run + '.db')
$env:JWT_SECRET = [Guid]::NewGuid().ToString('N')
& $py -m pytest -q backend/tests -p no:cacheprovider --basetemp=$run --tb=short
Push-Location frontend
npm.cmd test
npm.cmd run build
Pop-Location
Push-Location tide-research
& $py -m benchmarks.integration --local --output ../.pytest_cache/team-bge.json
& $py bench/bench_invalidation_precision.py --seeds 2 --steps 50 --out ../.pytest_cache/team-precision.json
Pop-Location

git diff --exit-code 8bf84f9 bedaa51 -- backend frontend docker
git diff --exit-code 8bf84f9 -- frontend docker
git diff --exit-code 0fb7b36 -- tide-oracle
git diff --exit-code bedaa51 -- tide-research/tests/fixtures tide-research/intelligence tide-research/tide/visibility.py
~~~

| Run | Observed | Qualification |
|---|---|---|
| Combined research with strict lanes and live opt-in | 598 passed, 1 skipped | R4 Ollama timeout. Installed BGE passed. |
| Independent suite with packets and fixture hashes | 2,849 passed | Includes import checks, D3 mutations and both P-14 interpretations |
| Focused team integration | 18 passed | 17 overlap the combined run. Ranked graph test added after its collection. |
| Backend | 169 passed | One Starlette/httpx deprecation warning |
| Frontend | 57 passed, 2 skipped, production build passed | liveBackend requires authorized login and opt-in indexed search |

No final failures, expected failures or collection errors. Initial duplicate test module import was resolved with importlib collection. An initial revocation test reused a scope containing denied resources. R6 correctly withheld it. The test now repins with current scope and compares both unrestricted native ACL results and control worlds. When tighter scope checks exposed five mismatched test setups, fixture scopes were aligned and explicit refusal cases retained. Separate disagreement assertions are never counted as agreement.

The strict-only lane output was 94 per lane on each of five lanes. The individual probes and the strict rerun overlap the combined suite. test_team_integrity checks selected hashes, 12 archived R3 entries and seven R3–R8 source manifests (15, 15, 11, 13, 12, 11, 8 entries). Text checkout CRLF is normalized to LF when necessary. Eight frozen evaluator modules remain intact. R8 runner output describes the original stand-alone fixture boundary. See test_team.py for connected services.

## Demonstration index

| Scenario | Command target and boundary |
|---|---|
| Ownership, project list, exact count, resolver | test_sqlite_through_r8, real ledger, resolver and planner with controlled facts |
| Ranked retrieval and historical comparison | test_ranked_resolver_sources_keep_all_paths_and_exclude_exact_queries plus R8 local BGE and historic-delta fixtures |
| Table and diagram | R8 table-sum and dependency-path, typed fixture evidence |
| Impact, incident, research and project | R8 diamond, incident-conflict, research-needed, project-report plus test_workflow. Contradictory incident stays partial |
| Alternative revocation, outage, coverage | test_revocations_and_control_world, test_change_before_seal, test_missing_coverage_and_wrong_epoch, coverage-outage |
| Exhaustion, contradiction, unauthorized | R8 preflight-budget, rollback-order and revocation-scope |

The unchanged R8 runner matched 28/28 outcomes including safe failures and 12/12 sequential controls. CPU BGE embedded two controlled documents and a query in two calls (34 input tokens), then performed one ranked retrieval. The single measured workflow took 663.7 ms after 49.30 s loading, peak process RSS about 829 MiB. These measurements include host contention and do not estimate production throughput. No paid API or live generative model was used.
