# tide-oracle: independent TIDE correctness oracle (D1)

An independently implemented reference for the four TIDE version-1 exact-query
templates (`service_owners`, `open_high_priority`, `count_open_high_priority` and
`issue_resolvers`). It is the comparator for the AT01 `independent-oracle` lane.

**Status: foundation stage.** Packet parsing, identity, bitemporal evaluation,
authorization and visibility are implemented and tested. Template evaluation is
not implemented yet: evaluation mode exits with code 3.

Owner: Alen. Approved scope (Abhishikth): a standalone root-level `tide-oracle/`,
independent evaluation of all four templates, independent temporal and ACL
evaluation, AT01 packet v1 as the provisional C-08 interchange, the 94 frozen
AT01 checkpoints preserved unchanged, and a separate versioned adversarial suite.

## Architecture

```
oracle_main.py            AT01 entry point (run as `python -I oracle_main.py`)
tide_oracle/
  errors.py               OracleInputError, QueryBindingError (C-01 codes)
  identity.py             opaque identifiers, Principal, source-qualified EntityToken
  temporal.py             UTC instants, half-open valid/transaction intervals, read point
  schema.py               strict AT01 packet v1 parsing into immutable typed records
  acl.py                  pinned policy: default deny, deny precedence, all required resources
  materialize.py          facts + event images + extra_facts -> candidate multiset
  visibility.py           tenant, bitemporal and ACL visibility; unavailable conditions
  canonical.py            witness references, ordering, mapping digest, exact context
  judgment.py             Exact (possibly empty) vs Abstain(insufficient_data | unavailable)
  cli.py                  stdin/stdout process contract, exit codes
  templates/__init__.py   the oracle's own v1 template registry (evaluators: next stage)
tests/                    pytest unit, permutation and independence tests
```

Data flow: `parse_packets` → `materialize` → per-template candidate selection
(next stage) → `visible_facts` → template judgement → `Judgment.wire()`.

## Independence guarantees

* The oracle imports **only the Python standard library and `tide_oracle`**.
  `tests/test_independence.py` enforces this three ways:
  * a static AST scan of every source file;
  * a subprocess check that only standard-library modules are loaded;
  * a tripwire run with decoy `tide`, `backend` and `at01_harness` packages on
    `PYTHONPATH` and in the working directory. Each decoy raises if imported.
* No B0 module (`tide.*`), AT01 harness module (`at01_harness`, `issue_examples`)
  or AEKOS backend module is imported, called or copied. Temporal filtering,
  authorization, de-duplication and (later) joins, grouping and witness
  construction are written from the TIDE specification and the packet contract.
* B0 source was read only to learn the externally observable output format that
  the AT01 comparator checks byte-for-byte (see provisional decisions).
* Visibility and materialization are whole-set computations. Permutation tests
  show that input order cannot change any result.
* Internal reason codes and hidden-fact traces never reach stdout, and input
  errors never echo fact payloads.

## Input/output contract (AT01 packet v1, provisional C-08)

**Process.** The AT01 harness (`tide-research/tests/at01_harness.py`,
`compare_oracle`) runs `python -I <script>` with a 90-second timeout. stdin is a
UTF-8 JSON array of packets. stdout must be one JSON object mapping **every**
checkpoint id to `{"result": R, "context": C}`. The comparator checks canonical
JSON equality (`sort_keys=True`), so list order matters and `1` differs from
`true`.

**Packet v1 keys (all required, no others):** `schema_version` (1), `id`,
`tenant`, `principal_id`, `snapshot_label`, `query`, `valid_at`, `known_epoch`,
`committed_epoch`, `policy_epoch`, `policy` (`null` or `{read_grants,
read_denies}`), `complete`, `facts`, `extra_facts`, `events` (`[{epoch, kind,
version_images}]`), `mapping` (`null` or `{scope, revision, status, priority}`).

**Fact record:** `tenant, fact_id, version, relation, fields, time_basis,
valid_from, valid_to, tx_from, tx_to, resource_id, source{source_id, version,
resource_id}`, plus optional `additional_resources` and `additional_sources`.
Relations: `ownership`, `issue`, `resolves`, `commit_with_author`, `author`.

**Result R:** `{"status": "insufficient_data" | "unavailable"}`, or an exact
template payload. **Context C:** `null` unless exact; otherwise `{tenant,
principal_id, valid_at, known_epoch, policy_epoch, snapshot_label, mapping}`.

**Exit codes:** 0 success, 2 invalid input (message on stderr), 3 evaluation not
implemented. `--validate-only` parses the input and prints a summary.

The 94 neutral checkpoints are built by the harness from four frozen fixture
files on `origin/abhishikth-phase-2` (11 `service_owners`, 33
`open_high_priority`, 33 `count_open_high_priority`, 17 `issue_resolvers`). This
directory contains no copy of them.

## Setup

No dependencies beyond Python 3.11+ for the oracle itself. The tests use pytest,
which is already present in the repository's `.venv`. Nothing needs installing.

## Test commands

From the repository root:

```powershell
.venv\Scripts\python.exe -m pytest tide-oracle\tests -q
```

Optional frozen-data checks: point these environment variables at a checkout or
export of `origin/abhishikth-phase-2`:

```powershell
$env:TIDE_RESEARCH_FIXTURES = "<tide-research>\tests\fixtures"   # verifies the 4 fixture SHA-256s against r8-frozen-inputs.json
$env:TIDE_AT01_PACKETS      = "<path>\at01-packets-v1.json"      # the exact stdin the harness sends; must parse to 94 packets
.venv\Scripts\python.exe -m pytest tide-oracle\tests -q -rs
```

Run the entry point the way the harness does (a `cmd` redirect passes the bytes
unchanged; Windows PowerShell 5.1 pipes re-encode text):

```powershell
cmd /c "python -I tide-oracle\oracle_main.py --validate-only < <path>\at01-packets-v1.json"
```

## Known provisional decisions

These follow the provisional C-08 interchange or the observed AT01 comparator
format. None of them has been confirmed as a team contract.

| ID | Decision |
|---|---|
| P-01 | Opaque identifiers must be non-empty strings without surrounding whitespace or control characters; compared case-sensitively. |
| P-02 | Witness reference `[tenant, fact_id, version, source_id, source_version]`, plus `[[source_id, version], ...]` only when additional sources exist (sorted, primary excluded). |
| P-03 | Ordering is Python code-point ordering of strings and string tuples (version `"10"` sorts before `"2"`). |
| P-04 | Context `valid_at` is UTC `isoformat()` text (`+00:00`). |
| P-05 | Materialization: `facts` is a multiset; each event's images replace all earlier records with the same `(tenant, fact_id, version)`; `extra_facts` are appended. This matches the harness on all 94 checkpoints (the only duplicate identity, `j42/2`, is an identical delivery in corpora without events). |
| P-06 | Mapping digest: SHA-256 of canonical JSON `{tenant, scope, revision, status, priority, valid_from: null, valid_to: null, tx_from: 0, tx_to: null}`. It reproduces the published digest. |
| P-07 | `issue_type` is accepted and preserved but not used by any v1 template. Canonical status/priority values are not restricted to a hardcoded enum. |
| P-08 | A version whose `tx_from` or `tx_to` is after the committed head is uncommitted. If readable, it makes the read unavailable; if denied, it is hidden. |
| P-09 | Input-contract violations (including unsupported or invalid queries) fail the whole run with exit 2. No per-checkpoint status is invented. |
| P-10 | `commit_with_author.author_id` may be absent or null. Both mean an unknown author; the template stage decides the consequence. |

## Limitations

* Template evaluation (all four templates) is not implemented yet.
* AT01 packet v1 cannot express roles, indeterminate policy decisions, mapping
  intervals or explicit resolution attribution. The oracle models what the
  packet carries; `Decision.INDETERMINATE` exists but has no producer in v1.
* Cross-field source-instance constraints (for example a project in the same
  Jira instance as its issue) are not enforced at parse time. Scope checks
  belong to the template stage.
* Agreement with B0 on the 94 checkpoints will show support for those cases
  only, not general equivalence. The adversarial suite is a later stage.
