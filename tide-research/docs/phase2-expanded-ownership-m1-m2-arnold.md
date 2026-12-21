# Phase 2 expanded ownership: M1 handover audit and M2 controlled document extraction

**Author:** Arnold. **Date:** 2026-12-21. **Branch:** `feature/arnold-document-extraction`, from `phase-2-arnold`
at 551eeb3. The branch is isolated: nothing is merged into `main` or `phase-2-integration`.

**Status:** M1 and M2 are complete and stopped for review. M3 to M7 have not started. Production A1 (M5) waits
for explicit authorization.

**Required reviews.** Arnold now owns both the compiler and the oracle, so both of the following are needed:
- a correctness review by Abhishikth;
- a security review by Antony.

No approval of Alen's is implied anywhere here.

## 1. Verified baselines

All refs were fetched from `origin` on 2026-12-21.

| Ref | Commit | Content |
|---|---|---|
| `phase-2-arnold` | 551eeb3 | WS1–WS5 complete; CI green |
| `antony-phase-2` | 5b84924 | `document_access` (controlled delivery, C-17 seal), schema validator |
| `feature/alen-independent-tide-oracle` | 74378ff | independent oracle through D4.3 (policy transition verification) |
| `feature/alen-production-a1` | 32b7b68 | A1-M0 r2 review package (docs only, 11 files) |
| `phase-2-integration` | 6fbac88 | team integration line |
| `feature/abhishikth-canonical-source-identity` | 5db9798 | `github-source-v1` |
| `feature/abhishikth-durable-fresh-integration` | e491d98 | |
| `feature/abhishikth-live-model-intelligence` | 517d182 | |
| `feature/abhishikth-unified-adaptive-intelligence` | 8e13698 | adaptive intelligence, qualified retrieval; R5 contracts identical to this branch |
| `alen-phase-2` | 01c79be | docs and specs, 2026-12-10 |
| `feature/connectors-alen`, `feature/github-connector-alen` | 31cb0bd, b9e288c | earlier connector work, 2026-09 |

## 2. Inventory of Alen's work

| Workstream | State found | Consequence |
|---|---|---|
| Independent oracle | Complete through D4.3 at 74378ff. It runs as stage 2 of `verify_team.py` (3,241 tests). | Maintain only. No change was made in M1/M2. |
| A1-M0 contract | r2 package published (32b7b68). Owner decisions by Arnold are in `a1-m0-r2-decisions-arnold.md`. | M3: consolidate the decisions, then cut r3. |
| Production A1 | Not started. No code on any published ref. | M5. Gated on explicit authorization. |
| Document pilot | **Not on any published ref.** Antony's readiness report also records it as absent. | Inaccessible. M2 is built fresh. This is not a competing implementation, because none exists to compete with. |
| `multimodal_reasoning/` | Present, but authored by Abhishikth (8a69f14), not Alen | Not part of the handover |

If Alen's unpublished pilot appears later, it should be compared against `document-evidence-v1` and reconciled.
It should not be run in parallel.

## 3. Remaining requirements

- **M3: A1-M0 closure.** The open items are the five unresolved contracts in `a1-m0-r2-decisions-arnold.md`:
  - Q-C1 partition identity;
  - N-1 trigger 3;
  - R-1 and R-6 schema;
  - K-1 field set;
  - P-14.

  The rows previously owned by Alen also need reassignment: A-2…A-10, K-1b/c/e/f/g and N-2…N-5. Arnold cannot
  approve them as Alen.
- **M4: temporal and registry completion.** Q-C1 needs Abhishikth's registry partition definitions.
- **M5: production A1.** Only after M3 closes and explicit authorization is given.
- **M6: differential and independent acceptance.** Oracle changes, if any, must be recorded separately and
  justified.
- **M7: integration** into `phase-2-integration`, with approval.
- **Document extraction follow-ups.** These depend on reviews:
  - Locator kinds in `document_access`;
  - preview and citation authorization;
  - canonical key binding;
  - OCR and visual understanding, which are explicitly out of scope until requested.

## 4. Dependency and milestone plan

```
M1 audit ──► M2 extraction + interface ──► [review: Abhishikth correctness, Antony security]
                                   │
                                   ├──► Abhishikth multimodal integration (R5 projection)
                                   └──► Antony: Locator kinds, preview/citation authorization
M3 A1-M0 closure (needs row reassignment) ──► M4 temporal/registry (needs Q-C1 partitions)
                                          └──► [explicit authorization] ──► M5 production A1
M5 ──► M6 differential/independent acceptance ──► M7 integration (approval)
```

## 5. Extraction architecture

| Module | Role |
|---|---|
| `document_extraction/model.py` | typed interface, deterministic identities, regions |
| `document_extraction/pdf.py` | pdfplumber/pdfminer extractor, limits, per-page failure isolation |
| `document_extraction/store.py` | SQLite: immutable revisions and blobs (triggers forbid updates), extractions, failures, items; lifecycle; deny-by-default reads |
| `document_extraction/adapters.py` | projections to `document_access.Locator` fields and to R5 `Artifact` fields |

The interface specification, with a serialized example for every evidence kind, is
`docs/document-evidence-interface-v1.md`.

**Dependencies.** These are optional and pinned in `requirements-extraction.txt`:
- pdfplumber 0.11.4
- pdfminer.six 20231228
- pillow 13.0.0
- pypdfium2 5.15.2
- reportlab 4.2.5 (tests only)

Tests skip when the dependencies are absent. CI now installs them. Test PDFs are generated at test time, so no
binaries are committed.

## 6. Stable multimodal evidence interface

See `docs/document-evidence-interface-v1.md`. It covers every field the brief requires:
- document, revision and locator identity;
- content type (`kind`), page and region coordinates;
- extracted content;
- parent and derivative provenance;
- extractor version and identity;
- authorization binding;
- projection version;
- lifecycle state.

It is separate from the A1 evidence bundle contract.

## 7. Measured controlled acceptance

To reproduce: run `python tests/document_corpus.py` for the metrics, and
`python -m pytest tests/test_document_extraction.py` for the 30 acceptance tests.

**Corpus.** A three-page PDF of 4,657 bytes, sha256 `25a470bb…3d1dbf`. Every test passes.

| Requirement | Result |
|---|---|
| Multi-page | 3/3 pages, status `complete`; 34 items (3 pages, 4 text blocks, 2 tables, 21 cells, 3 images, 1 drawing region) |
| Table and cell accuracy | 21/21 cells exact; both tables exact, including one empty cell; cell boxes match the ruled grid to the centipoint |
| Text blocks | 4/4 exact; 0 blocks leak table text |
| Embedded images | 3/3 extracted. The JPEG is byte-identical to the embedded file. The Flate RGB and gray images decode to exact pixels after lossless PNG re-encoding, which is flagged. 0 images are interpreted. |
| Drawing region | 1 region (2 rects, 3 lines); table rules excluded; `interpretation: null` |
| Scanned page | 0 text blocks claimed, 1 image |
| Locator stability | Two independent stores give identical records. Re-ingestion creates no revision; reprocessing creates no extraction. |
| Extractor change | Same revision, new extraction id, disjoint locators |
| Revision replacement | Sequence 2 becomes current and the old revision is refused (`stale_revision`). An old locator on the new revision is refused. A → B → A gives sequence 3, flagged as a duplicate. |
| Withdrawal | Item, listing, original and current-revision reads are all refused; re-ingestion is refused |
| Malformed | Three inputs (non-PDF, empty, broken structure) give `failed`/`unreadable`, with bytes preserved. Truncation at three points never raises. |
| Encrypted | `failed`/`encrypted`, with no items |
| Partial extraction | A page limit and an image-size limit give `partial`, listing `page_limit` and `image_too_large` (facts kept, no bytes). An item cap gives `partial`/`item_limit`. |
| Unauthorized | A parent refusal refuses everything with one uniform message. A derivative refusal filters only those items. |
| Cross-tenant and cross-source | `not_found` even with an authorizer that allows everything. Duplicate detection never crosses tenants. |
| Parent revocation | Takes effect at the next read (the authorizer is called on every read) and is restored on re-grant |
| Authorizer errors | An exception, `1`, `"yes"` or `None` each deny access |
| Provenance mismatch | A tampered item content or blob is refused (`provenance_mismatch`). A listing fails closed. |
| Delivery mapping | 24/24 text and cell locators pass Antony's actual `Locator.validate` (antony-phase-2 at 5b84924), checked outside the repository |
| R5 projection | Table becomes an R5 `Table`; JPEG becomes `ImageInput` PNG (32×24); text becomes `str`; pages and drawings are refused |

## 8. Authorization and lifecycle assessment

**Meets the brief within the extraction store:**
- parent permissions;
- derivative authorization;
- tenant and source-instance isolation;
- revocation propagation (no caching);
- withdrawal and replacement;
- stale revision rejection;
- provenance verification;
- no existence oracle.

**Not yet decided. These are Antony's items:**
- page and region delivery for kinds other than text;
- preview and citation authorization;
- who publishes the certificate queries and resources for extraction locators.

Until those are decided, no bytes, text, tables or images leave through a production path. The store is not a
delivery endpoint, and `document_access.document` together with C-17 remain the only delivery boundary.

Public production evidence delivery is **not** enabled.

## 9. Regression evidence

| Suite | Result |
|---|---|
| Default suite (Windows working tree) | 389 passed, 5 skipped. The previous 359 plus 30 new tests. |
| `verify_team.py` stage 1: strict AT01, all five lanes (LF export of 819272f) | 393 passed, 1 skipped (Neo4j driver not installed) |
| `verify_team.py` stage 2: independent oracle (LF export) | 3,241 passed |
| Protected paths | `tide/`, `tide-oracle/` and `tests/fixtures/` are unchanged since 551eeb3. The frozen AT01 fixtures, historical artifacts and four C-09 guards are untouched. |

The ledger code did not change, so the 6,400-state differential and the precision results recorded at 551eeb3
still apply.

## 10. File inventory

**Commit 819272f (code):**
- `.github/workflows/tide.yml` (+1 line, installs the extraction requirements)
- `tide-research/document_extraction/{__init__,model,pdf,store,adapters}.py`
- `tide-research/requirements-extraction.txt`
- `tide-research/tests/document_corpus.py`
- `tide-research/tests/test_document_extraction.py`

**Docs commit:**
- `tide-research/docs/document-evidence-interface-v1.md`
- `tide-research/docs/phase2-expanded-ownership-m1-m2-arnold.md`

There are no binaries, databases or secrets.

## 11. Remaining blockers

1. Correctness review of M2 and of the interface by Abhishikth.
2. Security review of M2 by Antony, plus his Locator-kind and preview/citation decisions.
3. Canonical key binding for documents (Abhishikth). See interface §8.
4. Reassignment of Alen's A1-M0 rows before M3 can close.
5. Explicit authorization before M5 (production A1).
6. Alen's unpublished document pilot cannot be inspected. A reconciliation is needed if it appears.

## 12. GO/NO-GO for Abhishikth's multimodal integration

**GO** for integration against `document-evidence-v1` in development and pilot, through `r5_projection`, on
these conditions:
- the extraction store's authorizer is wired to the certified ACL, not to a permissive stub;
- items stay `Trust.PROVISIONAL`;
- no visual or diagram interpretation is attached to `image` or `drawing_region` items.

**NO-GO** for production evidence delivery. It remains gated on Antony's security review and the Locator-kind
extension.
