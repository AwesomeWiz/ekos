# Authorization handoff for the integration branch

## Implemented permission publication

The connector entry point is `SyncRunner.sync_permissions(denied_resources, *, expected=None, event_id=None) -> dict | None` in tide-research/tide/connectors/core.py. It delegates to `Maintenance.publish_permission_snapshot(tenant, source, scope, denied, *, expected=None, event_id=None)` in tide/maintenance.py. A scope represents a complete, trusted deny-set observation. This legacy representation cannot express arbitrary user membership or certify provider ACL coverage.

Before the fix, the cursor compared content while the durable change ID also used content. In both recurrence directions, the third state reused the first receipt. The ledger stayed at generation 2 while a separately committed cursor recorded the third observation. A fourth identical delivery then did nothing. A content hash alone cannot distinguish a new transition from a retry.

The new implementation serializes cursor lookup, effective change, increasing tenant policy epoch, commit record, outbox and cursor in one SQLite writer transaction. An ordered observation compares against its immediate predecessor. Its identity binds source, scope, authority lineage, predecessor cursor epoch and new digest. A duplicate ordered observation returns None. A pre-upgrade digest-only cursor requires one complete republication because the old writer could advance it without installing the corresponding state. Quiesce old writers and reconcile every scope before enabling readers after upgrade.

For an asynchronous full refetch use the following internal call sequence. The caller must check provider completeness and identity independently. A stale generation requires discarding the fetched snapshot and starting again. Deliveries without a trustworthy ordering or stable identity must trigger a fresh reconciliation. Never derive authority by applying a partial webhook body.

```python
with ledger.read_view(tenant) as view:
    expected = view.fence()
denied = fetch_complete_authoritative_deny_set()
receipt = runner.sync_permissions(denied, expected=expected, event_id=stable_delivery_id)
```

The event identity binds lineage, source, scope and event ID within the tenant. Reusing it with a different body raises IdempotencyConflict. A genuine retry returns its historical duplicate receipt and leaves the current head unchanged. A new ID with a stale predecessor or foreign tenant/lineage raises LedgerIntegrityError. Distinct explicit IDs denote effective transitions, even with equivalent final deny sets. Provider notifications alone do not establish that contract. Synchronous legacy calls order complete observations by writer admission. They cannot supply causal order for asynchronous observations. For outage/coverage loss, withdraw the local policy via EvidenceResolver.replace_policy(expected_epoch, None). An empty deny set must never represent uncertainty.

## Proposed C-08 packet extension for review

Keep the frozen v1 envelopes and their independent parser. Proposed v2 adds the following required fields to each neutral checkpoint. The harness supplies raw inputs. Only an independent implementation computes expected visibility.

| Field | Proposed type and constraints |
|---|---|
| schema_version | Literal string c08-policy-v2 |
| tenant_id, principal_id | Nonempty opaque UTF-8 strings, from trusted identity binding |
| lineage_id, policy_epoch | Authority identifier and nonnegative integer. Reject booleans, foreign lineage and unexpected epoch |
| action | Literal read for this revision |
| memberships | Unique objects with tenant_id, principal_id, role_id |
| rules | Unique objects with tenant_id, resource_id, subject_kind (user or role), subject_id, action and effect (allow or deny) |
| resource_bindings | Per tenant, immutable fact_id and fact_version. Include required_resource_ids and source_versions, each with source_id, version and required_resource_ids |
| scopes | Each holds source_instance, scope_id, resource_ids, available (boolean), coverage (complete or unknown), observed_at and expires_at (UTC timestamps) |
| authorization_at | Trusted UTC request time, independent of historical query time |

Reject duplicate keys, invalid types, missing bindings, ambiguous overlapping certificates and unrecognized revisions. Keep opaque IDs byte-distinct. Canonical UTF-8 JSON uses sorted object keys, compact separators, ASCII escapes, no nonfinite numbers, sorted unique set arrays and preserved ordered witness paths. Pin a separate schema revision if these choices change. Unknown, unavailable or expired relevant coverage means indeterminate. An applicable deny dominates all applicable grants. Absence of a grant under certified authority means deny. Authorize every fact and source resource before joins or aggregation. A hidden conflicting assertion cannot affect the public result. Alen owns independent parsing and judgments. Ratification and cross-implementation vectors are outstanding.

## Other contract decisions

* **C-06/C-11 proposed event envelope.** Bind tenant_id, source_instance, scope_id, event_id, lineage_id, previous_policy_epoch, policy_epoch, affected_subjects, grant_delta, revoke_delta, membership_delta and coverage_delta. Publish only after full effective resolution. Scope changes and restoration require full resynchronization. Current SQLite outbox contains change_id and policy_epoch; the complete envelope is a proposal.
* **P-17 proposed order.** Validate request and template at binding. Refuse untrusted tenant or principal before reading. Cancellation, exhaustion and deadline forbid dispatch at any stage. Unavailable authority, stale lineage or epoch take precedence over data diagnostics at release. Under a trusted pin, missing snapshot or mapping authority withholds. Missing temporal or partition coverage can produce insufficient_data. Filter inaccessible proofs before deciding visible conflicts. Preserve a single generic public withholding response for sensitive failures. B0, D3 and A3 currently differ on simultaneous failures. Approve differential cases before changing them.
* **P-14 and registry.** Conditional support for Interpretation A. Preserve the differential tests for both interpretations. service_owners requires each ownership and source resource. open_high_priority and count_open_high_priority must share the identical authorized universe. issue_resolvers requires all issue, link, commit, attribution and provenance bindings on each path. The fixed-point fixtures exercise all four. Private source completeness remains uncertified.
* **C-09/C-10/C-12/C-13/C-14/C-15/C-16.** Require production A1 to supply every alternate path, record dependency, negative/frontier guard, mapping, expiry and resource binding. A2 must fence installation and invalidate on old and new images, including empty results and newly matching joins. Durable cache identity includes tenant, principal, scope, template and version, canonical parameters, VT/TT modes and values, mapping, lineage and schema. An epoch change, unknown coverage or clock expiry requires reevaluation until proven safe. A remaining witness alone cannot establish completeness after a grant or revocation. [Existing contract register](../tide-research/docs/team-contracts-v1.md)
* **C-17 current boundary.** Session.acquire binds fixed-point reads and a local resolver pin. Session.run buffers an internal object. Session.seal checks the stored fence inside the SQLite writer section and consults the local pin under its resolver lock. Equal numeric epochs from unrelated publishers cannot authenticate a common history. Use this fixture path only with synchronized, trusted authorities.
* **C-17 proposed durable release.** In one authoritative writer transaction, resolve current membership and certified policy, compare lineage, data, policy, coverage, mapping, snapshot and temporal validity, then insert the immutable canonical payload or its content-addressed reference, digest, tenant, subject, release ID and complete fence. The transaction commit would authorize those exact bytes. On retry, require matching identity and digest. Recovery may read a committed record only under its original lineage. Delayed dispatch needs a fresh check and must withhold after withdrawal. Require durable attempt state and idempotent transport handling for ambiguous sends. Network delivery can occur after commitment and cannot be recalled. Disable streaming until dispatch semantics are approved. Arnold owns the shared transaction and recovery mechanism.
* **Provider and delivery handoff.** Certify identity, effective repository/project and resource permission, inheritance, issue restrictions, complete pagination and freshness before indexing for end-user release. For missing permissions, gaps, credential loss, removal or timeout, withdraw affected coverage before reuse. Map each derivative and locator to its immutable original and every required permission. Reauthorize on every preview, citation, file and byte range. Only a controlled demo is currently wired for product graph/search/chat. No authorized live provider service, production media endpoint or D4 schema was available. [GitHub collaborator permissions](https://docs.github.com/en/rest/collaborators/collaborators) · [Jira permissions](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-permissions/)
