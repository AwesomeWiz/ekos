# M1.5 · Architecture approval register

**Research approval recorded. Team and production approval pending.** The M1.4 brief explicitly accepted Abhishikth’s eight M1.3 directions for the four standalone templates with synthetic mappings. That approval covers the research semantics, including canonical issue/source scope, open/high classification, unknown coverage, history and reopening, attributed resolution, resolver joins and fact/source authorization. R2 records Alen’s proposer decisions. The refreshed refs supply no new approval record. [M1.4 decision record](m1-semantic-decisions.md#m14-implementation-record) · [Full r2 review](tide-architecture-review-r2.md)

`All four` means Abhishikth, Arnold, Alen and Antony, as required for incompatible shared type or query changes. Source owners separately approve live identities, mappings and event semantics. `M1` denotes a dependency for full M1/AT01, even where a research version already works. `M2` indicates a gate for later guarded execution, with numbers or deployment choices deferred. `Later` denotes wider publication or integration gates. [Proposed shared contracts](tide-shared-contracts-proposed-v1.md)

## Umbrella ADRs

| Decision | Resolution and required amendment | Responsible owner | Approvers | Recorded status | Gate |
| --- | --- | --- | --- | --- | --- |
| TIDE-ADR-01 · B0 vs oracle | Adopt separate B0 and independent oracle. Add a neutral interchange and independent parser/ACL review. | Abhishikth for B0, Alen for oracle | Abhishikth and Alen, with Antony’s ACL review | Research B0 exists. Independent oracle and team adoption pending. | M1 |
| TIDE-ADR-02 · Placement | Retain standalone `tide-research/`. Record the frozen baseline and future release manifest separately. | Abhishikth for package, Antony for integration, Alen for benchmark | All four | Existing research layout, team release/reference decision pending | M1 shared package/adapter adoption, later release tag |
| TIDE-ADR-03 · Evidence types | Abhishikth owns shared semantics. Alen proposes evidence/guard fields, Arnold owns physical storage, and Antony owns public output. Version one boundary. | Abhishikth | All four for shared schema | Standalone records exist. Shared wire and bundle contracts pending. | M1 for fresh schema, M2 for bundles |
| TIDE-ADR-04 · Generate vs persist | Alen emits logical dependencies/guards, Arnold matches and installs atomically, Antony seals release. Explicit unit of work and version fence. | Alen for generation, Arnold for storage, Antony for release | Arnold and Alen on storage boundary, Antony on release, Abhishikth on shared schema/admission | Proposed only | M2, with fresh release rules required in M1 |
| TIDE-ADR-05 · Relations and enums | Adopt the four-template research registry, independently configured oracle fixtures and reviewed native production mappings. | Abhishikth | All four for shared semantics, source owners for native mapping | Research semantics approved by Abhishikth. Team/production sign-offs pending. | M1 |

## OPEN decision register

| ID | Resolution and required amendment | Owner | Required sign-off | Actual status | Gate |
| --- | --- | --- | --- | --- | --- |
| O-1 | Publish the ownership, issue and four-atom resolver registry including tenant/source IDs and join keys. Require verified native mappings. | Abhishikth, Arnold for storage | All four for shared use, source owners | M1.4 research implemented, production pending | M1 |
| O-2 | Pin native status/priority profile revisions and digest. Keep `OPEN` and `HIGH`/`CRITICAL` research membership. | Abhishikth and Arnold | Abhishikth, Arnold, source owners. Alen reviews fixtures. | Synthetic mappings approved for research, production mappings pending | M1 |
| O-3 | Bind each fact and immutable source version to tenant-qualified read resources. Authors and composite provenance require all grants. | Antony with Abhishikth | Antony, Abhishikth, Arnold for persisted mapping | Research behavior tested, production resource binding pending | M1 |
| O-4 | Preserve v1 for four named templates. Record template identity and version in comparisons and future keys. | Abhishikth | All four for incompatible registry changes | Implemented in research, shared adoption pending | M1 interface adoption |
| O-5 | Keep distinct commit/primary-author pairs with full witnesses. Sign source authority separately. | Abhishikth | All four for the shared result contract, source owners for attribution | Research semantics approved and implemented, production pending | M1 |
| O-6 | Preserve the exact set of visible competing ownership assertions. Any product conflict annotation uses only authorized evidence. | Abhishikth and Antony | Abhishikth and Antony, all four if exact semantics change | Exact set implemented, product annotation pending | M1 if consumed by fresh API, later UI mapping otherwise |
| O-7 | Separate compile, validation, data/policy and coverage metadata in the evidence envelope and persistence. | Alen proposes, Abhishikth owns schema | All four | Proposed only | M2 |
| O-8 | Propose durable `READY`/`DIRTY` with independent eligibility checks. | Alen and Arnold | All four | Proposed only | M2 |
| O-9 | Separate execution, response and retained storage budgets. Bypass oversized evidence, fail exact computation safely on exhaustion. Measure before choosing values. | Alen and Abhishikth | Alen, Abhishikth, Arnold for ceilings, Antony for leak/tenant controls | Recommendation prepared, numeric limits and runtime behavior unapproved | M2 for storage, later runtime tuning before product exposure |
| O-10 | Use B0 as no-cache, then compare bounded admit-on-eligible and LRU at equal documented limits. | Abhishikth | Abhishikth and Alen, Arnold/Antony review limits | Proposed experiment design only | M2 |
| O-11 | Register conservative typed key kinds and wildcard join coverage including empty results. | Alen | Alen, Arnold, Abhishikth and Antony for scope | Proposed only | M2 |
| O-12 | Match old/new images with exact or wildcard rules. Distinguish explicitly absent from unknown and escalate unknown. | Arnold | Arnold and Alen with type and tenant review | Proposed only | M2 |
| O-13 | Store owns physical units of work. A1 receives a read view without implicit nesting. A3 owns release orchestration. | Arnold and Antony | Arnold and Antony, Alen reviews compile participation | Proposed transaction contract, implementation and tests pending | M1 for consistent read/pin, M2 for install |
| O-14 | Use conservative valid-time expiry windows and bypass on uncertain bounds. Keep expiry metadata internal. | Alen | All four | Proposed only | M2 |
| O-15 | Preserve research statuses with a versioned sanitized outward translation. Keep exact absence, insufficient data and unavailable distinct. | Antony and Abhishikth | Antony and Abhishikth. Alen reviews oracle parity. | Core outcomes implemented. Public codec pending. | M1 for differential shape, later public API mapping |
| O-16 | Index every complete authorized witness atom and separately route source/coverage/mapping changes. | Alen and Arnold | Alen and Arnold, Antony for provenance visibility | Proposed only | M2 |
| O-17 | Use versioned neutral hand labels and replay checkpoints. Alen’s parser and oracle stay independent of B0. | Alen proposes. Abhishikth owns harness. | Alen and Abhishikth, Arnold and Antony review events and ACL | Harness format proposed and synthetic lane run. No independent oracle agreement yet. | M1 |
| O-18 | Record immutable TIDE release reference and dependency/data/mapping hashes. | Abhishikth and Antony | All four | Proposed only | Later release/benchmark publication |
| O-19 | Use tested `8bf84f9` and record code-identical Phase 1 parent `3273f1d`. Agree formal reference separately. | All four | All four | Source parity verified. No tag approval recorded. | Later release/benchmark publication |
| O-20 | Retain `docs/phase 2/` and designate one canonical editable format before migration. | Alen proposes | All four | Existing location observed, relocation pending | Later documentation migration |
| O-21 | Compare the view fence and replace bundle, witnesses and both indexes atomically. Test crash and stale writer. | Arnold | Arnold and Alen, Antony for release fence, Abhishikth for schema | Proposed install port only | M2 |
| O-22 | Publish compatible versions over current types and a fixture/wire boundary. Maintain one owner and independent oracle imports. | Abhishikth | All four | Research Python types exist. Shared wire/version adoption pending. | M1 for fresh inputs/outputs, M2 for deferred types |
| O-23 | Tenant-scoped subject and committed role/resource policy. Deny precedence, policy lineage, revalidation at release. Principal-scoped reuse for v0.1. | Antony | Antony, Arnold for epoch persistence, Abhishikth for interfaces, Alen reviews parity | Review recommendation prepared. No live policy approval or adapter recorded. | M1 policy and dispatch, later cross-principal study |
| O-24 | Publish observed vs effective basis in the shared adapter/fixture codec and require abstention when needed. | Abhishikth and Arnold | Abhishikth and Arnold, all four for incompatible type changes | Research discriminator implemented, ledger/replay translation pending | M1 |

The eight M1.3 decisions remain accepted for standalone research with the M1.4 conditions. Production follow-through is mapped below. The underlying decision register records the responsible owners and approvals for each research decision. [M1.3 decisions](m1-semantic-decisions.md#decision-register) · [Budget, role and transaction recommendations](m1-5-transaction-and-policy.md)

| Research decisions | Production follow-through |
| --- | --- |
| M1.3-01 | O-1, O-3, O-4 |
| M1.3-02, M1.3-03 | O-2 |
| M1.3-04 | O-15, O-17, O-23 |
| M1.3-05 | O-13, O-14, O-24 |
| M1.3-06, M1.3-07 | O-1, O-5 |
| M1.3-08 | O-3, O-13, O-23 |
