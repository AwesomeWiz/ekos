# A1-M0 changelog, r1 to r2

r2 is a revised proposal for team review. It is not approved, and no owner has recorded a decision on any row. r1 (`01-a1-production-interface-proposal-r1.md`) is unchanged.

| | File | SHA-256 |
|---|---|---|
| r1 | `01-a1-production-interface-proposal-r1.md` | `82170d8ae8d96b2c7fe391ed542871a135916716b32c96eb9ad1e35520e363c1` |
| r2 | `07-a1-production-interface-proposal-r2.md` | see `MANIFEST-r2.sha256` |

Evidence read for r2:
* `phase-2-arnold` at `d04d7e877dc3354a6d8da2bc3d94cd3ac21c90dc`
* `antony-phase-2` at `cc75c5ceefce29170761b698ed3e03836128a3e5`
* `abhishikth-phase-2` at `bedaa516ccafba82da81fdf4261acfa72d186566` (unchanged since 12 December)
* `phase-2-integration` at `6fbac888da671e3535b29e716212ff568d08255a`
* Alen's independent rerun of the 6,400-state differential

## The eight amendments

| # | Change | Sections |
|---|---|---|
| 1 | **Shared C-14 key.** A field-by-field comparison of `a1-key-v0` and Antony's `a3-fixed-1`, analysis, convergence proposal C1–C7 (selects neither), and new decision K-1 with sub-questions K-1a to K-1h | §5.1, §5.2, §5.4 |
| 2 | **Authority lineage.** Migration 0007 and `CertifiedPin.lineage` exist on topic branches. N-1 now asks about scope (per ledger or per tenant), who mints the lineage and its rotation triggers | §3.3, §15.2 |
| 3 | **C-09 evidence.** The reproduced differential: D3 and D4.3 on original code give 6,260 agreements and 140 P-14 splits; D4.3 on closure code gives 6,312 and 88; 0 other disagreements. E3 targeted guards had 4 misses; full and witness-scoped had 0. The cross-project counterclaim is explained, the M6 row and §9.4 cite it, conditions for narrowing guards are stated, and limitations are disclosed. P-14 is not resolved | §9.4, §9.7, §9.8 |
| 4 | **Coverage.** The migration 0006 interface (VT certificates, source instance, scope, generation, watermark, move frontier, `coverage_dependencies`). R-5 and R-8 updated. NOW and LATEST stay refused until a trusted next-change bound exists | §3.2, §9.5, §9.7, §15.1 |
| 5 | **Source dependencies.** New decision S-1, with questions Q-S1 to Q-S4 | §9.3, §15.3 |
| 6 | **Evidence identity.** R-2 re-verified as still open at `d04d7e8` and `cc75c5c`. Questions Q-E1 to Q-E3 | §5.3, §15.3 |
| 7 | **Joint replay.** Antony's gates merged into J-1 and A1-M7: install, hit, revoke, alternate witness, new grant, absent partner, insertion, expiry, overflow and rejudge at seal | §12.3, §14 |
| 8 | **Windows checkout.** Test baselines are stated for an LF checkout. Fixtures, the hash test and `.gitattributes` are unchanged; the `-text` proposal stays separate (file 04) | §14 |

## Other changes

* **Status.** The title and status line say "revision r2", "revised proposal for team review". There is a new evidence-inputs table, and it states that topic-branch code is evidence, not contract.
* **§1.** Three new source rows: Arnold's closure, Antony's report and `guarded.py`, and the reproduction.
* **§6.1 (A-5).** A3's `assess_candidate` expects `result["native"]`. A-5 adds **Antony** as an approving owner.
* **§6.2 (R-1).** Maps the A2 fields that already exist (`lineage_id`, `expires_at`, `coverage`).
* **§10.** Notes that Arnold's reference-compatibility test uses the oracle's D3 compiler as a shape check only, and that production A1 does not reuse it.
* **§11.** Installation conditions now include K-1, S-1 and R-5. Installation stays disabled.
* **§12, restructured into four parts:**
  * §12.1 owner-approved decisions: none;
  * §12.2 proposed amendments;
  * §12.3 unresolved decisions: 30 rows, all UNRESOLVED, with an "r2" column;
  * §12.4 implementation blockers.
* **New rows S-1 and K-1.** The register grows from 28 to 30 rows.
* **A-1 owners** normalised to "All four". r1 had "Abhishikth, all four" in §12 and "All four" in §13; the set of people is the same.
* **§13.** The A1-M1 gate adds K-1. A-2, A-3, A-4, A-10 and N-2 are marked "under K-1".
* **§14.** A1-M4 adds the §9.8 counterclaim states as new, separately versioned regression cases.
* **§15 (new).** A2 interfaces on topic branches, and the questions for Arnold, Antony and Arnold together.

## Unchanged

* The `compile()` signature and refusal categories.
* `installable = False`, so installation stays disabled.
* All four provisional C-09 guards, including `issue.*`.
* P-14 and P-17: still open.
* The independent oracle and the frozen AT01 fixtures.
* `.gitattributes`, the shared contracts and every repository file.
* The acceptance criteria in file 06 are unchanged. Read AC-1's baseline with the LF note in r2 §14.
