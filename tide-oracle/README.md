# tide-oracle: independent TIDE correctness oracle (D2)

An independently implemented reference for the four TIDE version-1 exact-query
templates (`service_owners`, `open_high_priority`, `count_open_high_priority` and
`issue_resolvers`). It is the comparator for the AT01 `independent-oracle` lane.

**Status: all four templates implemented (D2).** Packet parsing, identity,
bitemporal evaluation, authorization, visibility (D1) and the four template
evaluators, witness construction and canonical comparison (D2) are implemented
and tested. Evaluation mode answers every AT01 checkpoint.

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
  evaluate.py             per-packet pipeline and failure precedence (P-17)
  compare.py              canonical result comparison with path-located differences
  cli.py                  stdin/stdout process contract, exit codes, --trace
  templates/__init__.py   the oracle's own v1 template registry
  templates/service_owners.py   owner set for one service
  templates/membership.py       open_high_priority (List) and count_open_high_priority (Count)
  templates/resolvers.py        Issue -> Resolves -> CommitWithAuthor -> Author join
tests/                    unit, adversarial (v1), permutation and independence tests
```

Data flow: `parse_packets` → `materialize` → per-template candidate selection
→ `visible_facts` → template judgement → `Judgment.wire()`.

List and Count run **one** membership computation. Count is
`{"visible_count": len(rows), "evidence": rows}` of the same rows, so the two
always share status and witnesses. Resolvers keep every authorized alternative
witness for a (commit, author) pair. Visible conflicts (for example an issue
asserted both inside and outside the membership) are reported as
`insufficient_data`, never resolved silently.

## Independence guarantees

* The oracle imports **only the Python standard library and `tide_oracle`**.
  `tests/test_independence.py` enforces this three ways:
  * a static AST scan of every source file;
  * a subprocess check that only standard-library modules are loaded;
  * a tripwire run with decoy `tide`, `backend` and `at01_harness` packages on
    `PYTHONPATH` and in the working directory. Each decoy raises if imported.
* No B0 module (`tide.*`), AT01 harness module (`at01_harness`, `issue_examples`)
  or AEKOS backend module is imported, called or copied. Temporal filtering,
  authorization, de-duplication, joins, grouping and witness construction are
  written from the TIDE specification and the packet contract.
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

**Exit codes:** 0 success, 2 invalid input (message on stderr).
`--validate-only` parses the input and prints a summary. `--trace=PATH` also
writes internal reason codes and traces (for example authorized
counterevidence) to `PATH`. Traces never go to stdout.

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

The suite includes `tests/test_adversarial_v1.py` (suite id
`tide-oracle-adversarial-v1`, seeds 1–150 per template). It checks Count/List
parity, permutation invariance, tenant isolation, revocation monotonicity and
well-formedness, and asserts that every outcome status is exercised. A change to
its generator must create a new suite version, not edit v1.

Optional frozen-data checks: point these environment variables at a checkout or
export of `origin/abhishikth-phase-2`:

```powershell
$env:TIDE_RESEARCH_FIXTURES = "<tide-research>\tests\fixtures"   # verifies the 4 fixture SHA-256s against r8-frozen-inputs.json
$env:TIDE_AT01_PACKETS      = "<path>\at01-packets-v1.json"      # the exact stdin the harness sends; must parse to 94 packets
.venv\Scripts\python.exe -m pytest tide-oracle\tests -q -rs
```

With both variables set, `tests/test_at01_labels.py` also compares the oracle's
statuses and rows with the frozen fixtures' own hand labels for all 94
checkpoints. No B0 output is used.

To run the AT01 `independent-oracle` lane itself, from a `tide-research` checkout:

```powershell
$env:TIDE_AT01_ORACLE = "<repo>\tide-oracle\oracle_main.py"
$env:TIDE_AT01_STRICT = "1"
python -m pytest tests -q -k "independent-oracle or transport"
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
| P-10 | `commit_with_author.author_id` may be absent or null. Both mean an unknown author. In `issue_resolvers`, a visible relevant commit with an unknown author gives `insufficient_data`. |
| P-11 | A visible observed-time (`time_basis = observed`) fact makes no effective-time claim at `t`. In every template it is undecidable and gives `insufficient_data` where it would contribute. |
| P-12 | Membership canonical sets are hardcoded from the research decisions: `OPEN_SET = {OPEN}` (M1.3-02), `HIGH_SET = {HIGH, CRITICAL}` (M1.3-03). |
| P-13 | A status or priority value is decided only if it is `known`, its `mapping_revision` equals the pinned revision, the raw token is in the pinned mapping, and the mapping agrees with the asserted canonical value. Otherwise the predicate is undecidable. |
| P-14 | Membership groups visible assertions by issue id **before** the project filter (m1-semantic-decisions.md "group by issue_id"). A visible assertion placing a member issue in another project is a disagreement and gives `insufficient_data`. B0 filters by project first. The 94 checkpoints do not tell the two apart. |
| P-15 | Resolvers check integrity (uncommitted, conflicting or overlapping versions) only for relevant atoms: links of the queried issue, commits named by visible links, authors named by visible commits. |
| P-16 | One `fact_id` used by two different relations is an identity integrity failure and gives `unavailable`. |
| P-17 | Failure precedence: `unavailable` (no policy, read point after head, mismatched mapping scope, integrity failure) dominates `insufficient_data` (incomplete coverage, no mapping, undecidable or contradictory candidate), which dominates `exact`. B0 checks in code order. No frozen checkpoint triggers both classes. |
| P-18 | The exact context carries `mapping: {revision, digest}` only for the membership templates; it is `null` for `service_owners` and `issue_resolvers`. |

## Limitations

* AT01 packet v1 cannot express roles, indeterminate policy decisions, mapping
  intervals or explicit resolution attribution. The oracle models what the
  packet carries; `Decision.INDETERMINATE` exists but has no producer in v1.
* Cross-field source-instance constraints (for example a project in the same
  Jira instance as its issue) are not enforced at parse time. Scope checks
  belong to the template stage.
* Agreement with B0 on the 94 checkpoints shows support for those cases only,
  not general equivalence. P-14 and P-17 are known points where the oracle and
  B0 may differ outside the frozen set.
* The adversarial v1 generator rarely produces non-empty exact membership
  results and never produces non-empty exact resolver results. Those paths are
  covered by the hand-written unit tests instead.
