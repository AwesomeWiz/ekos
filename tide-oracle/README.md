# tide-oracle: independent TIDE correctness oracle (D3)

An independently implemented reference for the four TIDE version-1 exact-query
templates (`service_owners`, `open_high_priority`, `count_open_high_priority` and
`issue_resolvers`). It is the comparator for the AT01 `independent-oracle` lane,
and (D3) an independent reference for A1 evidence compilation and predicate guards.

**Status: D3 reference evidence layer implemented.** Packet parsing, identity,
bitemporal evaluation, authorization, visibility (D1), the four template
evaluators, witness construction and canonical comparison (D2) and the evidence
compiler, predicate guards and selective invalidation reasoning (D3) are
implemented and tested. Evaluation mode answers every AT01 checkpoint.

**Scope of D3.** The evidence, guard and change types are oracle-internal and
provisional. The shared contracts they relate to (C-09, C-10, C-12, C-13, C-14)
are proposals that still need approval from all four team members, and they do
not yet authorize implementation. Nothing here is a shared interface. The oracle
does not persist, install, fence, match production events or mark storage state.
Those belong to Arnold (C-11, C-16) and Antony (C-17). See "D3 discrepancies and
open questions".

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
  cli.py                  stdin/stdout process contract, exit codes, --trace, --evidence
  guards.py               deterministic logical guards from the bound query; reference matcher
  evidence.py             witness atoms, row evidence, canonical key, coverage ref, bundle draft
  compiler.py             exact judgment -> complete evidence draft, expiry, dependencies
  invalidation.py         change model and selective invalidation verdicts with predictions
  templates/__init__.py   the oracle's own v1 template registry
  templates/service_owners.py   owner set for one service
  templates/membership.py       open_high_priority (List) and count_open_high_priority (Count)
  templates/resolvers.py        Issue -> Resolves -> CommitWithAuthor -> Author join
tests/                    unit, adversarial (v1), evidence, membership guard and authorization property (v1), independence tests
```

Data flow: `parse_packets` → `materialize` → per-template candidate selection
→ `visible_facts` → template judgement → `Judgment.wire()`.

List and Count run **one** membership computation. Count is
`{"visible_count": len(rows), "evidence": rows}` of the same rows, so the two
always share status and witnesses. Resolvers keep every authorized alternative
witness for a (commit, author) pair. Visible conflicts (for example an issue
asserted both inside and outside the membership) are reported as
`insufficient_data`, never resolved silently.

Evidence flow (D3): `evaluate_packet` → `Exact.support` (the visible fact
versions behind every witness, internal, never serialized) →
`compile_packet` → `CompiledEvidence{status, evidence_completeness, bundle}` →
`assess(bundle, change)`.

## Evidence and guard schemas (D3, provisional)

`CompiledEvidence` keeps **result status** and **evidence completeness** apart:

| status | evidence_completeness | meaning |
|---|---|---|
| `exact` | `complete` | a draft with every authorized complete witness, dependencies and guards |
| `exact` | `incomplete` | the result is exact, but complete evidence could not be kept (caller limit exceeded). No draft is offered and nothing is truncated |
| `insufficient_data` / `unavailable` | `none` | no exact result, so there is no evidence |

`EvidenceBundleDraft` (`schema_version` `tide-oracle-evidence-v0`):

```
key            C-14 {tenant, principal_id, template_id, template_version, canonical_params,
               valid_mode, fixed_t_or_null, tx_mode, fixed_s_or_null, semantic_mapping_ref,
               key_schema_version}
status         "exact"
payload        the exact wire payload (rows, or visible_count + evidence)
rows[]         {<row fields>, witnesses: [[atom, ...], ...]}   every alternative, in join order
  atom         {fact {tenant, fact_id, version}, relation,
                source {source_id, version, resource_id}, additional_sources [...], resources [...]}
context        the exact result's read/snapshot context (tenant, principal, t, k, policy epoch,
               snapshot label, mapping)
epochs         {committed, compile, last_validated, policy}
coverage_ref   C-05 shape {tenant, query_scope, required_partitions: null, snapshot_id,
               point {valid_at, known_epoch}, completion: "certified"}
expiry         {resolution_valid_at, expires_at | null}
dependencies   {records: [C-10 RecordDependency], sources: [SourceReference]}  union over alternatives
guards[]       C-09 {tenant, relation, key_kind, value | "*"}
size           {accounting_version, encoded_bytes, rows, witnesses, atoms}
```

A draft contains authorization resource ids. It is internal research data
(C-10: "dependency details remain private") and is written only to an explicit
`--evidence` file, never to stdout.

Guards (`tide-oracle-guards-v0`), generated from the bound query and tenant only:

| Template | Guards |
|---|---|
| `service_owners(S)` | `ownership.service_id = S` |
| `open_high_priority(P)`, `count_open_high_priority(P)` | `issue.project_id = P`, `issue.project_id = <unscoped>`, `issue.@time_basis = observed`, `issue.*` |
| `issue_resolvers(I)` | `issue.issue_id = I`, `resolves.issue_id = I`, `commit_with_author.*`, `author.*` |

Selective invalidation (`assess`) gives one of four verdicts:
- `unaffected`
- `still_supported`: some witnesses are removed but every row keeps one. The
  result stays valid but the evidence must be pruned.
- `result_changed`: a row lost its last witness. The predicted payload is given.
- `reevaluate`: no claim can be made.

It reports the fences the change moves (`policy_epoch`, `mapping`, `coverage`)
separately from the verdict. Change kinds: `FactChange(old, new)`, with images
that are a record, `ABSENT` or `UNKNOWN`; `PolicyChange(revoked, granted)`;
`MappingChange`; `CoverageChange`; `ValidTimeAdvance`.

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
counterevidence) to `PATH`. `--evidence=PATH` also compiles every checkpoint
and writes `{id: {status, evidence_completeness, reason, bundle}}` to `PATH`.
Neither option changes stdout.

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

`tests/test_evidence.py` holds the hand-written D3 cases:
- single and alternative witnesses
- shared fact and source dependencies
- revoking an alternative witness, a shared atom or a shared source
- unauthorized and incomplete evidence
- both P-14 interpretations as separate cases (`test_p14_*`; interpretation A is
  read through `builders.p14_interpretation_a`)
- guards, including the A2 reconciliation cases: observed rows in the scope, in
  another project and from an unrelated source, effective rows elsewhere,
  absent or unknown time basis, project moves and unscoped rows
- data, mapping and coverage changes
- temporal invalidation
- determinism

`tests/test_evidence_properties_v1.py` (suite id `tide-oracle-evidence-v1`)
generates 120 seeded worlds per template with 8 random changes each. It checks
every `assess` claim against a fresh evaluation of the changed packet (E1–E5 in
its docstring).

`tests/test_guard_properties_v1.py` (suite id `tide-oracle-membership-guards-v1`)
generates 150 seeded issue worlds per membership template with 10 random issue
changes each. The worlds mix observed and effective rows, rows in other projects,
rows with no project and rows from another source. It checks that the full
guard set is sound, and that the bound guards miss only P-14 counterclaims. It
also checks that each bound guard is the only one to see some result-changing
change. Under P-14 interpretation A, the bound guards alone see every relevant
change (M1–M5 in its docstring).

D4.1 adds two authorization test files. Both use packet v1 policy only (no C-08 v2
field):
- `tests/test_authz_properties_v1.py` (suite id `tide-oracle-authz-v1`): 100
  seeded worlds per template, each with 6 random grants.
  - H1 and H2: removing unreadable facts, or adding hidden conflicting or
    undecidable assertions, never changes the public output.
  - E1–E4: a grant always needs reevaluation, and the answer after it equals a
    fresh evaluation of the readable facts. Grants are not monotone: they can
    reveal rows and witnesses, but also conflicts (`insufficient_data`) and
    integrity failures (`unavailable`). Within one pinned v1 view a grant never
    turns a failure into an exact answer.
- `tests/test_authz_scenarios.py`: hand-labelled cases for C (shared
  dependency), D (one alternative revoked), H (hidden conflicts, by explicit
  deny and by default deny) and J (superseded source versions).

Optional frozen-data checks: point these environment variables at a checkout or
export of `origin/abhishikth-phase-2`:

```powershell
$env:TIDE_RESEARCH_FIXTURES = "<tide-research>\tests\fixtures"   # verifies the 4 fixture SHA-256s against r8-frozen-inputs.json
$env:TIDE_AT01_PACKETS      = "<path>\at01-packets-v1.json"      # the exact stdin the harness sends; must parse to 94 packets
.venv\Scripts\python.exe -m pytest tide-oracle\tests -q -rs
```

With both variables set, `tests/test_at01_labels.py` also compares the oracle's
statuses and rows with the frozen fixtures' own hand labels for all 94
checkpoints. No B0 output is used. With `TIDE_AT01_PACKETS` set,
`tests/test_at01_evidence.py` also compiles evidence for all 94 checkpoints. For
every resource each exact bundle depends on, it checks that the predicted effect
of revoking that resource equals a fresh evaluation.

Write the evidence drafts for the frozen checkpoints to a file:

```powershell
cmd /c "python -I tide-oracle\oracle_main.py --evidence=evidence.json < <path>\at01-packets-v1.json > results.json"
```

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
| P-14 | **Unresolved; kept open by Abhishikth.** Can a visible effective assertion placing a member issue of `P` in another project change List/Count for `P`? Interpretation **A**: no, it is not a membership candidate (B0, and Arnold's A2 test). Interpretation **B**: yes, assertions are grouped by issue id before the project filter, so it is a disagreement and gives `insufficient_data`. The evaluator computes B **provisionally**; it is not a decision. Both are kept as separate regression cases (`test_evidence.py::test_p14_*`, property M5), and the guards cover both. The 94 checkpoints do not tell them apart. Basis and gap: see "P-14 specification basis" below. |
| P-15 | Resolvers check integrity (uncommitted, conflicting or overlapping versions) only for relevant atoms: links of the queried issue, commits named by visible links, authors named by visible commits. |
| P-16 | One `fact_id` used by two different relations is an identity integrity failure and gives `unavailable`. |
| P-17 | Failure precedence: `unavailable` (no policy, read point after head, mismatched mapping scope, integrity failure) dominates `insufficient_data` (incomplete coverage, no mapping, undecidable or contradictory candidate), which dominates `exact`. B0 checks in code order. No frozen checkpoint triggers both classes. |
| P-18 | The exact context carries `mapping: {revision, digest}` only for the membership templates; it is `null` for `service_owners` and `issue_resolvers`. |

### D3 provisional decisions

| ID | Decision |
|---|---|
| G-1 | Guards depend only on `(template, bound parameter, tenant)`, never on rows, witnesses or facts, so an empty result gets the same guards. Key kinds: `ownership.service_id`, `issue.project_id`, `issue.issue_id`, `resolves.issue_id`, and the metadata key kind `issue.@time_basis`; anything else is a relation wildcard. |
| G-2 | All four membership guards are provisional C-09 proposals, not approved contract values. Membership guards are `issue.project_id = P`, `issue.project_id = <unscoped>`, `issue.@time_basis = observed` and `issue.*`. The three bound guards cover rows in the scope, rows with no project, and observed-time rows of any project. An observation makes no effective-time claim, so its project cannot exclude it at `t`, and a visible one gives `insufficient_data` (TIDE §6.1, R2 O-24). The wildcard is kept because P-14 is unresolved: under interpretation B it is the only guard that sees a counterclaim, and under A it is redundant (D3-2, D3-8). |
| G-3 | Reference matching: tenant and relation equality, then a wildcard or typed equality. An absent project equals only `<unscoped>`. `@time_basis` reads the version's time basis. Old and new images are both matched. The parser refuses a version whose time basis is absent, null or not `effective`/`observed`, so such a change can only be an unknown image, which invalidates the relation (or the tenant if the relation is unknown). |
| G-4 | The spellings `<unscoped>` and `@time_basis` follow Arnold's A2 ledger (`phase-2-arnold` 9d3e921). The shared key-kind vocabulary (C-09, O-11) is unpublished. |
| E-1 | Evidence types are oracle-internal (`tide-oracle-evidence-v0`, `tide-oracle-key-v0`). They are not the shared types (TIDE-ADR-03, O-22). |
| E-2 | A witness atom is the fact version, its relation, primary and additional source versions, and every resource that authorized it. Witnesses are in join order, and all alternatives are kept in wire order. |
| E-3 | `compile_epoch` is the view's committed head. `last_validated_epoch` starts there. The resolved known epoch is kept separately (key `fixed_s`, coverage point). |
| E-4 | Key modes are both `fixed`: packet v1 carries resolved points only, so NOW and LATEST cannot be expressed. `template_id` is included as in C-14 (TIDE §6.3's key omits it). |
| E-5 | `coverage_ref.required_partitions` is `null` because packet v1 has no partition identity. A coverage change is therefore tenant-wide. |
| E-6 | `expires_at` is the earliest valid-time start or end after `t` over every effective version in the tenant that matches a guard and is known at `k`, including hidden and denied versions. Observed-time versions carry no valid-time claim and are skipped. `null` means no time bound. |
| E-7 | Evidence limits are caller-supplied, with no default (O-9 numbers are unapproved). Exceeding one never truncates. |
| E-8 | Size is the canonical JSON byte length of the draft only. Index, posting and storage overhead are excluded. |
| E-9 | Predictions are made only for removals: revoking resources, or deleting a version the bundle depends on. Anything else that touches a guard, a dependency or a fence gives `reevaluate`. A policy change always reports the `policy_epoch` fence. |
| E-10 | `Exact.support` carries the witness fact versions internally (a D2 module change). The wire output is unchanged, and the AT01 lane still passes 94/94. |

### P-14 specification basis (unresolved)

Sources are the `tide-research/docs` files at `abhishikth-phase-2` bedaa51,
unchanged at `phase-2-arnold` 9d3e921, plus the TIDE and Master specifications in
`docs/phase 2/`.

| Source | Text | Supports |
|---|---|---|
| `m1-semantic-decisions.md`, "Issue list and count", bullet 2 (M1.3 research contract, accepted for standalone research in M1.4) | "the proposed filter is `kind = ISSUE AND project_id = bound_project AND …`" and "A definite non-match cannot turn the result into `insufficient_data`." | A |
| same section, bullet 3 | "Group candidates by canonical `issue_id` before issuing a membership decision, so contradictory visible assertions can be identified even if one would have been filtered out." | B |
| `m1-exact-evaluator.md`, "Mathematical interpretation", **List and Count** | "Select actual issues in the bound scope", but also "conflicting visible membership assertions whose disagreement affects the answer" yield `insufficient_data`. | A for candidate selection. It does not say whether an assertion outside the scope can be a "conflicting visible membership assertion". |
| TIDE v1.0 §6.2, template table | `open_high_priority`: "Return distinct visible issue IDs whose status and priority satisfy the template’s declared enum sets." | Neither. Silent on assertions in another project. |
| TIDE v1.0 §6.3 | "(tenant, issue, project_id=P) watches all relevant issue changes in project P". | Leans A: it implies relevant changes are in `P`. It is an example, not a membership rule. |
| TIDE v1.0 §10, mandatory counterexamples | "unrelated project update (should not invalidate project-specific guard)". | Leans A. Whether a counterclaim about a member issue is "unrelated" is not stated. |
| Master v2.0 §5.2 | "Conflicts are retained and surfaced rather than silently resolved." | Leans B. It is about the temporal graph, not exact membership. |

**Gap.** No source settles P-14. The one accepted research contract
(`m1-semantic-decisions.md`) supports A in bullet 2 and B in bullet 3. The TIDE and
Master specifications do not address assertions about one issue in two projects.
B0 and Arnold's A2 tests implement A; this is implementation behaviour, not a
specification basis. Recorded for Abhishikth (owner of M1.3 semantics).

### D3 discrepancies and open questions

| ID | Item | Who |
|---|---|---|
| D3-1 | `tide-shared-contracts-proposed-v1.md` says C-09 to C-17 are for "contract review, without authorizing implementation", and asks to "seal the M1 interface approvals and demonstrate AT01 before implementing guarded execution". D3 is therefore an oracle-internal reference and proposal only. Please confirm this is acceptable before anyone adopts it. | All four |
| D3-2 | C-09 and O-11 propose `issue.project_id = P` for List and Count. Three kinds of write can change the answer without matching that key: a row with no project (M1.3-04, M1.3-05), an observed-time row in another project of the same source (see D3-8), and, under P-14, an effective row placing a member issue in another project (`test_c09_narrow_project_guard_alone_misses_a_result_changing_insert`, `test_guard_properties_v1.py`). The first two now have bound guards (G-2). The third cannot be named from the query alone, so the oracle keeps `issue.*`. Options, all pending the P-14 decision: keep the wildcard; allow guards derived from the result rows (`issue.issue_id = I` per member, which C-09 currently forbids); or, if P-14 is settled as interpretation A, drop the wildcard, since the three bound guards then suffice (property M5). | Abhishikth, Arnold |
| D3-3 | C-13 makes the exact B0 result A1's input. These drafts come from the oracle's own judgments, which C-08 independence requires. They are an expected-evidence reference for comparison, not a replacement for production A1. | Abhishikth, Alen |
| D3-4 | The Master §5.1 `EvidenceBundle` has one `epoch` plus `completeness` and `state`. TIDE §6.3 and C-13 separate the epochs. This draft follows C-13 and O-7, holds no `state` (O-8, owned by the store), and reports completeness beside the bundle. | All four |
| D3-5 | C-12 asks expiry to include denied candidates "as needed". Because any policy change moves the policy epoch fence, the property suite cannot tell this from an expiry over authorized versions only. The oracle keeps the conservative rule. Expiry derived from hidden versions must stay internal (O-14). | Antony, Abhishikth |
| D3-6 | The oracle's `FactChange` and `PolicyChange` are not Arnold's `ChangeEvent` (C-11) or Antony's policy transitions (O-23). An adapter is needed before parity runs against production matching. | Arnold, Antony |
| D3-8 | Arnold's A2 finding (`docs/phase2-arnold-m2.md`, 9d3e921) agrees with the oracle's own D2 semantics: an observed-time issue row of the scope's source in another project makes List and Count `insufficient_data` (`test_membership.py::test_observed_assertion_with_another_project_is_still_undecidable`), and `project_id = P` plus `<unscoped>` misses it. The oracle's guard set is Arnold's `sound_guards` plus `issue.*`. Open points: (a) P-14 (unresolved): his `test_effective_counterclaim_for_another_project_does_not_change_membership` follows interpretation A, while the oracle provisionally computes B. Both are kept as regression cases; (b) the time-basis guard has no source qualifier, so it over-matches observations from unrelated sources (precision only); (c) his reference matcher matches an explicit `null` field only against `<unscoped>`, so a null time basis would miss `@time_basis = observed`. His ledger's `NOT NULL CHECK` and this parser both make that unreachable, but C-11 should say an absent or unknown time basis invalidates the relation; (d) his guards carry no tenant field, and his matcher has no wildcard key kind. An adapter is needed (D3-6). | Arnold, Abhishikth |
| D3-7 | Antony's handoff asks for independent expected outputs for: a role grant overridden by a direct deny (packet v1 cannot express roles); a revoked source on an otherwise visible join (covered: shared-source and AT01 revocation tests); and a correction known after the requested epoch (covered: tests where the version is unknown at `k`). | Antony |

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
  covered by the hand-written unit tests and the evidence property suite.
* Evidence reasoning is checked by property tests against fresh evaluation, not
  proven. The argument that removals are monotone (E-9) holds for the oracle's
  current semantics only.
* Expiry is computed for the packet's fixed point. Real NOW and LATEST selectors,
  clock handling and transaction-time reuse are outside packet v1.
* No persistence, atomic install, READY/DIRTY state, event ordering, deduplication
  or crash recovery is modelled (Arnold's A2 and C-16; Antony's A3 and C-17).
