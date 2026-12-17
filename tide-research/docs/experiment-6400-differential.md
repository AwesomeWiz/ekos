# 6,400-state differential: B0 and A2 against Alen's independent oracle

| | |
|---|---|
| Owner | Arnold. The oracle is Alen's; B0 is Abhishikth's evaluator |
| Harness | [`bench/cross_check_oracle.py`](../bench/cross_check_oracle.py), [`bench/classify_e3_misses.py`](../bench/classify_e3_misses.py) |
| Results | [`bench/results-oracle-crosscheck.json`](../bench/results-oracle-crosscheck.json) (original, `fc3e2c4`) · [`bench/results-oracle-crosscheck-closure.json`](../bench/results-oracle-crosscheck-closure.json) (closure, `64a7fcf`) |
| Status | Reproduced, and independently reproduced by Alen (17 December 2026). Every disagreement is P-14. P-14 is unresolved and this experiment does not resolve it |

## Purpose

The closure handoff records the earlier numbers (6,260 agreements and 140 P-14 splits) as "external evidence
only" and notes that "No newer published 6,400-state experiment" was found. This document publishes the
experiment so anyone can rerun it. It also measures what the closure changes (VT certificates, move frontier,
event completeness) do to agreement with the oracle.

The experiment answers three questions on the same committed ledger states:

- **E1:** do B0 and the oracle return the same answer?
- **E2:** with A2 maintenance and B0 as evaluator, is any cached READY answer stale?
- **E3:** the same as E2, with the oracle as evaluator, i.e. P-14 interpretation B.

It is a differential test on a synthetic workload, not a proof of soundness. The handoff says the same of
the paired trace: "Neither this trace nor query comparison establishes general soundness."

## Method

**Workload.** For each seed, 80 random steps run on a real SQLite ledger with A2 maintenance
(`step()` in the harness). The step mix is:

- 50 % upserts, of which:
  - project P, `jira:demo:project:200` or none;
  - 30 % are "alt" facts of the same issue, creating counterclaims;
  - 8 % are OBSERVED rows;
  - 5 % arrive with a sequence gap;
- 12 % deletes;
- 4 % scope-level delete events;
- 3 % unknown-change events;
- 16 % reconciliations, 30 % of them dropping one fact;
- 15 % permission-set changes.

Rejected steps (`LedgerIntegrityError`) count as part of the workload.

**Queries.** Four keys: List and Count of open high-priority issues in two projects. 20 seeds × 80 steps × 4
keys = **6,400 states**.

**E1.** After every step, B0 evaluates each key through the certified reader. The same committed state is
exported as an AT01 packet, which the oracle evaluates in-process from its own code (`tide_oracle.evaluate`).
Results are compared as whole wire results: status, rows, witnesses and counts.

**E2 and E3.** After every step, for each key, an installed READY entry that `reusable` would serve is
compared with a fresh evaluation. A difference is a missed invalidation. Guard sets come from the oracle's own
generator (`tide_oracle.guards`):

- `full`: the conservative set, including `issue.*`;
- `targeted`: without the `issue` wildcard;
- `witness_scoped`, E3 only: targeted plus `issue_id` guards for issues with a direct row.

**Classification rule (E1).** If B0 ≠ oracle, the state is labelled "P-14 counterclaim" when some issue has
open EFFECTIVE rows both in the query's project and in another non-null project. Otherwise it is labelled
"other". For E3, `classify_e3_misses.py` lists every miss and records two things: whether fresh B0 still
equals the cached answer, and whether the state holds a P-14 counterclaim.

## Inputs

| Input | Value |
|---|---|
| Original code | `fc3e2c4` "test(tide): cross-check A2 and B0 against Alen's independent oracle (0fb7b36)" |
| Closure code | `64a7fcf` on `phase-2-arnold` (all closure changes) |
| Oracle D3 | `0fb7b36` on Alen's branch (tide-oracle tree `3ff70272f6d4`) |
| Oracle D4.3 | `tide-oracle/` in this repository: tree `1167969742e1`, identical in `74378ff` (Alen's D4.3), `6fbac88` and `64a7fcf` |
| Seeds, steps | 0–19, 80. Fixed `random.Random(seed)` streams; no wall clock in the workload |
| Platform | Windows 11 laptop, CPython 3.13.1, single process |

## Commands

From the repository root. Runs 1–2 reproduce the original numbers; run 3 is the closure run.

```bash
git worktree add ../wt-fc3e2c4 fc3e2c4
git worktree add ../wt-0fb7b36 0fb7b36

# 1. original code, original oracle (D3)
cd ../wt-fc3e2c4/tide-research
TIDE_ORACLE_PATH=../../wt-0fb7b36/tide-oracle python bench/cross_check_oracle.py --seeds 20 --steps 80 --out r1.json

# 2. original code, current oracle (D4.3)
TIDE_ORACLE_PATH=<repo>/tide-oracle python bench/cross_check_oracle.py --seeds 20 --steps 80 --out r2.json

# 3. closure code, D4.3 (the default oracle path is <repo>/tide-oracle)
cd <repo>/tide-research
python bench/cross_check_oracle.py --seeds 20 --steps 80 --out bench/results-oracle-crosscheck-closure.json
python bench/classify_e3_misses.py
```

To compare two reports, ignore `config`, which holds paths and commits:

```python
import json, sys
a, b = (json.load(open(p)) for p in sys.argv[1:3])
a.pop("config"); b.pop("config"); print(a == b)
```

## Expected versus actual

Expected: run 1 reproduces the committed `results-oracle-crosscheck.json`. Every E1 disagreement is P-14. E2
has no misses, because A2 with B0 must never serve a stale answer. The closure changes may move states
between exact and insufficient, but must not add a new class of disagreement or any E2 miss.

| | Run 1: `fc3e2c4` + D3 | Run 2: `fc3e2c4` + D4.3 | Run 3: `64a7fcf` + D4.3 |
|---|---|---|---|
| E1 agree, exact | 2,214 | 2,214 | 1,186 |
| E1 agree, insufficient_data | 4,046 | 4,046 | 5,126 |
| **E1 agree, total** | **6,260** | **6,260** | **6,312** |
| E1 P-14 counterclaim (B0 exact, oracle insufficient) | 140 | 140 | 88 |
| E1 other disagreements | 0 | 0 | 0 |
| E2 A2+B0, full guards: checks / misses | 644 / 0 | 644 / 0 | 644 / 0 |
| E2 A2+B0, targeted guards: checks / misses | 1,502 / 0 | 1,502 / 0 | 1,502 / 0 |
| E3 A2+oracle, targeted: checks / misses | 1,502 / 4 | 1,502 / 4 | 1,502 / 4 |
| E3 A2+oracle, full: checks / misses | 644 / 0 | 644 / 0 | 644 / 0 |
| E3 A2+oracle, witness-scoped: checks / misses | 1,246 / 0 | 1,246 / 0 | 1,246 / 0 |
| Wall time | 4 min 23 s | 4 min 23 s | 4 min 14 s to 4 min 39 s (two runs) |

Actual:

- Run 1 equals the committed `results-oracle-crosscheck.json` exactly: every count and sample, excluding
  `config`.
- Run 2 equals run 1, so D3 to D4.3 changed nothing on this workload.
- Run 3 was executed twice: once on `15707f8`, before the report recorded provenance, then on the clean
  `64a7fcf` that produced the published file (`tide_dirty: false`). The `tide/` code is the same in both,
  and the results are identical apart from `config`.

## Disagreements, classified

- **E1, all runs:** every disagreement is "P-14 counterclaim | B0=exact oracle=insufficient_data". There
  is no "other" class. First closure sample: seed 2, step 65, `list:jira:demo:project:200`. B0 returns
  `jira:demo:issue:1` with one witness; the oracle returns `insufficient_data`.
- **E3 targeted, 4 misses** (`classify_e3_misses.py`, closure code): seed 2 step 65 and seed 8 step 16, List
  and Count of project 200 each. In all four, fresh B0 still equals the cached answer and the state holds a
  P-14 counterclaim. Alen's independent inspection: in both states a new EFFECTIVE row of the issue appears
  in project 100 while the original project-200 row stays open. None of the targeted guards (`project_id=P`,
  `project_id=<unscoped>`, `@time_basis=observed`) matches the new row; only `issue.*` does. Under
  interpretation B the counterclaim makes the answer insufficient, and the targeted set does not see it. Full and witness-scoped guards catch
  every case. That is why the conservative `issue.*` guard stays until P-14 and C-09 are settled.
- **Why run 3 differs from run 1.** The move frontier makes a scope-owned partition uncertified whenever a
  sibling scope of the same source is not certified, and the exported packet carries the same coverage. Both
  evaluators therefore return `insufficient_data` more often. Net changes:
  - agree-exact −1,028;
  - P-14 splits −52;
  - agree-insufficient +1,080.

  These are aggregate counts, not tracked state by state. E2 and E3 check counts are unchanged, and E2
  stays at zero misses.

## Reproducibility

- **Deterministic.** All randomness comes from `random.Random(seed)`. Reruns of the same code and oracle
  gave identical reports (runs 1 and 2 against the committed file; run 3 twice).
- **Provenance.** Reports written by the closure harness record `tide_commit`, `tide_dirty`,
  `oracle_commit` and the Python version. `oracle_commit` is the last commit touching `tide-oracle/` here
  (`6fbac88`), whose tree equals Alen's `74378ff`. The oracle path is recorded relative to the repository.
- **Isolation.** The harness imports the oracle in-process from `tide-oracle/`, and `tide` never imports
  it. The A1 compatibility test and policy replay use `python -I` subprocesses instead.
- **Not covered.** Two templates (List and Count) out of four, two projects, one source instance, synthetic
  data only, one process. No production A1, no real source system, and no multi-worker writes.
- **Shared inputs (Alen).** The packet's coverage-completeness flag comes from the tide reader, so E1
  cannot detect a coverage error in that reader. The harness imports the oracle in-process, and the
  E3 probes, Alen's included, reuse `OracleWorld` and A2's guard matching. The experiment therefore
  establishes reproducibility of these results, not production correctness.

## Independent reproduction (Alen, reported 17 December 2026)

Alen reran all three configurations from pinned commits on CPython 3.13.11, running the jobs concurrently,
so wall times differ. After removing `config`, all three outputs match the committed results byte for byte.

| Run | Oracle | Agree (exact / insufficient) | P-14 splits | Other |
|---|---|---|---|---|
| D3 | `0fb7b36` | 6,260 (2,214 / 4,046) | 140 | 0 |
| D4.3, original code | `74378ff` | 6,260 (2,214 / 4,046) | 140 | 0 |
| D4.3, closure code | `b45f853` (same `tide/` code as `64a7fcf`) | 6,312 (1,186 / 5,126) | 88 | 0 |

E2 and E3 match as well:

| Lane | Checks | Misses |
|---|---|---|
| E2 full | 644 | 0 |
| E2 targeted | 1,502 | 0 |
| E3 targeted | 1,502 | 4 |
| E3 full | 644 | 0 |
| E3 witness-scoped | 1,246 | 0 |

His inspection of the four E3 misses agrees with `classify_e3_misses.py` (see above).

His recommendation on C-09: keep all four provisional guards, `issue.*` included, until P-14 is formally
resolved and targeted-guard completeness is shown against the approved semantics. Zero witness-scoped
misses on this synthetic workload do not establish completeness.

## P-14

The disagreement is preserved, not resolved. B0 implements interpretation A: a qualifying direct row in P is
exact even if the same issue has an effective row elsewhere. D4.3 implements interpretation B: such a
counterclaim makes the answer `insufficient_data`. The handoff records that no unanimous decision exists, and
asks for both regressions to be kept until a new version is independently judged. Nothing in this branch
narrows a guard or changes B0 to reduce the 88 splits.
