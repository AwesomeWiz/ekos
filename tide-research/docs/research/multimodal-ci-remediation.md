# Multimodal foundation hosted CI investigation and remediation

**Review date:** 22 December 2026 (IST). **Status:** remediation reproduced and locally verified, unpublished.

## 1. Repository and hosted evidence

The working branch is `feature/abhishikth-multimodal-intelligence`, at the published commit `b17bcc1610033942af470d84e4c9b1764e658101`, whose parent is `8e13698dc499ea1ee6c157ed16814bd11c08a685`. The remote feature head matches exactly. The published delta adds 17 files and 4,815 lines. Before this investigation, no tracked work or staged changes existed. The separately maintained untracked `tide-research/docs/phase2-architecture-readiness-audit-2026-12-20.md` has SHA-256 `f12547c2004a0d919b4101cfca780a7b89883aa5661a8629b68a8190285409dc` and remains excluded. The protected remote heads observed before remediation are:

| Branch | SHA |
| --- | --- |
| `main` | `8bf84f9d887808e2a3824e33fcc71ffb70ecd69b` |
| `phase-2-integration` | `6fbac888da671e3535b29e716212ff568d08255a` |
| `phase-2-arnold` | `551eeb38844446c53b4a90ba52b356f5d42e0a09` |
| `feature/arnold-document-extraction` | `b53dda861addd69ba95ba8a9bae6f2188396bb72` |
| `antony-phase-2` | `c9b6117af5ead71fd25396830b5bacd7dc4cea60` |

The GitHub Actions read-only run/job APIs established the failed [workflow run 50965048708](https://github.com/AwesomeWiz/ekos/actions/runs/50965048708) and [job 157336541336](https://github.com/AwesomeWiz/ekos/actions/runs/50965048708/job/157336541336). Workflow `TIDE research verification`, job `research`, completed with failure at `Run python verify_team.py`. Checkout, Python setup and `Run python -m pip install pytest` all succeeded. The annotation says exit code 1. A Node.js 20 deprecation warning was present, but both associated actions had succeeded, so it is unrelated to the causal error. The run uses `ubuntu-latest`, with working directory `tide-research` and `actions/setup-python@v5` configured for Python 3.12. The supplied step traceback identifies the actual hosted interpreter as CPython 3.12.16. GitHub CLI was unavailable locally. The job-log API returned HTTP 403, so the user provided the complete failed-step excerpt directly. No authentication or approval boundary was bypassed.

The supplied first causal traceback is:

```text
Run python verify_team.py
ERROR collecting tests/test_durable_fresh.py
tests/test_durable_fresh.py:12: in <module>
    from intelligence.durable_fresh import (
intelligence/durable_fresh.py:17: in <module>
    from intelligence.entry import Exact, Lane, Ports, execute
intelligence/entry.py:13: in <module>
    from agent_runtime.planning import Registry
agent_runtime/planning.py:10: in <module>
    from model_runtime.validation import strict_json
model_runtime/validation.py:8: in <module>
    from jsonschema import Draft202012Validator
E   ModuleNotFoundError: No module named 'jsonschema'
SKIPPED [1] tests/test_projection_neo4j_live.py:30: neo4j driver not installed
1 skipped, 1 error in 1.31s
Traceback (most recent call last):
  File "/home/runner/work/ekos/ekos/tide-research/verify_team.py", line 47, in <module>
    main()
  File "/home/runner/work/ekos/ekos/tide-research/verify_team.py", line 33, in main
    subprocess.run([*common, "--import-mode=importlib", *suites], cwd=RESEARCH, env=env, check=True)
  File "/opt/hostedtoolcache/Python/3.12.16/x64/lib/python3.12/subprocess.py", line 571, in run
    raise CalledProcessError(retcode, process.args,
subprocess.CalledProcessError: Command '['/opt/hostedtoolcache/Python/3.12.16/x64/bin/python', '-m', 'pytest', '-q', '-rs', '--strict-config', '--strict-markers', '-p', 'no:cacheprovider', '--tb=short', '--import-mode=importlib', 'tests']' returned non-zero exit status 2.
Error: Process completed with exit code 1.
```

Following that error, `verify_team.py:33` raised `subprocess.CalledProcessError` when the strict pytest subprocess returned exit status 2. The wrapper returned exit status 1. The actual subprocess command was:

```text
/opt/hostedtoolcache/Python/3.12.16/x64/bin/python -m pytest -q -rs --strict-config --strict-markers -p no:cacheprovider --tb=short --import-mode=importlib tests
```

No test body had run. The Neo4j driver skip is an existing guarded opt-in, independent of the collection failure.

## 2. Root cause and exact reproduction

The workflow definition at the published commit installs only `pytest`. `tests/test_durable_fresh.py` unconditionally imports the durable fresh execution adapter. Through the existing R8 entry and R6 planning registry, it imports `model_runtime.validation`, which unconditionally imports `Draft202012Validator` and related JSON Schema interfaces. The durable-query test module therefore cannot even collect on a clean environment lacking `jsonschema`. The feature publication adds its new multimodal model tests under `model-tests`, which the default `verify_team.py` command does not collect. The published workflow was byte-identical to its prior baseline. The durable fresh-query module first entered this branch at `e491d9851e76bbeebb71cf2b910f063789f9d96a`. This is a confirmed inherited workflow dependency omission, exposed by collection of the existing durable suite. The user's exact hosted traceback and independent reproduction establish the same cause.

An existing teammate correction is commit `5b84924bd65b3f62a8c7f851f7ae7faee0e7400f` on Antony's branch, which adds the identical dependency range to the same workflow command. No teammate implementation or branch is merged or changed here.

The developer machine has CPython 3.12.14 available and Windows. `wsl --list --verbose` under authorized read-only execution reported no installed distributions. No Docker executable was available. Linux/CPython 3.12.16 exact operating-system parity therefore remains unavailable. No OS, WSL distribution or model runtime was installed. The original review had used a pre-populated environment with `pytest` 9.1.1, `jsonschema` 4.26.0, `httpx` 0.28.1 and `neo4j` 6.3.1. Its clean Git archive was used for backend regression. The complete research run used `verify_team.py --all` with existing dependency paths, so that prior verification did not reproduce the CI install-and-run command.

For independent reproduction a fresh Git archive of published commit `b17bcc1610033942af470d84e4c9b1764e658101` was extracted to an ignored disposable directory with all relevant `docs`, `backend`, `tide-research`, `tide-oracle` and workflow files. A new venv was created with CPython 3.12.14 and without system site packages. The original CI commands were executed from the archive's `tide-research` directory with no injected `PYTHONPATH`, no actual model/Neo4j opt-ins, and the venv as the Python interpreter:

```text
python -m pip install pytest
python verify_team.py
```

The first command installed `pytest` 9.2.0 and its ordinary dependencies. The isolated environment confirmed `pytest=True`, `jsonschema=False`, `neo4j=False`. The second command reproduced the exact same import chain and `ModuleNotFoundError: No module named 'jsonschema'`, one existing Neo4j skip and one collection error (3.57 s). The resulting pytest exit status was 2 and wrapper exit status was 1. The reproduction required neither Linux-specific behavior nor inference services. Full raw local logs are retained in ignored temporary evidence directories. The first causal error is the missing schema validator; the wrapper failure cascades from it.

## 3. Minimal correction and coverage

The only implementation/configuration change is `.github/workflows/tide.yml`:

```diff
-      - run: python -m pip install pytest
+      - run: python -m pip install pytest "jsonschema>=4.18,<5"
       - run: python verify_team.py
```

This declares the schema validator required by the pre-existing imported code and matches the reviewed compatible range on Antony's branch. It keeps the trigger, operating system, Python version, working directory, permissions and exact test execution command unchanged. It does not suppress any test, relax a validation rule, select away a suite or alter any frozen expected result. The default hosted job verifies strict AT01, the full `tests` directory and the isolated independent Oracle. The separate `--all` command includes the R2–R8 and multimodal adversarial suites. The user requested complete local verification of that wider suite as well. Changing the hosted scope or introducing extra dependency pins is outside the established single-dependency correction. The currently resolved package versions are recorded below; the range allows future compatible 4.x releases, as the shared workflow convention already allows.

The corrected workflow command was executed in a second newly created venv, again with system site packages disabled, installing only `pytest` and `jsonschema` and their dependencies. `pip check` reported no broken requirements. Relevant resolved versions were `pytest` 9.2.0, `jsonschema` 4.26.0, `jsonschema-specifications` 2025.9.1, `referencing` 0.37.0, `attrs` 26.1.0, `rpds-py` 2026.9.1 and `typing_extensions` 4.16.0; `neo4j` and `httpx` remained absent. The installer also selected `colorama` for Windows. The corrected command passed research test collection and the entire core suite (363 passed, one intentional missing-Neo4j-driver skip in 422.34 s), including strict fresh AT01. It subsequently found a distinct Oracle byte-integrity failure in the Windows CRLF export.

The first failing test in that run was `tide-oracle/tests/test_schema.py::test_frozen_at01_fixture_files_are_unmodified`. At line 219 the test compares the exact fixture-file SHA-256 with the published frozen value. For `at01-replay-v1.json`, it expected `e97b67086bb1bc19f4b05c70af1bbd6dbf56aba2ac15ebea224db6b3551b37bb`, but the Windows archive produced `81804a157d14981668d4d557a5c85e4648b6d7ae83373503aff7793884b9a335`. The Oracle result was 3,240 passed and one failed in 260.35 s, followed by the wrapper's `CalledProcessError` from the independent-suite subprocess (exit 1). This is an observed local failure, separate from the first hosted collection error. The test intentionally checks bytes, and no assertion was changed.

The original working-tree fixture, Git blob and second LF archive all have the expected SHA-256. Comparison of the first archive against Git blobs established only CRLF/LF conversions, including that exact fixture. The `core.autocrlf=false` archive contains the exact Git blob bytes and the byte-integrity test passes in the same corrected venv (`python -m pytest -q --strict-config --strict-markers -p no:cacheprovider tests/test_schema.py::test_frozen_at01_fixture_files_are_unmodified`, with `TIDE_RESEARCH_FIXTURES` set to its published LF fixture directory, one passed in 0.18 s). The remediation for this reproduction artifact is to use the byte-exact archive, consistent with the hosted Ubuntu checkout. No fixture, Oracle code, test, Git attribute, frozen hash or historical benchmark was changed. The entire corrected default sequence was rerun from the LF archive with only its declared dependencies. It passed 363 core research tests with one intentional Neo4j driver skip and all 3,241 independent Oracle tests, returning exit 0. This establishes local end-to-end success of the corrected recipe in a minimal Python environment.

## 4. Environment parity and multimodal sensitivity

| Area | Assessment |
| --- | --- |
| Python and OS | Hosted CPython 3.12.16 on Ubuntu, reproduction CPython 3.12.14 on Windows. Independent missing-module reproduction matches the causal hosted traceback. Exact Linux execution is unavailable because WSL has no distribution. No OS-specific source correction is justified. |
| Dependencies | Hosted installed `pytest` only. Previous full local suite inherited a rich site-packages environment. The corrected minimal environment explicitly installs the one missing unconditional dependency. The optional Neo4j driver skip remains valid. The wider offline model suites use installed `httpx` for transport doubles and are intentionally outside the original default CI job; actual model qualification is separate. |
| Module discovery | Hosted and clean reproduction invoke `verify_team.py` inside `tide-research`. The script explicitly adds the research tests directory to subprocess `PYTHONPATH`, sets strict AT01 adapters and constructs absolute paths from `Path(__file__)`. The isolated independent Oracle subprocess receives only frozen packets and fixture paths. No `PYTHONPATH` override is required for the default CI recipe. |
| Case and paths | The clean archive comparison found no case-fold collisions. The new consumer and model test code uses package names and `pathlib` rather than a fixed Windows path. Windows-only commands are confined to the deployment documentation. The previous archive's CRLF conversion differs from the usual hosted LF checkout; 428 paths were EOL-only differences and zero other differences, excluding the one workflow overlay. The second export configured `core.autocrlf=false` was verified against 439 tracked Git blobs with zero mismatches apart from the intentional corrected workflow overlay. The `-text` historical artifacts were retained byte-for-byte. |
| Frozen artifact integrity | `test_team_integrity.py` checks exact SHA-256 where available and canonical LF for the approved text suffixes. The independent Oracle's fixture-integrity test instead requires exact frozen LF bytes, which detected the local CRLF export and passed on the byte-exact archive. Git attributes preserve the raw measured historical artifacts. The original multimodal manifest and controlled benchmark remain in the published tree and untouched. The manifest's Windows working-tree SHA-256 `57bc50746cf0397d7e9c0a96305e25c78957c8d8acc3b1f96559eb1800ee5f0c` differs from the Git LF blob SHA-256 `9ef4ec99932c0b4e0dd5809a0fd5bdfd28740506046d16b3d6a34799d601497f` solely by line endings. Both have canonical manifest digest `99c3d4d270a58ccfe3f7abe50759a3534c4aaaa32a0901edcf5c7973418ed23c`. The synthetic generator and manifest verification re-executed the 12 original cases, preserving 20 candidate entities, 3 directed edges and 2 ambiguous connectors. |
| Test collection | The default recipe collects only `tide-research/tests`, including the existing durable test module that caused this failure. `model-tests/test_distributed_multimodal.py` is collected by `--all`, not the failing CI command. The new multimodal package and backend service are not imported through the failing chain. |
| Hardware and network | Ordinary default verification needs no running inference service, GPU, Tailscale, remote node, OCR, actual model weights, enterprise credentials or Neo4j. The optional live probes remain opt-in. In the wider suite, runtime/transport tests use synthetic `httpx.MockTransport` and static fixture providers; the authenticated backend tests use synthetic credentials and isolated SQLite/Chroma storage. Only small test/schema dependency wheels were downloaded into isolated venvs. |
| Locale/timezone/resource use | The observed failure happens before temporal evaluation. Strict comparisons use pinned UTC/time semantics and synthetic fixture inputs. No locale-dependent correction is indicated. Local test durations differ from hosted collection timing and concurrency/hardware; existing deadlines are preserved. |

The 17 published files were inspected in the prior final review and reconciled against the exact Git export here. The new `evidence.py` verifies digests of bounded serialized records, `runtime.py` uses typed R4 contracts and synthetic qualification endpoints, `visual.py` uses schema validation, `retrieval.py` employs static fixture data and bounded authorized reads, and the backend service remains a controlled internal development/demo service. Benchmark rendering uses original procedural RGB PNGs, and the manifest pins canonical JSON expectation and image digests. Actual PNG compression output across a different Linux zlib build is not established by this Windows review. The default hosted failed before any of these multimodal-specific tests ran. No corpus, manifest, benchmark artifact, model identity, fixture transport, authorization check or exact evaluator changes are justified by the missing dependency.

## 5. Full verification, preservation and publication gates

| Run | Observed result |
| --- | --- |
| Original clean CI recipe, pytest-only venv | Reproduced hosted error, one collection error, one Neo4j driver skip, pytest exit 2, wrapper exit 1 |
| First corrected recipe, Windows CRLF archive | 363 passed, one skipped in 422.34 s. Oracle 3,240 passed, one raw-fixture hash failure in 260.35 s, wrapper exit 1. This intermediate failure is preserved in the evidence. |
| Focused exact fixture integrity, LF archive | One passed in 0.18 s in the corrected minimal venv |
| **Corrected full hosted recipe, byte-exact LF archive** | **363 passed, one skipped in 387.78 s. Independent Oracle 3,241 passed in 248.95 s. Exit 0.** |
| Complete backend regression | 219 passed, five skipped in 228.27 s, clean published archive and existing local dependencies |
| Complete research `verify_team.py --all` | 822 passed, seven skipped in 423.44 s, byte-exact LF archive and existing local dependencies |
| Independent Oracle in the complete research run | 3,241 passed in 272.10 s, separate suite |
| Focused multimodal adversarial regression | 72 passed in 11.92 s, LF archive. These cases overlap the complete research suite. |
| Strict fresh AT01 | 470/470 in each successful verification recipe (94 per lane). Counts overlap the core research suite and are not additional tests. |
| Controlled multimodal benchmark | 12/12 fixture validations, 20 entities, three directed edges, two ambiguous connectors; canonical manifest and held-out expectation digests match |
| Frozen artifact integrity | Passed in both successful research recipes and independent Oracle suites. All four frozen fixture files match expected exact digests in the LF archive. |
| Frontend regression | 58 passed, two skipped in 77.57 s |
| Frontend production build | Passed TypeScript and Vite, Vite 10.54 s, isolated build output |

The five strict fresh lanes are synthetic store/synthetic policy, real store/synthetic policy, synthetic store/real policy, real store/real policy and independent Oracle. `verify_team.py` forces `TIDE_AT01_STRICT=1`, verifies the configured adapters and checks the exported checkpoint inventory is exactly 94. No unconfigured real lane is silently skipped. These are fresh comparisons, not guarded acceptance. The seven optional skips in the wider research suite are four real Neo4j tests and three live model opt-ins. The minimal environment skips the Neo4j test module once because the driver is absent, accounting for the lower default-collection skip count. Five backend skips are the prior unified live pilot, two actual model and two Neo4j tests. The two frontend skips require an authenticated live application. All focused tests and both default core runs overlap the complete research count. No combined total is claimed. Actual GPU, native vision, live OCR, remote inference and production document integration were not run. No model downloads or system installations occurred.

### Reproducible commands and environments

The original and corrected source exports came from the exact published Git commit. To reproduce the byte-exact archive on Windows, use `git -c core.autocrlf=false archive --format=zip <published-SHA> docs backend tide-research tide-oracle .github`, expand to a fresh ignored directory, overlay the corrected workflow only and use an independently created virtual environment without system site packages. The workflow itself performs the following commands from its research working directory, after the declared Python setup:

```text
python -m pip install pytest "jsonschema>=4.18,<5"
python verify_team.py
```

The first reproduction ran `python -m pip install pytest` followed by `python verify_team.py`, using the separate pytest-only venv. Both reproduced Windows environments used CPython 3.12.14. The corrected dependency environment was freshly created, `pip check` succeeded, and `PYTHONPATH`/`PYTHONHOME` and real Neo4j test opt-ins were unset for the default recipe. All temporary data was directed to disposable directories. The LF rerun used exactly the same corrected environment and command; no additional package was installed between the CRLF and LF attempts.

For the broader suite, the existing local dependency path (Python 3.12.14, pytest 9.1.1, jsonschema 4.26.0 and httpx 0.28.1) was made available with `PYTHONPATH` set to the existing `.venv/Lib/site-packages`, offline Hugging Face/Transformers flags, no available CUDA and live-model/Neo4j opt-ins removed. Run the complete suite from the LF archive root, then the focused suite from its `tide-research` directory with the research path added to `PYTHONPATH`:

```text
python tide-research/verify_team.py --all
python -m pytest -q -rs -p no:cacheprovider --basetemp <isolated-temp> model-tests/test_distributed_multimodal.py
```

The complete backend regression used the unmodified published backend from the clean archive with the archived research package on `PYTHONPATH` and the existing local dependency path. A synthetic JWT signing key was generated for the test process, SQLite pointed to a disposable database, Chroma pointed to a disposable directory, and the live Neo4j URI was an unavailable loopback port. From that backend directory the command was `python -m pytest -q -rs -p no:cacheprovider --basetemp <isolated-temp> tests`. The frontend source is identical to the published tree; from `frontend`, `npm.cmd test -- --maxWorkers=1` and `npm.cmd run build -- --outDir <isolated-build>` passed with the existing installed frontend dependencies. Vite warned that the intentionally isolated output directory lay outside the project root and would not be emptied. The command succeeded. The controlled benchmark called `benchmarks.multimodal.controlled.run()` and `verify_manifest()` from the LF archive, comparing the canonical and held-out hashes and structural counts, retaining outputs only in the ignored investigation directory. No frozen benchmark file was regenerated.

### Preservation and proposed inventory

The only tracked diff against `b17bcc1610033942af470d84e4c9b1764e658101` is the one-line dependency addition to `.github/workflows/tide.yml`. All 17 published multimodal implementation, test, corpus and reporting files are byte-identical in Git to the published commit. The LF archive check validated 439 tracked relevant files against their Git blob IDs, except the explicit corrected workflow overlay. The independent Oracle and historical and frozen research artifacts remain unchanged. The four provisional C-09 guards (`project_id=P`, `project_id=<unscoped>`, `@time_basis=observed`, `issue.*`) and existing production gates are untouched. The complete suite passed closure, guard and integrity tests. Prior local model identity and enterprise data were neither accessed nor changed for this fix. The fixture/remote separation, authenticated application boundary, current source grants, exact query semantics and production evidence gate remain the published controlled foundation's behavior. No new inference, physical extraction, application route, A1, guarded A3 or A4 implementation was introduced.

Proposed correction inventory (unstaged):

- Modified `.github/workflows/tide.yml` (one dependency line).
- New `tide-research/docs/research/multimodal-ci-remediation.md` (this investigation, reproduction and verification report).

The untracked architecture-readiness audit remains excluded and its SHA-256 unchanged. The ignored archives, virtual environments, test logs, synthetic databases and build products are outside the proposed inventory. No commits, pushes, branch merges or history rewrites have occurred.

| Decision | Verdict |
| --- | --- |
| Local CI remediation review | **GO.** Causal error independently reproduced, minimal correction applied, exact corrected local recipe succeeds from byte-exact Git contents and complete separate regressions pass. |
| Publication of correction | **GO subject to explicit authorization.** Only the workflow dependency line and this report are proposed. |
| Hosted CI acceptance | **NO-GO until a successful actual hosted workflow runs at the corrected revision.** The existing published failing run remains the only hosted evidence. Linux distribution and exact runner patch parity are unavailable locally. |
| Production document/remote inference, A1, guarded A3 and A4 | **NO-GO.** Existing outstanding shared contracts and hardware qualification gates remain in force. |

Stop for review and explicit publication authorization. No subsequent implementation milestone has been initiated.
