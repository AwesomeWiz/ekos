# EKOS A1-M0 review package — r1 history and r2 current proposal

For Abhishikth, Arnold and Antony. From Alen.

## Current review proposal: r2 (not an approved contract)

A1-M0 r2 is the current proposal for owner review. It is not an approved contract, shared interface, or implementation authorization. All 30 top-level decision rows remain **UNRESOLVED**; K-1 contains sub-decisions K-1a through K-1h. Please review the owner-specific requests in `09-decision-requests-r2.md` and respond approve or amend as instructed there.

**Purpose of r2.** Resolve the A1/A3 canonical-key and codec convergence question as one reviewable proposal; make the A1 boundary, evidence and evaluation constraints precise; and record unresolved A2 integration questions so owners can decide them before implementation gates.

**What changed from r1.** r2 adds the shared C-14 key/codec convergence proposal K-1 and sub-decisions, updates the decision register from 28 to 30 rows, expands joint replay and guard-completeness requirements, and adds A2 topic-branch interface questions on coverage certificates, authority lineage, source dependencies and evidence identity. See `08-changelog-r1-to-r2.md` for the full changelog. The r1 proposal and its supporting review documents are retained unchanged.

**Owner review priorities** (full assignments are in `09-decision-requests-r2.md`):
- **Abhishikth:** Priority 1 — K-1 and key fields/codec (A-1 through A-4, A-10, K-1a–K-1h, N-2); Priority 2 — R-1 and R-5; Priority 3 — payload/proof/refusal/resource/memory questions and joint rows.
- **Arnold:** Priority 1 — N-1, K-1/K-1d and A-1; Priority 2 — R-1/R-2/R-5/R-6/S-1; Priority 3 — witness/epoch/valid-time/wildcard/accounting/memory and joint rows.
- **Antony:** Priority 1 — K-1, A-1/A-2, N-1/N-2, K-1b/K-1c/K-1d/K-1f; Priority 2 — S-1 and J-1; Priority 3 — payload/refusal/resource/recheck and joint rows.
- **All four:** K-1/K-1a/K-1h, A-1, A-9, J-1, J-2 and J-3; P-14 remains a separate unresolved position as noted in the request document.

**All 30 unresolved top-level rows:** A-1, A-2, A-3, A-4, A-5, A-6, A-7, A-8, A-9, A-10, A-11; R-1, R-2, R-3, R-4, R-5, R-6, R-7, R-8, R-9; N-1, N-2, N-3, N-4, N-5; J-1, J-2, J-3; S-1; K-1. K-1's component decisions K-1a–K-1h are also unresolved.

**Production gate.** Production A1 implementation remains gated. A1-M1 cannot start until the required owner decisions and integration prerequisite are recorded. Installation remains disabled until the §11 conditions and J-3 are satisfied. All four provisional C-09 guards, including `issue.*`, remain in force; no guard narrowing is authorized by this proposal.

## Package inventory

| File | Content |
|---|---|
| `01-a1-production-interface-proposal-r1.md` | Historical r1 proposal; preserved byte-identically |
| `02-decision-register-r1.md` | r1 decision register (28 rows) |
| `03-decision-requests-detail-r1.md` | Detailed prioritized r1 owner requests |
| `04-windows-eol-proposal.md` | Separate Windows line-ending proposal |
| `05-decisions-before-a1-m1.md` | Decisions required before A1-M1 |
| `06-a1-m1-acceptance-criteria.md` | A1-M1 acceptance criteria |
| `07-a1-production-interface-proposal-r2.md` | Current r2 proposal; technical wording retained unchanged |
| `08-changelog-r1-to-r2.md` | r1-to-r2 changelog |
| `09-decision-requests-r2.md` | Owner-specific review requests and priorities |
| `MANIFEST-r2.sha256` | SHA-256 manifest for this review package |

## Historical README (original r1 README, retained)
# A1-M0 review package · production A1 evidence compiler

For: Abhishikth, Arnold and Antony. From: Alen.
Base: `phase-2-integration` at `6fbac888da671e3535b29e716212ff568d08255a`.
Working branch: `feature/alen-production-a1`. It is local and unpublished, and holds one untracked file: the proposal.

**Status.** A1-M0 revision r1 is approved by Alen **as a proposal for team review**. Nothing in this package is an approved shared contract. Every recommendation awaits the named owners' **approve** or **amend**.

**Unchanged throughout:**
- No production code exists.
- A1-M1 has not started.
- Installation is disabled.
- All four provisional C-09 membership guards, including `issue.*`, remain in force.
- The independent TIDE oracle, the frozen AT01 fixtures and every shared file are unchanged.

| File | Content |
|---|---|
| `01-a1-production-interface-proposal-r1.md` | The revised A1-M0 proposal: the `compile()` interface, canonical key and encoding, evidence and metadata schema, refusals, completeness, authorization, dependencies, guards, expiry, limits, reader certification requirements, register and A1-M1 gate. Byte-identical to `tide-research/docs/a1-production-interface-proposal.md` |
| `02-decision-register-r1.md` | The complete register (28 rows) and the A1-M1 gate, extracted verbatim from §§12–13 of the proposal |
| `03-decision-requests-detail-r1.md` | The seven prioritized requests (A-2, A-3, N-1, R-1, R-2, R-5/R-8, A-9). Each gives the current proposal, competing reading, affected interface, consequence without a decision, and recommendation |
| `04-windows-eol-proposal.md` | A separate proposal for the Windows line-ending failure on the frozen AT01 fixtures, kept apart from the A1 decisions |
| `05-decisions-before-a1-m1.md` | The concise list of decisions each owner must record before A1-M1 |
| `06-a1-m1-acceptance-criteria.md` | The exact A1-M1 acceptance criteria that apply once those decisions are recorded |
| `MANIFEST.sha256` | SHA-256 of every file above |

**How to respond.** Reply per row ID with **approve** or **amend**. For an amendment, give one case that distinguishes your version. Amended rows are folded into a revised proposal and revised criteria before A1-M1 begins.
