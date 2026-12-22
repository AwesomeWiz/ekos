# Proposal: primitive-level derivative resources for `document-geometry-v1`

**Summary**
- **For review by:** Antony, as owner of authorization contracts. Author: Arnold. Date: 2026-12-22.
- **Status:** proposal. **Nothing is wired.** `DocumentStore` does not persist or serve geometry, and no
  authorization contract or authorizer was changed.
- **Decision needed:** which resource scheme geometry reads should use, before any geometry is exposed.

## 1. What exists today (`document-evidence-v1`, `store.py`)

- **Authorizer:** `(tenant, source_instance, resource) -> exactly True` to allow. Any other return value, or an
  exception, denies.
- **Parent resource:** `document:<quoted source_instance>:<quoted document_id>` (`DocumentRef.parent_resource`).
- **Derivative resource:** `<parent_resource>#<loc id>`.
- **Order of checks on every read:**
  1. Document and revision state: `not_found`, `withdrawn` and `stale_revision` all fail closed.
  2. **Parent** authorized: otherwise `parent_unauthorized`.
  3. **Derivative** authorized: otherwise `derivative_unauthorized`.
  4. Provenance: blob, derivative and extractor-identity digests must match, otherwise `provenance_mismatch`.
- **Identity:** the revision identity is v1's `rev-` id. The canonical document identity remains with Abhishikth.

## 2. Requirements a geometry read must meet

- **R1 Both grants:** the parent **and** a derivative grant are both required, and deny is the default.
- **R2 Same document identity:** geometry uses the same `DocumentRef` and the same `rev-` revision id as v1. No
  new document, revision or canonical identity.
- **R3 Same state checks:** withdrawn and superseded revisions fail closed before authorization, exactly as in v1.
- **R4 Provenance:** the read recomputes the digest of the stored geometry record and the extractor identity
  digest. A mismatch denies.
- **R5 Distinct names:** a geometry resource name can never equal a v1 resource name, and contains one `#`.
- **R6 No leakage through group data:** a group lists member primitive ids. A read must not reveal ids or
  geometry the caller cannot read.

## 3. Options

| | Derivative resource checked | Grant vocabulary | Granularity | Effect on Antony's contracts |
|---|---|---|---|---|
| **A** | `<parent>#<prm id>` / `<parent>#<gtx id>` | new resource kinds | per primitive | new kinds; authorizers must understand `prm-`/`gtx-` |
| **B** | `<parent>#<gex id>` | one new kind | whole geometry extraction of a revision | one new kind; all-or-nothing per revision |
| **C** | the **v1 locator** of the primitive's group: `<parent>#<loc id of DRAWING_REGION or TABLE>`; for text, the v1 `TEXT_BLOCK` locator | **existing** v1 resources | same as v1 regions | **none**: reuses existing grants |

**Recommendation: C, with A as an optional later refinement.**
- **Why C:** it introduces no new resource kinds, so the existing authorizers and grants apply unchanged. A
  caller who may read a v1 drawing region may read the primitives inside it, and nothing more.
- **Mapping is mechanical:** every primitive carries the v1 structural path of its group, and `v1_locator` turns
  that into the exact v1 locator. Tests verify this against real v1 output.
- **Gap that must fail closed:** a text box inside a table has `v1_path = null`. Under C such a box must be
  **denied** until a table mapping is added; it must not fall back to allowed.
- **Where A fits:** only if finer-than-region grants are ever needed. Its names are already collision-free
  (§4).

### Security implications of each option

| Option | Benefit | Risk | Mitigation required |
|---|---|---|---|
| **A** per-primitive resource | Least privilege at the finest grain; grants are explicit per primitive. | New production resource kinds. Authorizers that do not understand `prm-`/`gtx-` must deny, never treat them as unknown-allow. Many grants per document; policy sprawl. Ids change with every extractor version, so grants go stale. | Version-aware grant migration. Explicit deny for unknown kinds. |
| **B** per-extraction resource | Simple: one grant per revision's geometry. | Coarse: a single grant reveals all geometry of the revision, including regions whose v1 evidence the caller cannot read. That is a confidentiality regression compared with v1. A new resource kind. | Only acceptable if geometry is never more sensitive than the whole document. |
| **C** v1 locator of the group or text block | No new resource kinds. Geometry is exactly as readable as the v1 evidence it lies in, so v1 grants carry over without widening. | Coupling to v1 grouping: if v1 clustering changes, the region a primitive maps to changes. A primitive or text box without a v1 mapping must not become readable. | Deny when no mapping exists. Pin the v1 extraction id used for the mapping. Filter group member lists. |

**None of the options inherits authorization from the parent alone.** In every option, a parent grant is
necessary but never sufficient: a separate derivative check must also return exactly `True`. Under C, that
derivative check is an explicit check of an existing v1 derivative resource. It is not an implicit inheritance,
and a missing mapping denies.

**Decision status:** pending Antony's explicit review. No option is implemented, no resource type has been added,
and geometry is not exposed through `DocumentStore`.

## 4. Compatibility verified (tests)

`tests/test_geometry_qualification.py::test_proposed_geometry_resources_cannot_collide_with_v1_resources`
checks the following on the qualification corpus:
- **Disjoint names:** the proposed `<parent>#<gex|prm|gtx id>` names are unique and disjoint from every v1
  derivative resource. The namespaces are `gex-`/`prm-`/`gtx-` against `loc-`.
- **Well formed:** each name contains exactly one `#` and starts with the v1 parent resource.

`test_groups_and_text_paths_match_v1_evidence_exactly` and `test_page_identity_links_to_the_v1_page_locator`
check that the C mapping yields the exact v1 locators for groups, text blocks and pages.

## 5. Fail-closed read procedure (for any option)

1. Resolve the document and revision exactly as in v1. Any state other than current is denied with v1's
   reasons.
2. Check the geometry extraction's `revision_id`. A geometry extraction of another revision is denied with
   `stale_revision`.
3. Authorize the parent. Then authorize the derivative: the A, B or C resource. For C, if there is no v1 mapping,
   deny with `derivative_unauthorized`.
4. Verify provenance:
   - the stored record digest;
   - the extractor identity digest;
   - that `revision_sha256` equals the revision's SHA-256.

   Any mismatch is denied with `provenance_mismatch`.
5. Filter group member lists to the primitives the caller is authorized to read (R6).

## 6. Questions for Antony

1. Which scheme do you choose: A, B or C?
2. If C: should primitives that lie in a table be governed by the table locator, as proposed? Should text inside
   tables stay denied until mapped?
3. Should geometry reads reuse the v1 denial reasons, or get their own?
4. Should a geometry read require a policy or purpose scope beyond the existing authorizer signature? This
   proposal assumes it does not.

Until these are answered, primitives are not exposed through `DocumentStore`.
