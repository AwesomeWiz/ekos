# Enterprise authorization verification

Base `cc75c5ceefce29170761b698ed3e03836128a3e5`. Tested implementation tree in local commit `3dca431f8f5f2f60ea3e551d7bf8b0aed2bf2b68`. Synthetic credentials and disposable databases only.

| Suite | Final result |
|---|---|
| Backend, including GitHub/Jira singleton synchronization, projection preflight and application claim | 203 passed, zero failed/skipped, two dependency deprecation warnings |
| Research and integration, including strict fresh AT01, release, rotation, crash recovery, complete witness, temporal and document suites | 746 passed, zero failed, two optional live-model probes skipped |
| Independent oracle on 94 exported neutral packets, Python.org 3.13.2 isolated environment | 3,241 passed, zero failures/skips |
| Local frontend tests and production build | Dependency install blocked. Offline npm cache missed whatwg-url. Online install failed. Build and test commands returned 127 for missing tsc and vitest. Hosted results must be checked on the publication SHA. |

Local primary total is **4,190 passes and two skips**. The five strict fresh AT01 lanes each exercise the same 94 unique checkpoint IDs. These lanes, all focused authorization tests, frozen artifact checks and oracle independence checks are included above. The previous frontend results belong to an earlier commit.

## Commands

The backend ran from a disposable export without local environment files. In the commands below, ROOT is the checkout, RUN is the disposable directory and PY is the project's .venv/bin/python (3.14.3).

```sh
(cd "$RUN/backend" && POSTGRES_URL=sqlite:///./backend-test.sqlite "$PY" -m pytest -q -rs -p no:cacheprovider tests)
(cd "$ROOT/tide-research" && TIDE_AT01_STRICT=1 TIDE_AT01_STORE=at01_store_adapter:real_store \
 TIDE_AT01_POLICY=at01_policy_adapter:acquire TIDE_AT01_ORACLE="$ROOT/tide-oracle/oracle_main.py" \
 PYTHONPATH=tests PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$PY" -m pytest -q -rs --strict-config --strict-markers \
 -p no:cacheprovider --tb=short --import-mode=importlib tests integration-tests enterprise-tests agent-tests \
 reasoning-tests model-tests planner-tests benchmarks/{adaptive,enterprise,agents,evidence_support}/tests)
PYTHONPATH="$ROOT/tide-research/tests:$ROOT/tide-research" "$PY" -c 'from at01_harness import checkpoints; import json,pathlib,sys; packets=[c.input() for c in checkpoints()]; assert len({p["id"] for p in packets})==len(packets)==94; pathlib.Path(sys.argv[1]).write_text(json.dumps(packets))' "$RUN/packets.json"
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -m venv --without-pip "$RUN/oracle-env"
(cd "$ROOT/tide-oracle" && PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH="$ROOT/.venv/lib/python3.14/site-packages" \
 TIDE_AT01_PACKETS="$RUN/packets.json" TIDE_RESEARCH_FIXTURES="$ROOT/tide-research/tests/fixtures" \
 "$RUN/oracle-env/bin/python" -m pytest -q -rs --strict-config --strict-markers -p no:cacheprovider tests)
(cd "$RUN/frontend" && npm ci --offline --no-audit --no-fund)
(cd "$RUN/frontend" && npm ci --no-audit --no-fund --fetch-retries=0)
(cd "$RUN/frontend" && npm run build)
(cd "$RUN/frontend" && npm test)
```

Earlier combined harness attempts exposed environment differences. Plain Python 3.13 lacked pytest. Loading Python 3.14 binary extensions in 3.13 produced 12 collection errors. The 3.14 harness ran the research suites but four isolated oracle probes found the distributor's sitecustomize. A reused 3.13 interpreter also failed isolation. A newly created Python.org environment ran the unmodified oracle successfully. Production modules, frozen fixtures and expected hashes in the oracle were untouched.

The staged implementation diff passed whitespace and common token/private-key signature checks. It has no production route registration, streaming handler, A1 installation, oracle import in production, guard replacement or A4 entry point. The regression suite verifies the frozen research inventory and its source manifests. Local application authentication was exercised using signed synthetic test identities. No live provider, hosted model, multi-host transport or real document extractor was exercised.

Git CLI publication failed to resolve github.com. Publication through the GitHub connector independently compared every uploaded blob and the complete implementation tree against local Git. The corresponding GitHub implementation commit is `51dcfcf9643cd5040b0206d826d7947c10b757e6`, tree `c13ded14023d83700896cf50b05e25d763cb33e6`.

The first hosted publication at `c5cebe7706b0eff631637d36751d18b160f16f17` exposed a clean-runner dependency during collection of the durable-fresh application tests. The research workflow now installs jsonschema for the scheduler’s schema validator. No assertions were relaxed.

The corrected publication at `5b84924bd65b3f62a8c7f851f7ae7faee0e7400f` passed both hosted workflows. The frontend production build succeeded with 58 tests passed and one skipped. Hosted research passed 370 tests and the oracle passed 3,241. Counting the hosted frontend once alongside the broader local suites gives 4,248 passes and three skips. [Frontend run](https://github.com/AwesomeWiz/ekos/actions/runs/50662853611) · [Research run](https://github.com/AwesomeWiz/ekos/actions/runs/50662853540)
