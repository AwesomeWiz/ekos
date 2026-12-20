# Decisions required before A1-M1

A1-M1 builds only the canonical key, codec and digest. It does not start until each row below has a recorded **approve** or **amend** from the named owners. Recommendations are Alen's proposals and are not approved. Section numbers refer to `01-a1-production-interface-proposal-r1.md`.

| Row | Decision needed | Recommendation (not approved) | Abhishikth | Arnold | Antony |
|---|---|---|---|---|---|
| A-1 | A1 is a pure function: no reads, no transactions, no install. The closure boundary supersedes the TIDE §8.1 pseudocode | Yes (§2) | ✔ | ✔ | ✔ |
| A-2 | Canonical key fields | Closure set: C-14 plus `resource_universe`, mapping digest, `data_lineage` and `authority_lineage` (§5.1) | ✔ | | ✔ |
| A-3 | Canonical encoding and invalid strings | ASCII-escaped canonical JSON; refuse every surrogate code point, lone or paired (§5.2) | ✔ | | |
| A-4 | Instant format | UTC, `YYYY-MM-DDTHH:MM:SS.ffffffZ`; naive datetimes rejected | ✔ | | |
| A-10 | Version names | `a1-key-v0`, `a1-codec-v0`, `a1-evidence-metadata-v0`, `a1-accounting-v0`; compiler revision `a1/<semver>` | ✔ | | |
| N-1 | **Form** of the authority lineage carried in the key | A non-empty opaque string minted by the policy publisher, persisted with `policy_epoch` and rotated on restore. A1-M1 needs only the agreed form; delivery of a real publisher is not required to start | | ✔ | ✔ |
| N-2 | Definition of `resource_universe` | The trusted task scope given to the pinned evaluation, or `null` when the request covers everything the principal can read; encoded as a sorted unique array | | | ✔ |

**Per owner:**
- **Abhishikth:** A-1, A-2, A-3, A-4, A-10. Also a non-blocking question under A-3: should `validate_identifier` itself reject surrogate code points?
- **Arnold:** A-1 and N-1.
- **Antony:** A-1, A-2, N-1 and N-2.

**If an owner amends a row,** the proposal is revised first. The acceptance criteria in `06-a1-m1-acceptance-criteria.md` are then updated to match before any code is written.

**Not needed for A1-M1, but required later** (see `02-decision-register-r1.md`):
- A-5 to A-9, R-3, R-4, N-3 and N-4 before A1-M2 and A1-M3.
- R-5 and R-9 before A1-M4.
- A-11 before A1-M5.
- R-8 before NOW and LATEST support.
- J-1 before A1-M7.
- R-1, R-2, R-6, N-5 and J-3 before installation could ever be enabled.

**Unchanged throughout:** installation remains disabled, and all four provisional C-09 membership guards, including `issue.*`, remain in force (J-2).
