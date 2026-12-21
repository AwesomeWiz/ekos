"""Controlled acceptance of document_extraction on real generated PDFs (M2, Phase 2 expanded ownership)."""

import hashlib
import io
import json

import pytest

pytest.importorskip("pdfplumber")
pytest.importorskip("reportlab")

import document_corpus as corpus  # noqa: E402
from document_extraction import (DocumentRef, DocumentStore, DocumentUnavailable, DocumentWithdrawn,  # noqa: E402
                                 EvidenceKind, EvidenceRequest, ExtractionStatus, RevisionState)
from document_extraction import adapters, pdf  # noqa: E402
from document_extraction.model import Region, derivative_bytes  # noqa: E402

REF = DocumentRef("tenant-a", "github-source-v1:acme", "docs/report.pdf")


class Policy:
    """Test authorizer: an explicit allow-set of (tenant, source, resource); evaluated at every read."""

    def __init__(self, *, parent=True, derivatives=True, tenant="tenant-a"):
        self.tenant, self.parent, self.derivatives, self.denied = tenant, parent, derivatives, set()
        self.calls = 0

    def __call__(self, tenant, source, resource):
        self.calls += 1
        if tenant != self.tenant or resource in self.denied:
            return False
        return self.derivatives if "#" in resource else self.parent


@pytest.fixture
def store(tmp_path):
    s = DocumentStore(str(tmp_path / "documents.sqlite"))
    yield s
    s.close()


@pytest.fixture(scope="module")
def report():
    return corpus.report()


def views(store, ingest, policy=None, ref=REF):
    return store.evidence(ref.tenant, ref.source_instance, ref.document_id, ingest.revision_id, policy or Policy())


def by_kind(items, kind):
    return [v for v in items if v.item.kind is kind]


def request(ingest, locator, ref=REF):
    return EvidenceRequest(ref.tenant, ref.source_instance, ref.document_id, ingest.revision_id, locator)


# --------------------------------------------------------------------------- extraction accuracy

def test_multi_page_extraction_is_complete(store, report):
    ingest = store.ingest(REF, report)
    assert ingest.status is ExtractionStatus.COMPLETE and ingest.failures == ()
    items = views(store, ingest)
    assert [v.item.page for v in by_kind(items, EvidenceKind.PAGE)] == [1, 2, 3]
    assert {v.item.page for v in items} == {1, 2, 3}
    for v in items:
        if v.item.kind is not EvidenceKind.PAGE:
            assert v.item.parent is not None
    page = by_kind(items, EvidenceKind.PAGE)[0].item
    assert (page.region.page_width, page.region.page_height) == (59528, 84189)   # A4 in centipoints


def test_tables_and_cells_are_exact_with_geometry(store, report):
    items = views(store, store.ingest(REF, report))
    tables = by_kind(items, EvidenceKind.TABLE)
    assert [t.item.content["rows"] for t in tables] == [corpus.TABLE, corpus.PAGE_THREE_TABLE]
    cells = [v.item for v in by_kind(items, EvidenceKind.TABLE_CELL) if v.item.page == 1]
    assert len(cells) == 12
    for cell in cells:
        r, k = cell.content["row"], cell.content["column"]
        assert cell.content["text"] == corpus.TABLE[r][k]
        assert cell.parent == tables[0].item.locator
        # ruled grid: 100 pt columns from x=72, 30 pt rows from y=690 (bottom-left) => top = 841.89 - 690
        assert (cell.region.x0, cell.region.x1) == (7200 + 10000 * k, 17200 + 10000 * k)
        assert (cell.region.top, cell.region.bottom) == (15189 + 3000 * r, 18189 + 3000 * r)
    empty = [v.item for v in by_kind(items, EvidenceKind.TABLE_CELL) if v.item.page == 3 and v.item.content["text"] == ""]
    assert [(c.content["row"], c.content["column"]) for c in empty] == [(2, 2)]


def test_text_blocks_exclude_table_text_and_are_located(store, report):
    texts = [v.item for v in by_kind(views(store, store.ingest(REF, report)), EvidenceKind.TEXT_BLOCK)]
    assert [t.content["text"] for t in texts] == ["\n".join(corpus.TEXT_1), corpus.TEXT_2, *corpus.PAGE_TWO]
    first = texts[0].region
    assert first.x0 == 7200 and first.top < first.bottom < 7000


def test_embedded_images_are_bytes_not_interpretations(store, report):
    png, jpeg, _ = corpus.images()
    images = by_kind(views(store, store.ingest(REF, report)), EvidenceKind.IMAGE)
    assert len(images) == 3
    flate, dct, gray = images
    assert dct.blob == jpeg and dct.item.content["format"] == "jpeg" and dct.item.content["re_encoded"] is False
    assert flate.item.content["format"] == "png" and flate.item.content["re_encoded"] is True
    from PIL import Image
    decoded = Image.open(io.BytesIO(flate.blob))
    assert decoded.size == (40, 30) and decoded.getpixel((0, 0)) == (200, 30, 30)
    assert Image.open(io.BytesIO(gray.blob)).getpixel((1, 1)) == 77
    for image in images:
        assert image.item.content["interpretation"] is None
        assert image.item.blob_sha256 == hashlib.sha256(image.blob).hexdigest() == image.item.derivative_sha256
    assert (flate.item.region.x0, flate.item.region.x1) == (7200, 15200)       # placed at 72..152 pt


def test_drawing_regions_are_geometric_only(store, report):
    drawings = by_kind(views(store, store.ingest(REF, report)), EvidenceKind.DRAWING_REGION)
    assert len(drawings) == 1      # table rules are not drawings
    item = drawings[0].item
    assert item.content == {"primitives": {"rect": 2, "line": 3, "curve": 0}, "interpretation": None}
    assert (item.region.x0, item.region.x1) == (30000, 53000)


def test_scanned_page_claims_no_text(store):
    ingest = store.ingest(REF, corpus.scanned())
    items = views(store, ingest)
    assert by_kind(items, EvidenceKind.TEXT_BLOCK) == [] and len(by_kind(items, EvidenceKind.IMAGE)) == 1


# --------------------------------------------------------------------------- identity, idempotence, lifecycle

def test_locators_are_stable_across_stores_and_reingestion(tmp_path, report):
    stores = [DocumentStore(str(tmp_path / f"{i}.sqlite")) for i in range(2)]
    try:
        ingests = [s.ingest(REF, report) for s in stores]
        assert ingests[0].revision_id == ingests[1].revision_id and ingests[0].extraction_id == ingests[1].extraction_id
        first, second = ([v.to_json() for v in views(s, i)] for s, i in zip(stores, ingests))
        assert first == second
        again = stores[0].ingest(REF, report)
        assert (again.created_revision, again.created_extraction, again.revision_id) == (False, False,
                                                                                         ingests[0].revision_id)
        assert stores[0].reprocess(REF, again.revision_id).created_extraction is False
        assert [v.to_json() for v in views(stores[0], again)] == first
    finally:
        for s in stores:
            s.close()


def test_original_bytes_are_preserved_and_immutable(store, report):
    ingest = store.ingest(REF, report)
    assert store.original(REF.tenant, REF.source_instance, REF.document_id, ingest.revision_id, Policy()) == report
    assert ingest.sha256 == hashlib.sha256(report).hexdigest()
    import sqlite3
    with pytest.raises(sqlite3.DatabaseError):
        store.connection.execute("UPDATE blobs SET bytes = x'00'")
    with pytest.raises(sqlite3.DatabaseError):
        store.connection.execute("UPDATE items SET content = '{}'")
    with pytest.raises(sqlite3.DatabaseError):
        store.connection.execute("UPDATE revisions SET sha256 = 'x'")


def test_duplicate_detection_is_tenant_scoped(store, report):
    first = store.ingest(REF, report)
    twin = store.ingest(DocumentRef("tenant-a", "github-source-v1:acme", "docs/copy.pdf"), report)
    other = store.ingest(DocumentRef("tenant-b", "github-source-v1:acme", "docs/report.pdf"), report)
    assert twin.duplicate_revisions == (first.revision_id,)
    assert other.duplicate_revisions == ()
    assert len({first.revision_id, twin.revision_id, other.revision_id}) == 3


def test_revision_replacement_supersedes_and_rejects_stale(store, report):
    old = store.ingest(REF, report)
    old_text = by_kind(views(store, old), EvidenceKind.TEXT_BLOCK)[1]
    new = store.ingest(REF, corpus.report("v2"))
    assert new.created_revision and new.revision_sequence == 2 and new.revision_id != old.revision_id
    assert store.current_revision(REF.tenant, REF.source_instance, REF.document_id, Policy()) == new.revision_id
    with pytest.raises(DocumentUnavailable) as refusal:
        store.read(request(old, old_text.item.locator), Policy())
    assert refusal.value.reason == "stale_revision"
    with pytest.raises(DocumentUnavailable) as refusal:
        store.read(request(new, old_text.item.locator), Policy())      # old locator, current revision
    assert refusal.value.reason == "locator_not_in_revision"
    texts = [v.item.content["text"] for v in by_kind(views(store, new), EvidenceKind.TEXT_BLOCK)]
    assert "A revised paragraph below." in texts and corpus.TEXT_2 not in texts
    reverted = store.ingest(REF, report)       # A -> B -> A is a new revision, not a resurrection
    assert reverted.revision_sequence == 3 and reverted.revision_id != old.revision_id
    assert reverted.duplicate_revisions == (old.revision_id,)


def test_withdrawal_removes_every_revision_and_blocks_reingestion(store, report):
    ingest = store.ingest(REF, report)
    locator = by_kind(views(store, ingest), EvidenceKind.TABLE)[0].item.locator
    store.withdraw(REF)
    for attempt in (lambda: store.read(request(ingest, locator), Policy()),
                    lambda: views(store, ingest),
                    lambda: store.original(REF.tenant, REF.source_instance, REF.document_id, ingest.revision_id,
                                           Policy()),
                    lambda: store.current_revision(REF.tenant, REF.source_instance, REF.document_id, Policy())):
        with pytest.raises(DocumentUnavailable):
            attempt()
    with pytest.raises(DocumentWithdrawn):
        store.ingest(REF, report)


# --------------------------------------------------------------------------- malformed and partial input

@pytest.mark.parametrize("data, code", [
    (b"not a pdf at all", "unreadable"),
    (b"", "unreadable"),
    (b"%PDF-1.4\n1 0 obj <<>> endobj\n%%EOF", "unreadable"),
])
def test_malformed_documents_fail_but_bytes_are_preserved(store, data, code):
    ingest = store.ingest(REF, data)
    assert ingest.status is ExtractionStatus.FAILED and [f.code for f in ingest.failures] == [code]
    assert store.original(REF.tenant, REF.source_instance, REF.document_id, ingest.revision_id, Policy()) == data
    assert views(store, ingest) == []


def test_truncated_document_never_raises(store, report):
    for cut in (len(report) // 4, len(report) // 2, len(report) - 40):
        status = pdf.extract(report[:cut], "ext-test").status
        assert status in (ExtractionStatus.FAILED, ExtractionStatus.PARTIAL, ExtractionStatus.COMPLETE)
    ingest = store.ingest(REF, report[: len(report) // 2])
    assert store.original(REF.tenant, REF.source_instance, REF.document_id, ingest.revision_id,
                          Policy()) == report[: len(report) // 2]


def test_encrypted_document_fails_closed(store):
    data = corpus.report(encrypt=True)
    ingest = store.ingest(REF, data)
    assert ingest.status is ExtractionStatus.FAILED and [f.code for f in ingest.failures] == ["encrypted"]
    assert views(store, ingest) == []


def test_partial_extraction_lists_every_failure(tmp_path, report):
    limited = DocumentStore(str(tmp_path / "limited.sqlite"), pdf.Limits(max_pages=2, max_image_pixels=1000))
    try:
        ingest = limited.ingest(REF, report)
        assert ingest.status is ExtractionStatus.PARTIAL
        codes = sorted((f.page, f.code) for f in ingest.failures if f.page is not None)
        assert codes == [(1, "image_too_large")] and [f.code for f in ingest.failures if f.page is None] == [
            "page_limit"]
        items = views(limited, ingest)
        assert {v.item.page for v in items} == {1, 2}
        big = [v for v in by_kind(items, EvidenceKind.IMAGE) if v.item.content["format"] is None]
        assert len(big) == 1 and big[0].blob is None       # facts kept, no bytes
        assert limited.extraction(ingest.extraction_id)[0] is ExtractionStatus.PARTIAL
    finally:
        limited.close()
    capped = pdf.extract(report, "ext-cap", pdf.Limits(max_items=5))
    assert capped.status is ExtractionStatus.PARTIAL and len(capped.items) == 5
    assert [f.code for f in capped.failures] == ["item_limit"]


def test_extractor_identity_changes_extraction_and_locators(tmp_path, report):
    a = DocumentStore(str(tmp_path / "a.sqlite"))
    b = DocumentStore(str(tmp_path / "b.sqlite"), pdf.Limits(max_items=19_999))
    try:
        ia, ib = a.ingest(REF, report), b.ingest(REF, report)
        assert ia.revision_id == ib.revision_id and ia.extraction_id != ib.extraction_id
        assert not {v.item.locator for v in views(a, ia)} & {v.item.locator for v in views(b, ib)}
    finally:
        a.close()
        b.close()


# --------------------------------------------------------------------------- authorization

def test_unauthorized_parent_exposes_nothing(store, report):
    ingest = store.ingest(REF, report)
    locator = by_kind(views(store, ingest), EvidenceKind.TEXT_BLOCK)[0].item.locator
    deny = Policy(parent=False)
    for attempt in (lambda: store.read(request(ingest, locator), deny), lambda: views(store, ingest, deny),
                    lambda: store.original(REF.tenant, REF.source_instance, REF.document_id, ingest.revision_id,
                                           deny),
                    lambda: store.current_revision(REF.tenant, REF.source_instance, REF.document_id, deny)):
        with pytest.raises(DocumentUnavailable) as refusal:
            attempt()
        assert str(refusal.value) == "Document evidence is unavailable."


def test_unauthorized_derivatives_are_filtered_from_retrieval(store, report):
    ingest = store.ingest(REF, report)
    every = views(store, ingest)
    policy = Policy()
    hidden = {v.authorization.derivative_resource for v in by_kind(every, EvidenceKind.IMAGE)}
    policy.denied |= hidden
    visible = views(store, ingest, policy)
    assert len(visible) == len(every) - 3 and not by_kind(visible, EvidenceKind.IMAGE)
    with pytest.raises(DocumentUnavailable) as refusal:
        store.read(request(ingest, by_kind(every, EvidenceKind.IMAGE)[0].item.locator), policy)
    assert refusal.value.reason == "derivative_unauthorized"


def test_cross_tenant_access_is_refused_uniformly(store, report):
    ingest = store.ingest(REF, report)
    locator = by_kind(views(store, ingest), EvidenceKind.TABLE)[0].item.locator
    store.ingest(DocumentRef("tenant-b", REF.source_instance, REF.document_id), b"tenant b bytes")
    permissive = lambda tenant, source, resource: True   # noqa: E731  even an over-broad authorizer
    for tenant, source in (("tenant-b", REF.source_instance), ("tenant-a", "github-source-v1:other")):
        with pytest.raises(DocumentUnavailable) as refusal:
            store.read(EvidenceRequest(tenant, source, REF.document_id, ingest.revision_id, locator), permissive)
        assert refusal.value.reason == "not_found" and str(refusal.value) == "Document evidence is unavailable."
    with pytest.raises(DocumentUnavailable):
        store.read(request(ingest, locator), Policy(tenant="tenant-b"))


def test_parent_revocation_propagates_without_caching(store, report):
    ingest = store.ingest(REF, report)
    policy = Policy()
    cell = by_kind(views(store, ingest, policy), EvidenceKind.TABLE_CELL)[4]
    assert store.read(request(ingest, cell.item.locator), policy).item.content["text"] == "alice"
    before = policy.calls
    policy.parent = False                        # revoke the parent document only
    with pytest.raises(DocumentUnavailable) as refusal:
        store.read(request(ingest, cell.item.locator), policy)
    assert refusal.value.reason == "parent_unauthorized" and policy.calls > before
    policy.parent = True
    assert store.read(request(ingest, cell.item.locator), policy).item.locator == cell.item.locator


def test_authorizer_errors_and_truthy_values_deny(store, report):
    ingest = store.ingest(REF, report)
    locator = by_kind(views(store, ingest), EvidenceKind.PAGE)[0].item.locator

    def broken(tenant, source, resource):
        raise RuntimeError("policy service down")
    for authorizer in (broken, lambda *a: 1, lambda *a: "yes", lambda *a: None):
        with pytest.raises(DocumentUnavailable):
            store.read(request(ingest, locator), authorizer)


def test_derivative_provenance_mismatch_is_refused(store, report):
    ingest = store.ingest(REF, report)
    every = views(store, ingest)
    text = by_kind(every, EvidenceKind.TEXT_BLOCK)[0].item
    image = by_kind(every, EvidenceKind.IMAGE)[1].item
    c = store.connection
    c.execute("DROP TRIGGER items_immutable")       # simulate storage corruption / tampering
    c.execute("DROP TRIGGER blobs_immutable")
    c.execute("UPDATE items SET content=? WHERE locator=?", (json.dumps({"text": "forged"}), text.locator))
    c.execute("UPDATE blobs SET bytes=x'ffd8ffd9' WHERE sha256=?", (image.blob_sha256,))
    for locator in (text.locator, image.locator):
        with pytest.raises(DocumentUnavailable) as refusal:
            store.read(request(ingest, locator), Policy())
        assert refusal.value.reason == "provenance_mismatch"
    with pytest.raises(DocumentUnavailable):
        views(store, ingest)                      # retrieval fails closed rather than skipping silently


def test_locator_of_another_document_is_refused(store, report):
    a = store.ingest(REF, report)
    other = DocumentRef(REF.tenant, REF.source_instance, "docs/other.pdf")
    b = store.ingest(other, corpus.report("v2"))
    foreign = by_kind(views(store, b, ref=other), EvidenceKind.TEXT_BLOCK)[0].item.locator
    with pytest.raises(DocumentUnavailable) as refusal:
        store.read(request(a, foreign), Policy())
    assert refusal.value.reason == "locator_not_in_revision"


# --------------------------------------------------------------------------- interface and adapters

def test_serialized_view_carries_the_whole_interface(store, report):
    view = by_kind(views(store, store.ingest(REF, report)), EvidenceKind.TABLE_CELL)[0]
    record = view.to_json()
    assert record["interface_version"] == record["projection_version"] == "document-evidence-v1"
    assert set(record) == {"interface_version", "document", "revision", "extraction", "evidence", "authorization",
                           "projection_version", "lifecycle"}
    assert record["authorization"]["derivative_resource"] == (record["document"]["parent_resource"] + "#"
                                                              + record["evidence"]["locator"])
    assert record["evidence"]["region"]["coordinates"] == "pdf-points-top-left"
    assert record["lifecycle"] == {"document": "active", "revision": RevisionState.CURRENT.value}
    json.dumps(record)


def test_region_projections():
    region = Region(1, 7200, 15189, 17200, 18189, 59528, 84189)
    left, top, right, bottom = region.normalized()
    assert str(left) == "0.120951" and 0 < top < bottom <= 1 and right > left
    assert region.pixels(144) == (144, 303, 344, 364)
    with pytest.raises(ValueError):
        Region(1, 0, 0, 59529, 10, 59528, 84189)


def test_delivery_locator_matches_document_access_contract(store, report):
    every = views(store, store.ingest(REF, report))
    text = by_kind(every, EvidenceKind.TEXT_BLOCK)[0]
    fields, (pages, width, height, length) = adapters.delivery_locator(text)
    assert fields["kind"] == "text" and fields["coordinates"] == "pixel-top-left"
    assert fields["parent"] != fields["derivative"] and fields["parent_sha256"] == hashlib.sha256(report).hexdigest()
    body = derivative_bytes(text.item.kind, text.item.content, None)
    assert fields["derivative_sha256"] == hashlib.sha256(body).hexdigest() == text.item.derivative_sha256
    x, y, right, bottom = fields["region"]
    assert 1 <= fields["page"] <= pages and 0 <= x < right <= width and 0 <= y < bottom <= height
    assert fields["offsets"] == (0, length) and length == len(body)
    for kind in (EvidenceKind.PAGE, EvidenceKind.TABLE, EvidenceKind.IMAGE, EvidenceKind.DRAWING_REGION):
        with pytest.raises(adapters.Unsupported):
            adapters.delivery_locator(by_kind(every, kind)[0])


def test_r5_projection(store, report):
    pytest.importorskip("multimodal_reasoning.contracts")
    from multimodal_reasoning.contracts import Kind, Page, Table
    from PIL import Image
    every = views(store, store.ingest(REF, report))
    table = adapters.r5_projection(by_kind(every, EvidenceKind.TABLE)[0])
    assert table["kind"] is Kind.TABLE and isinstance(table["payload"], Table)
    assert [c.name for c in table["payload"].columns] == corpus.TABLE[0]
    assert [r.values for r in table["payload"].rows] == [tuple(r) for r in corpus.TABLE[1:]]
    assert isinstance(table["locator"], Page) and table["locator"].number == 1
    assert table["roots"][0].resource_id == REF.parent_resource and table["derivative"].resource_id.endswith(
        by_kind(every, EvidenceKind.TABLE)[0].item.locator)
    jpeg_view = by_kind(every, EvidenceKind.IMAGE)[1]
    image = adapters.r5_projection(jpeg_view)
    assert image["kind"] is Kind.IMAGE and image["payload"].png.startswith(b"\x89PNG")
    assert Image.open(io.BytesIO(image["payload"].png)).size == (32, 24)
    text = adapters.r5_projection(by_kind(every, EvidenceKind.TEXT_BLOCK)[0])
    assert text["kind"] is Kind.TEXT and text["payload"] == "\n".join(corpus.TEXT_1)
    for kind in (EvidenceKind.PAGE, EvidenceKind.DRAWING_REGION):
        with pytest.raises(adapters.Unsupported):
            adapters.r5_projection(by_kind(every, kind)[0])


def test_measured_acceptance_corpus():
    results = corpus.measure()
    assert results["table_cells"] == {"expected": 21, "extracted": 21, "exact": 21}
    assert results["text_blocks"] == {"expected": 4, "exact": 4, "table_text_leaked": 0}
    assert results["images"] == {"extracted": 3, "jpeg_byte_identical": 1, "png_pixels_exact": 1,
                                 "gray_pixels_exact": 1, "interpreted": 0}
    assert all(results["locator_stability"]["independent_stores_identical"] for _ in [0])
    assert results["locator_stability"]["reingest_created_revision"] is False
