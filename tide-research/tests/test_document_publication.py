"""Durable document publication: compare-and-swap create/replace/withdraw (FI-1 item 4, Abhishikth's contract).

Required by the application handover: ingest and replace by source instance, document id, prior revision and
digest; return canonical revision, extraction status, locators and observed epoch; reject stale priors, partial
or over-budget input; idempotent replay; replacement; locator parity; independent tenants.
"""

import hashlib

import pytest

pytest.importorskip("pdfplumber")

import document_corpus as corpus  # noqa: E402
from document_extraction import DocumentRef, DocumentStore, DocumentUnavailable, PublicationRefused  # noqa: E402
from document_extraction import pdf  # noqa: E402

REF = DocumentRef("tenant-a", "github-source-v1:acme", "docs/report.pdf")


def allow(tenant, source, resource):
    return tenant == "tenant-a"


@pytest.fixture
def store(tmp_path):
    s = DocumentStore(str(tmp_path / "documents.sqlite"))
    yield s
    s.close()


@pytest.fixture(scope="module")
def report():
    return corpus.report()


def rows(store, table):
    return store.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_create_returns_the_canonical_receipt(store, report):
    receipt = store.publish(REF, report, prior_revision=None, expected_sha256=hashlib.sha256(report).hexdigest())
    assert receipt.created and receipt.revision_sequence == 1 and receipt.previous_revision is None
    assert receipt.revision_id == REF.revision_id(1, receipt.sha256)
    assert receipt.status.value == "complete" and receipt.page_count >= 1
    kinds = dict(receipt.locators)
    assert kinds["page"] == receipt.page_count and kinds.get("table_cell", 0) > 0
    assert receipt.observed_epoch == store.epoch() == 1


def test_create_of_an_existing_document_is_refused(store, report):
    store.publish(REF, report, prior_revision=None)
    with pytest.raises(PublicationRefused) as refused:
        store.publish(REF, corpus.report("v2"), prior_revision=None)
    assert refused.value.reason == "exists"


def test_replace_requires_the_current_prior_and_digest(store, report):
    first = store.publish(REF, report, prior_revision=None)
    second = store.publish(REF, corpus.report("v2"), prior_revision=first.revision_id, prior_sha256=first.sha256)
    assert second.created and second.revision_sequence == 2 and second.previous_revision == first.revision_id
    assert second.observed_epoch == 2
    for prior, digest in ((first.revision_id, None), (second.revision_id, "0" * 64), ("rev-" + "0" * 32, None)):
        with pytest.raises(PublicationRefused) as refused:
            store.publish(REF, report, prior_revision=prior, prior_sha256=digest)   # differs from current (v2)
        assert refused.value.reason == "stale_prior"
    assert store.current_revision(REF.tenant, REF.source_instance, REF.document_id, allow) == second.revision_id


def test_refusals_write_nothing(store, report):
    store.publish(REF, report, prior_revision=None)
    before = {t: rows(store, t) for t in ("revisions", "blobs", "extractions", "items")}, store.epoch()
    with pytest.raises(PublicationRefused) as refused:
        store.publish(REF, corpus.report("v2"), prior_revision=None, expected_sha256="f" * 64)
    assert refused.value.reason == "digest_mismatch"
    with pytest.raises(PublicationRefused) as refused:
        store.publish(REF, b"%PDF-1.4 truncated", prior_revision=store.current_revision(
            REF.tenant, REF.source_instance, REF.document_id, allow))
    assert refused.value.reason == "incomplete"
    after = {t: rows(store, t) for t in ("revisions", "blobs", "extractions", "items")}, store.epoch()
    assert after == before


def test_over_budget_input_is_refused_before_extraction(tmp_path, report):
    small = DocumentStore(str(tmp_path / "small.sqlite"), limits=pdf.Limits(max_bytes=len(report) - 1))
    try:
        with pytest.raises(PublicationRefused) as refused:
            small.publish(REF, report, prior_revision=None)
        assert refused.value.reason == "too_large" and small.epoch() == 0
    finally:
        small.close()


def test_partial_extraction_is_refused_unless_explicitly_allowed(tmp_path, report):
    capped = DocumentStore(str(tmp_path / "capped.sqlite"), limits=pdf.Limits(max_items=3))
    try:
        with pytest.raises(PublicationRefused) as refused:
            capped.publish(REF, report, prior_revision=None)
        assert refused.value.reason == "incomplete"
        receipt = capped.publish(REF, report, prior_revision=None, require_complete=False)
        assert receipt.status.value == "partial"
    finally:
        capped.close()


def test_retry_is_an_idempotent_replay(store, report):
    first = store.publish(REF, report, prior_revision=None)
    again = store.publish(REF, report, prior_revision=None)                      # retry of the create
    assert not again.created and again.revision_id == first.revision_id and again.observed_epoch == 1
    second = store.publish(REF, corpus.report("v2"), prior_revision=first.revision_id)
    retry = store.publish(REF, corpus.report("v2"), prior_revision=first.revision_id)   # retry of the replace
    assert not retry.created and retry.revision_id == second.revision_id and store.epoch() == 2
    assert retry.locators == second.locators and retry.extraction_id == second.extraction_id


def test_locator_parity_with_the_legacy_ingest_and_across_stores(tmp_path, report):
    a, b = DocumentStore(str(tmp_path / "a.sqlite")), DocumentStore(str(tmp_path / "b.sqlite"))
    try:
        published = a.publish(REF, report, prior_revision=None)
        ingested = b.ingest(REF, report)
        assert (published.revision_id, published.extraction_id) == (ingested.revision_id, ingested.extraction_id)
        la = [v.item.locator for v in a.evidence(REF.tenant, REF.source_instance, REF.document_id,
                                                 published.revision_id, allow)]
        lb = [v.item.locator for v in b.evidence(REF.tenant, REF.source_instance, REF.document_id,
                                                 ingested.revision_id, allow)]
        assert la == lb and la
    finally:
        a.close(), b.close()


def test_tenants_are_independent(store, report):
    other = DocumentRef("tenant-b", REF.source_instance, REF.document_id)
    first = store.publish(REF, report, prior_revision=None)
    second = store.publish(other, report, prior_revision=None)          # same bytes, other tenant: a create
    assert second.created and second.revision_id != first.revision_id
    with pytest.raises(PublicationRefused):
        store.publish(other, corpus.report("v2"), prior_revision=first.revision_id)


def test_withdrawal_is_compare_and_swap_and_final(store, report):
    first = store.publish(REF, report, prior_revision=None)
    second = store.publish(REF, corpus.report("v2"), prior_revision=first.revision_id)
    with pytest.raises(PublicationRefused) as refused:
        store.withdraw_revision(REF, expected_revision=first.revision_id)    # raced by the replacement
    assert refused.value.reason == "stale_prior"
    epoch = store.withdraw_revision(REF, expected_revision=second.revision_id)
    assert epoch == store.epoch() == 3
    with pytest.raises(DocumentUnavailable):
        store.evidence(REF.tenant, REF.source_instance, REF.document_id, second.revision_id, allow)
    with pytest.raises(PublicationRefused) as refused:
        store.publish(REF, report, prior_revision=second.revision_id)
    assert refused.value.reason == "withdrawn"
