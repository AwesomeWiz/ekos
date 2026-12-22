# Alen → Arnold handover audit (read-only)

**Author:** Arnold. **Date:** 2026-12-22. **For:** Alen, Abhishikth and Antony.

**Scope.**
- This is Priority 1 to 4 of Alen's handover instructions.
- It is read-only. Nothing was installed, downloaded, committed or pushed, and no environment, `.gitignore`
  or branch was changed.
- Remote refs were fetched on 2026-12-22.

**Status vocabulary.**
- *Verified* means re-run or re-checked during this audit.
- *Claimed* means stated in the handover but not checkable from GitHub or this machine.

## 1. Remote branch and commit inventory

| Workstream | Branch | Handover reference | Actual HEAD (2026-12-22) | Note |
|---|---|---|---|---|
| Oracle | `feature/alen-independent-tide-oracle` | 74378ff | **74378ff** | matches |
| Production A1 | `feature/alen-production-a1` | 32b7b68 | **32b7b68** | matches; docs only |
| Canonical source identity | `feature/abhishikth-canonical-source-identity` | 5db9798 | **5db9798** | matches |
| Arnold A2 | `phase-2-arnold` | 241cc71 | **551eeb3** | 241cc71 is an ancestor; four newer commits (WS1–WS5) |
| Integration | `phase-2-integration` | — | **6fbac88** (2026-12-15) | |
| Arnold document extraction | `feature/arnold-document-extraction` | — | **b53dda8** | see §2.3 |
| Antony A3 | `antony-phase-2` | — | **c9b6117** (2026-12-22) | adds C-17 compatibility review docs |
| Abhishikth | `…-unified-adaptive-intelligence` | — | **8e13698** | R5 multimodal contracts |

**Oracle tree.** The `tide-oracle/` tree is byte-identical (tree `1167969`) on five branches: the oracle
branch, `phase-2-integration`, `phase-2-arnold`, `antony-phase-2` and Abhishikth's unified branch.

## 2. Workstream A: M1 document pilot and multimodal

### 2.1 What GitHub holds

Every remote branch was searched for the following, by path and by content:
- the paths `tide/document_pilot/`, `tide/compiler.py`, `test_a1_compiler.py`, `m1-9-*` and `m195c_*`;
- the strings PaddleOCR, PyMuPDF, `LocalModelManifest`, `offline_execution_guaranteed` and "M1.9".

**Result: none of them exist on any published branch.** There are no stashes or extra worktrees holding them
on this machine either.

### 2.2 M1 milestone status

| Milestone | Implemented | Tests | Status from GitHub |
|---|---|---|---|
| M1.0 – M1.8 (models, normalization, revisions, locators, lineage, authorization, citations, previews, PyMuPDF extraction) | claimed | claimed | **not verifiable**: code and reports unpublished |
| M1.9.1 – M1.9.4 (assets, OCR pilot, PaddleOCR adapter, evaluation harness) | claimed | claimed (mocked) | **not verifiable** |
| M1.9.5A – B (model provisioning controls, manifest integrity) | claimed | claimed | **not verifiable** |
| M1.9.5C (Windows CPU environment) | claimed | claimed (44 focused) | **pending final acceptance**; see §3 |

None of these milestones can be classed as real-runtime verified, real-inference verified or
performance-qualified. By Alen's own account, no real OCR inference has run yet.

### 2.3 Overlap that needs a decision

Under the earlier expanded-ownership brief, Arnold published `document_extraction/` on
`feature/arnold-document-extraction`.

**Why it was built.** That audit had found no document pilot on GitHub. Antony's readiness report also
recorded it as absent.

**What it contains:**
- pdfplumber-based extraction;
- immutable revisions, locators, tables and cells, images, drawing regions;
- deny-by-default reads;
- the `document-evidence-v1` interface;
- 30 tests.

**The overlap.** It overlaps M1.0–M1.8. Alen's instructions require continuing his work, not running a
competing implementation. **The team needs to choose one of these options** once Alen's code is published:
1. Adopt `document_pilot` as the base and fold in only what M1 lacks, such as exact table cells, tenant-scoped
   persistence and the delivery and R5 adapters. Then retire `document_extraction`.
2. Keep `document_extraction` as the extraction layer and move Alen's M1.4–M1.9 lineage, citation, preview and
   OCR work onto it.

Either way, one implementation survives.

**Licensing.** PyMuPDF is licensed AGPL-3.0, or commercially. pdfplumber and pdfminer.six are MIT. This should
be part of the choice.

## 3. M1.9.5C acceptance audit

**Where the environment is.** It exists only on Alen's laptop. On this machine there is:
- no `.venv-ocr` anywhere under the user profile;
- no Python 3.11 (only 3.13);
- no wheel cache;
- no paddle, paddlex, paddleocr, cv2 or fitz importable.

The M1.9.5C report itself is not on GitHub.

| # | Check | Result | Reason |
|---|---|---|---|
| 1 | Python interpreter version and path | NOT VERIFIED | environment on Alen's laptop only |
| 2 | PaddleOCR 3.8.0 | NOT VERIFIED | as above |
| 3 | PaddleX 3.8.0 | NOT VERIFIED | as above |
| 4 | PaddlePaddle 3.2.2 CPU | NOT VERIFIED | as above |
| 5 | NumPy version | NOT VERIFIED | as above |
| 6 | OpenCV contrib 4.10.0.84 | NOT VERIFIED | as above |
| 7 | PyYAML version | NOT VERIFIED | as above |
| 8 | PaddlePaddle import | NOT VERIFIED | as above |
| 9 | PaddleX import | NOT VERIFIED | as above |
| 10 | PaddleOCR import | NOT VERIFIED | as above |
| 11 | CPU tensor operation | NOT VERIFIED | as above |
| 12 | OpenCV PNG round-trip | NOT VERIFIED | as above |
| 13 | `pip check` | NOT VERIFIED | as above |
| 14 | 72 wheel hashes | NOT VERIFIED | no wheels and no lock file published (`m195c_lock.py` is unpublished) |
| 15 | original EKOS environments unchanged | NOT VERIFIED | Alen's machine. This audit changed none of Arnold's environments. |
| 16 | 44 focused tests | NOT VERIFIED | tests unpublished |
| 17 | full `tide-research/tests` | NOT VERIFIED for Alen's tree | The published tree is verified: 389 passed and 5 skipped by default; strict `verify_team.py` gives 393 passed and 1 skipped, plus oracle 3,241. That tree contains no `document_pilot`. |
| 18 | Git whitespace | VERIFIED (published branches only) | `git diff --check` finds 0 issues on both of Alen's branches. His local changes were not checked. |
| 19 | whitespace in untracked files | NOT VERIFIED | files are local to Alen |
| 20 | accuracy of the M1.9.5C report | NOT VERIFIED | report unpublished |

**Verdict.** M1.9.5C stays **PENDING FINAL ACCEPTANCE**. No item failed. Items 1–17, 19 and 20 need either the
environment or the published files.

## 4. Local-only files and missing GitHub deliverables

**Needed from Alen's laptop, on a new branch.** A suggested name is `feature/alen-m1-document-pilot`. It should
not overwrite any existing branch.
- `tide-research/tide/document_pilot/` (all of M1.0–M1.9.5B) and its tests
- the M1 milestone reports under `tide-research/docs/`
- `tide-research/docs/m1-9-5c-paddleocr-windows-cpu-environment.md`
- `m195c_lock.py`, `m195c_runtime_check.py`, and the wheel lock or manifest, i.e. the 72 filenames with their
  SHA-256 hashes, as text
- `tide-research/tide/compiler.py` and `tide-research/tests/test_a1_compiler.py`, possibly on
  `feature/alen-production-a1`

**Must not be committed:**
- `.venv-ocr/`
- the downloaded wheel directory
- model files
- caches

Pushing these files only needs `git` on Alen's laptop, not a coding agent.

## 5. A1 compiler status

`feature/alen-production-a1` at 32b7b68 contains only the r2 review package, 11 files. The `MANIFEST-r2.sha256`
check passes for all 10 files it lists, and there are 0 whitespace issues.

The package README states that "no production code exists". So the A1 compiler is not implemented on GitHub.
The handover describes a compiler with `installable=False`, but its files are local-only.

- **Status:** implemented on Alen's laptop as claimed; on GitHub, not implemented, not tested and not approved.
- **Gate:** production A1 remains gated, and installation is disabled.

## 6. A1-M0 decisions

There are 30 top-level rows (A-1…A-11, R-1…R-9, N-1…N-5, J-1…J-3, S-1, K-1), plus K-1a…K-1h. They are all
**unresolved** in the r2 package.

Arnold recorded his own owner positions in `docs/a1-m0-r2-decisions-arnold.md` (551eeb3):
- approve: A-1, K-1, K-1a, R-1, R-2, R-3, R-7, R-9, A-9, A-11, J-1, J-2 and J-3;
- conditional: K-1h;
- amend: K-1d, N-1, R-4, R-5, R-6, R-8 and S-1.

These are one owner's positions. A row closes only when **all** its named owners agree. No row is closed yet.

**Still open after Arnold's reply:**
- Q-C1 partition identity (Abhishikth)
- N-1 trigger 3 (Arnold and Antony)
- the R-1 metadata column and R-6 reuse check
- the K-1 field set (Abhishikth and Antony)
- P-14 (all four owners)

**Alen's rows.** Rows Alen was to respond on as an owner cannot be answered by Arnold on his behalf. They wait
for Alen or for an explicit reassignment by the team.

## 7. TIDE oracle status

The suite was re-run at 74378ff on an LF export, using the 94 frozen AT01 packets regenerated from the frozen
fixtures. **Both historical results reproduce:**
- without opt-ins: **3,235 passed, 6 skipped**;
- with opt-ins: **3,241 passed**.

**Independence.** The oracle tree is identical across the integration lines. No production imports were
added, and nothing was changed.

## 8. Outstanding C-09 and P-14 issues

**C-09.** All four provisional guard families remain in force, and nothing narrowed them:
- `project_id=P`
- `project_id=<unscoped>`
- `@time_basis=observed`
- `issue.*`

Resolver wildcard behaviour remains as it was.

**P-14.** Interpretation A versus B is unresolved. The D4.3 closure experiment (6,312 agreements, 88 P-14
splits) does not decide it.

## 9. A2 and A3 integration dependencies

**A2** (`phase-2-arnold` at 551eeb3) has implemented:
- R-2 (key equality);
- R-4 (`compile_epoch`);
- R-8 (VT certificates);
- S-1 (source dependencies);
- the closed-mapping digest.

These are what A1 must target, not the 241cc71 state.

**A3** (`antony-phase-2` at c9b6117):
- C-17 sealing and `document_access` are the only delivery boundary.
- M1.5–M1.7 authorization, citation and preview remain provisional until they are mapped onto A3. The same
  applies to `document_extraction`.

**Identity.** Canonical source identity (5db9798) is resource and projection identity. It is not document
revision identity, which is the SHA-256 of the raw bytes and must stay separate.

## 10. Repository health

This was inspected on Arnold's checkout, read-only.

**The checkout:**
- 0 tracked modifications;
- 0 untracked files that are not ignored;
- 496 tracked files;
- no nested repositories;
- one worktree.

**Likely cause of Alen's VS Code warning.**
- `.gitignore` ignores `.venv/` only.
- `git check-ignore --no-index` confirms that **`.venv-ocr/` is not ignored**, and neither are `m195c_*.py`
  files at the root.
- A PaddlePaddle, PaddleX and OpenCV environment contains tens of thousands of files. All of them would show
  as untracked changes, which matches "too many active changes".

**Suggested fix, not applied:**
- add `.venv-*/` (or `.venv-ocr/`) to `.gitignore`;
- keep wheels and models outside the repository.

To confirm, Alen can run `git status --porcelain | wc -l` on his laptop.

## 11. Recommended next task

1. **Alen pushes** the local-only files in §4 to a new branch.
2. **Arnold re-runs the M1.9.5C audit** against them. Hardware checks 1–15 can then be done in one of two ways:
   - Alen runs `m195c_runtime_check.py` and shares the output;
   - or Arnold provisions a matching environment from the published lock, which needs authorization.
3. **The team decides** the document-pilot versus `document_extraction` reconciliation (§2.3).
4. **M1.9.5D** (model downloads and real inference) starts only after M1.9.5C is accepted and explicitly
   authorized.

## 12. Files and branches needed to continue

**Branches:**
- `feature/alen-independent-tide-oracle` (74378ff)
- `feature/alen-production-a1` (32b7b68)
- `phase-2-arnold` (551eeb3)
- `feature/arnold-document-extraction` (b53dda8)
- `antony-phase-2` (c9b6117)
- `feature/abhishikth-canonical-source-identity` (5db9798)
- `phase-2-integration` (6fbac88)
- the new M1 branch from Alen

**Files:** everything listed in §4, plus Alen's `.venv-ocr` package list, exported with
`pip freeze --all > m195c-freeze.txt`.
