# FI-3 decision requests

Use the pins in README.md. TR means tide-research. Paths qualified by a letter refer to Git objects on that revision. Return a decision, the smallest reviewed patch where required, and named passing and rejecting cases. These requests have not been sent externally.

## Arnold

1. **Q-C1.** Supply the source-qualified ledger change against P. D TR/tide/coverage_registry.py is a reference only. Carry tenant, immutable instance, relation, native partition, frontier, valid and observed time, mapping revision and lineage from registration through TR/tide/maintenance.py, store.py, snapshot reads, dependency installation and invalidation. Handle withdrawal and gaps as incomplete. Provide a migration for old ambiguous rows with conservative refusal. Require tests/test_coverage_registry.py::test_foreign_coverage_must_not_prove_empty to pass without xfail, two unscoped partitions, replacement and a racing installation. Blocks cross-source completeness and verified negatives.
2. **C-02.** With Abhishikth agree the namespace shared by D TR/tide/source_identity.py and P backend/knowledge/source_identity.py. Qualify fact and version keys, foreign references and indexes, or reject a conflicting source before any closure. Supply migration and replay, same-instance move, rename, transfer and duplicate-native-ID evidence. TR/tests/test_fi2_identity.py must preserve the first open fact. Blocks multi-instance writes. Keep both P 0006 files when preparing 0008. Specify how old NULL observed_since rows fail closed and how legacy D-only installations are handled.
3. **S-1 / R-6.** Own native reconstruction, compiler and schema revision comparison at install, reuse and release in TR/tide/guarded.py and maintenance.py. Agree the authoritative fact versus reverse-index representation with Antony. Prove complete alternatives, negative dependencies, missing-index rebuild or refusal, rotation mid-flight and restart. Retain P release.py. Isolate any required now() addition. Blocks guarded installation. Physical document locator completeness can follow GitHub.

## Antony

1. **N-1 and genuine GitHub authority.** In T TR/tide/certified_acl.py and controlled_acl_sync.py specify expected_authority and publication_predecessor, ordering, expiry and the stale publisher response with Arnold. Resolve automatic rotation versus explicit replacement and recertification. Supply a trusted issuer for one delegated recipient and the complete current native inventory with revision and projection bindings. T backend/services/provider_acl_pilot.py singleton checks cannot certify descendants. Demonstrate competing publishers, unchanged ACL bytes under new authority, old claim refusal, expiry and withdrawal. Blocks genuine V3.
2. **Transitive authorization and C-17.** Supply the trusted contributor manifest for backend/services/certified_projection.py::require_projection and the issuer boundary consumed by TR/intelligence/eligible_snapshot.py and backend/services/knowledge_chat.py. Include every contributing resource for rows, edges, derived values and citations. Agree native witnesses with Arnold. Use P TR/tide/release.py seal(binding) and claim(recipient), retaining _bound in the transaction. Require immutable response and recipient through acknowledgement and recovery. Show denied nested contributor, stale revision, revocation during computation and before claim, wrong recipient, double claim and restart across all response paths. Blocks release of genuine results. A claim cannot recall sent bytes or guarantee atomic external ACL changes.

## Alen

1. **Independent review.** Confirm who owns production A1 with the team before assigning implementation. A TR/docs/a1-m0-r2-review/07-a1-production-interface-proposal-r2.md, 09-decision-requests-r2.md and 06-a1-m1-acceptance-criteria.md remain proposals. D TR/docs/m3-a1-m0-ownership-and-contracts-arnold.md suggests reassignment. Supply independent K-1 byte vectors and separate expected outcomes for cross-source, lineage, witness and refusal cases. Keep O unchanged. Require AC-1 through AC-11 evidence before production A1. Fresh controlled GitHub preparation can continue independently.
2. **Slack handover only.** Identify approved workspace, channel scope, read permissions, thread visibility, retention, watermark guarantees and secure configuration location. Provide scoped live pagination, revocation and retry evidence when authorized. No tokens in handover. No duplicate client work. Only Slack depends on this.

## Joint sign-off

Record APPROVE or AMEND with distinguishing vectors against D TR/docs/m3-m4-decision-package-arnold.md, A r2 and P TR/docs/shared-contract-closure.md. Abhishikth owns application wiring and denial tests after approval.

- K-1 / C-14 needs canonical bytes, typed parameters, Unicode rejection, time selectors, mapping, schema, template, scope, publisher and durable lineages. Separate mutable validation fences. Test equal index with unequal key bytes.
- P-14 needs project cardinality and migration decisions for observed and unscoped rows. Keep all four C-09 guards, including old and new images, absent matches and deletes.
- P-17 needs public refusal precedence and migration. Combine multiple failures and compare denial with absence for count, citation and status leakage.
- S-1, N-1, R-6, Q-C1, C-02 and C-17 need the evidence above. Unresolved semantics cannot enter a release. Continue disposable tests, single-source inventory validation and fixture-only UI work independently.
