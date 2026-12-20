# A1-M0 r2 · decision requests by owner

From Alen. Full text: `07-a1-production-interface-proposal-r2.md`. Section numbers below refer to r2.

**Nothing has been decided yet.** All 30 rows are UNRESOLVED. The recommendations are Alen's proposals, not contracts.

**How to reply.** For each row, write **approve**, or **amend** with one case that shows the difference. A row is decided only when every named owner has replied.

**What stays fixed meanwhile.** Installation stays disabled. All four provisional C-09 guards stay in place. P-14 stays open.

**Priority.**
1. The A1-M1 gate: K-1, A-1, A-2, A-3, A-4, A-10, N-1 and N-2.
2. Then the A2 interface questions.
3. Then later milestones.

## Abhishikth

| Priority | ID | Request | Also owned by | Gates |
|---|---|---|---|---|
| 1 | K-1, K-1a, K-1h | One C-14 key and codec shared by A1 and A3; where it lives; ratification (§5.4) | All four | A1-M1 |
| 1 | A-1 | The closure boundary supersedes the TIDE §8.1 pseudocode (§2) | All four | A1-M1 |
| 1 | A-2 | Key field set, decided under K-1 (§5.4 C2) | Antony | A1-M1 |
| 1 | A-3, K-1e | Encoding: ASCII escapes or literal UTF-8. Should `validate_identifier` refuse surrogate code points? (§5.2, §5.4 point 3) | — | A1-M1 |
| 1 | A-4, K-1f | Instants as a string with `Z` or as integer microseconds; selector typing | Antony (K-1f) | A1-M1 |
| 1 | A-10, K-1g | Schema tag and version strings | — | A1-M1 |
| 1 | K-1b | Which evaluation restriction goes in the key: certificate scopes, resource universe, or both | Antony (lead) | A1-M1 |
| 1 | K-1c | Whether the mapping scope goes in the key | Antony | A1-M1 |
| 2 | R-1 | Metadata storage (§6.2) | Arnold | Installation |
| 2 | R-5 | Coverage certificates; Q-C1 to Q-C5 (§9.7, §15.1) | Arnold | A1-M4, Installation |
| 3 | A-5 | Payload shape, and A3's `result["native"]` (§6.1) | Antony | A1-M3 |
| 3 | A-6, A-7 | Ordering; atom role names | — | A1-M3 |
| 3 | A-8 | Refusal categories (§8) | Antony | A1-M2 |
| 3 | N-3 | Home of `required_resources` | Antony | A1-M3 |
| 3 | A-11 | Memory bound | Arnold | A1-M5 |
| 3 | A-9, J-1, J-2, J-3 | All-four rows (below) | All four | — |
| — | P-14 | Your position is not on record. P-14 is not an A1 row, but J-2 and Q-C5 wait on it | All four | Guard narrowing |

## Arnold

| Priority | ID | Request | Also owned by | Gates |
|---|---|---|---|---|
| 1 | N-1 | Authority lineage on the pin. Q-L1: one per ledger or per tenant. Q-L2: who mints it, and its rotation triggers. Q-L3: when 0006 and 0007 reach the integration branch (§15.2) | Antony | A1-M1 |
| 1 | K-1d | Whether the ACL publisher and upstream lineage go in the key, or the policy lineage subsumes them | Antony | A1-M1 |
| 1 | K-1, K-1a, K-1h | Shared key, where it lives, ratification | All four | A1-M1 |
| 1 | A-1 | The A1 boundary | All four | A1-M1 |
| 2 | R-2 | Compare `canonical_key` on install and evict. Still open at `d04d7e8`; Q-E1 (§5.3, §15.3) | — | Installation |
| 2 | S-1 | Source dependency representation; Q-S1 to Q-S4 (§9.3, §15.3) | Antony | A1-M4, Installation |
| 2 | R-5 | `coverage_ref.required_partitions`; Q-C1 to Q-C5 (§15.1) | Abhishikth | A1-M4, Installation |
| 2 | R-6 | Key schema and compiler revision in the install fence; Q-E3 | — | Installation |
| 2 | R-1 | Metadata storage (§6.2) | Abhishikth | Installation |
| 3 | R-3, R-4 | Witness slot meaning; `compile_epoch` | — | A1-M3 |
| 3 | R-8 | VT certification. Implemented on your branch, not approved | — | A1-M6 |
| 3 | R-9 | Wildcard vocabulary | — | A1-M4 |
| 3 | R-7 | Byte accounting | — | A4 work |
| 3 | A-11 | Memory bound | Abhishikth | A1-M5 |
| 3 | A-9, J-1, J-2, J-3 | All-four rows (below) | All four | — |

## Antony

| Priority | ID | Request | Also owned by | Gates |
|---|---|---|---|---|
| 1 | K-1, K-1a, K-1h | Converge `a3-fixed-1` and `a1-key-v0` into one key (§5.4) | All four | A1-M1 |
| 1 | A-1 | The A1 boundary | All four | A1-M1 |
| 1 | A-2 | Key field set, decided under K-1 | Abhishikth | A1-M1 |
| 1 | N-2, K-1b | `resource_universe` against your certificate `scopes`: which restricts B0's evaluation | Abhishikth (K-1b) | A1-M1 |
| 1 | K-1c | Mapping scope in the key (your `MappingIdentity` has no scope) | Abhishikth | A1-M1 |
| 1 | K-1d | ACL publisher and upstream lineage in the key | Arnold | A1-M1 |
| 1 | K-1f | Instant and selector representation | Abhishikth | A1-M1 |
| 1 | N-1 | Authority lineage; Q-L1 to Q-L3 | Arnold | A1-M1 |
| 2 | S-1 | Source dependency representation (C-13) | Arnold | A1-M4, Installation |
| 2 | J-1 | Confirm that r2's J-1 and A1-M7 wording matches your gate list (§12.3, §14) | All four | A1-M7 |
| 3 | A-5 | Payload shape: should A1 carry `result["native"]`, or should A3 read the §6.1 payload? (§6.1) | Abhishikth | A1-M3 |
| 3 | A-8 | Refusal categories | Abhishikth | A1-M2 |
| 3 | N-3, N-4, N-5 | `required_resources` home; recheck is consistency only; public handling of refusals | Abhishikth (N-3) | A1-M3, Installation |
| 3 | A-9, J-2, J-3 | All-four rows (below) | All four | — |

## All four

| ID | Request | Gates |
|---|---|---|
| K-1, K-1a, K-1h | One shared key; where it lives; ratification | A1-M1 |
| A-1 | The A1 boundary | A1-M1 |
| A-9 | Structural membership check. It does not resolve P-14 | A1-M3 |
| J-1 | Joint replay criteria, including Antony's gates | A1-M7 |
| J-2 | Keep all four guards, including `issue.*`, until P-14 is decided and completeness is shown (§9.8) | — |
| J-3 | Installation stays disabled until the §11 conditions are met | Installation |
| P-14 | Interpretation A or B. This is not an A1 row and is not decided by r2 | Guard narrowing |
