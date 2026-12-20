# Complete decision register · A1-M0 r1

Extracted verbatim from §12 and §13 of `01-a1-production-interface-proposal-r1.md`. Every row is a recommendation by Alen awaiting owner approval. No row is decided.

## 12. Decision register

**How to read this register.**
* **Recommendation** is Alen's proposal. Alen has endorsed it for submission, but it is **not** a team decision or an approved contract.
* **Owner decision** stays `Awaiting` until the named owners reply **approve** or **amend**. For an amendment, give one distinguishing case.
* Only a recorded owner decision changes the contract. As of r1, **no row is decided**.
* "Gates" marks a row that must be decided before the named milestone can start (§13).

| ID | Approving owners | Question | Recommendation (Alen, not approved) | Owner decision | Gates |
|---|---|---|---|---|---|
| A-1 | Abhishikth, all four | Does the closure boundary supersede the TIDE §8.1 pseudocode, so that A1 neither reads, transacts nor installs? | Yes (§2) | Awaiting | A1-M1 |
| A-2 | Abhishikth, Antony | Key fields: C-14 or the closure set? | Closure set (§5.1): C-14 plus `resource_universe`, mapping digest, data lineage and authority lineage | Awaiting | A1-M1 |
| A-3 | Abhishikth | Canonical encoding and invalid strings | ASCII-escaped canonical JSON for every identity and digest byte sequence; any surrogate code point, lone or paired, refused with `invalid_input`, because paired ones would collide with characters above U+FFFF (§5.2). Competing reading: literal UTF-8, as in `store_codec.canonical`. Separate question: should `validate_identifier` reject non-scalar code points? | Awaiting | A1-M1 |
| A-4 | Abhishikth | Instant format | Six-digit microseconds, `Z` suffix | Awaiting | A1-M1 |
| A-5 | Abhishikth | Payload shape | §6.1. Count uses `rows` plus `visible_count` (B0 calls the rows `evidence`) | Awaiting | A1-M3 |
| A-6 | Abhishikth | Ordering | Rows by `row_id` code point; proofs by canonical encoding | Awaiting | A1-M3 |
| A-7 | Abhishikth | Atom role names | Relation names, in B0 resolver order | Awaiting | A1-M3 |
| A-8 | Abhishikth, Antony | Refusal categories and their status | §8. All internal. P-17 public ordering unaffected | Awaiting | A1-M2 |
| A-9 | All four (P-14 owners) | Should A1 assert that membership atoms are effective assertions in P? | Yes, as a structural check. It **does not resolve P-14** (§9.1): it accepts and rejects the same inputs under interpretation A and B, and P-14 and both regressions stay open | Awaiting | A1-M3 |
| A-10 | Abhishikth | Compiler revision and schema version strings | `a1-key-v0`, `a1-codec-v0`, `a1-evidence-metadata-v0`, `a1-accounting-v0`; compiler revision `a1/<semver>` (§6.2) | Awaiting | A1-M1 |
| A-11 | Abhishikth, Arnold | Memory bound | Proxy limits in process; peak memory measured in the benchmark | Awaiting | A1-M5 |
| R-1 | Arnold, Abhishikth | Where `EvidenceMetadata` is stored | One metadata column plus its digest, verified on read. Reuse also checks lineage, compiler revision and expiry. Separate tables only if measurements require them | Awaiting | Installation |
| R-2 | Arnold | `install` and `evict` delete by a truncated `evidence_id` without comparing keys | Compare the stored `canonical_key` inside the writer transaction. A mismatch writes nothing (C-14) | Awaiting | Installation |
| R-3 | Arnold | Meaning of `(row_id, witness_id)` in witness slots | §4.1 | Awaiting | A1-M3 |
| R-4 | Arnold | `compile_epoch` | `fence.data_epoch`, as A2 tests use, rather than the view head | Awaiting | A1-M3 |
| R-5 | Arnold, Abhishikth | Coverage certificates for the reader's universe | §9.7: certify every category the reader returns and B0 uses (including M3–M5 and the R1 fallback gap); source-instance-qualified partitions; `coverage_ref` exposed by the view | Awaiting | A1-M4, Installation |
| R-6 | Arnold | Fence scope | Add key schema and compiler revision to the install fence (C-16) | Awaiting | Installation |
| R-7 | Arnold | Byte accounting | Measure actual retained bytes, including indexes, instead of the 64-byte posting estimate | Awaiting | A4 work |
| R-8 | Arnold | Valid-time certification | Certificates carry a valid-time interval covering `t` for effective categories (§9.7). NOW and LATEST stay refused until it exists | Awaiting | A1-M6 (NOW/LATEST) |
| R-9 | Arnold | Wildcard vocabulary | `key_kind` `*` with `key_value` `*` for relation wildcards, as in `test_closure_controls.py` | Awaiting | A1-M4 |
| N-1 | Antony, Arnold | Durable authority lineage on the pin | A lineage minted by the policy publisher, stored with the policy epoch in one writer transaction, rotated on restore and on any non-continuous publication. Competing reading: reuse the ledger lineage. Without it A1 refuses | Awaiting | A1-M1 (key field) |
| N-2 | Antony | Definition of `resource_universe` | The trusted task scope passed to the pinned evaluation, or `null` when principal-wide | Awaiting | A1-M1 (key field) |
| N-3 | Antony, Abhishikth | Home of `required_resources` | Shared model types, so that A1 does not import A3 internals | Awaiting | A1-M3 |
| N-4 | Antony | Is A1's recheck a consistency check only? | Yes. Release authorization stays at the A3 seal | Awaiting | A1-M3 |
| N-5 | Antony | Public handling of refusals | Fresh certified fallback or a generic withheld response; never expose the refusal detail | Awaiting | Installation |
| J-1 | All four | Joint replay criteria | The closure sequence, judged independently at the actual sealed point. Hits, fresh fallbacks, withholds, failed installs and mismatches are recorded separately | Awaiting | A1-M7 |
| J-2 | All four | Membership guards | Keep all four provisional guards, including `issue.*`. The three-key alternative stays experimental | Awaiting (guards retained meanwhile) | — |
| J-3 | All four | Enabling installation | Only after the §11 conditions are met | Awaiting (installation disabled meanwhile) | Installation |

## 13. Milestone gate for A1-M1

A1-M1 (canonical key, codec and digest) does **not** start until the relevant owners have recorded a decision on every row marked "A1-M1" in §12:

| Row | What it fixes | Approving owners |
|---|---|---|
| A-1 | The A1 boundary | All four |
| A-2 | Key fields | Abhishikth, Antony |
| A-3 | Encoding and surrogate handling | Abhishikth |
| A-4 | Instant format | Abhishikth |
| A-10 | Schema and codec version names | Abhishikth |
| N-1 | Authority lineage, a key field | Antony, Arnold |
| N-2 | `resource_universe`, a key field | Antony |

If an owner amends a row, this proposal is revised first, and A1-M1 follows the amended text. Later milestones are gated by the rows marked against them. Installation remains disabled until J-3 is decided, and all four provisional C-09 guards remain in force throughout.
