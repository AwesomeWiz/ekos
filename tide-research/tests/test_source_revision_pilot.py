"""Acceptance and adversarial tests for the provisional M1.2 revision foundation."""

from dataclasses import FrozenInstanceError
from hashlib import sha256

import pytest

from tide.document_pilot import (
    Decision,
    ExtractionStatus,
    InMemorySourceRevisionRepository,
    NormalizedExtraction,
    PageContent,
    RevisionDiagnosticCode,
    RevisionIdentity,
    RevisionIngestor,
    SourceIdentity,
    SourceRevisionError,
    TextBlock,
    TextRegion,
    make_extraction_result,
    normalize_extraction,
)


class Identity:
    def identify(self, *, tenant_id, source_system, source_instance, native_source_id):
        return SourceIdentity(f"test-identity:{tenant_id}:{source_system}:{source_instance}:{native_source_id}")


class Digest:
    def compute(self, content):
        return sha256(content).hexdigest()

    def is_valid(self, value):
        return (isinstance(value, str) and len(value) == 64
                and all(character in "0123456789abcdef" for character in value))


class ByDigest:
    def identify_revision(self, *, tenant_id, source_identity, content_digest, prior_revision):
        return RevisionIdentity(f"test-revision:{content_digest}")


class ConstantRevision:
    def identify_revision(self, **_kwargs):
        return RevisionIdentity("forced-same-revision")


class ReturnExisting:
    def decide(self, _existing, _incoming):
        return Decision.RETURN_EXISTING


class StoreChanged:
    def decide(self, _prior, _incoming):
        return Decision.STORE


class RejectConflict:
    def decide(self, _existing, _incoming):
        return Decision.REJECT


def normalized():
    raw = b"parser input bytes"
    text = "Alpha\r\nBeta"
    page = PageContent("p0", 0, text, (TextRegion("whole", 0, len(text)),), "1",
                       (TextBlock("whole", 0, 0, len(text)),))
    result = make_extraction_result(
        input_digest=sha256(raw).hexdigest(), extractor_id="test-parser",
        extractor_version="v1", status=ExtractionStatus.COMPLETE,
        pages=(page,),
    )
    return normalize_extraction(result)


def build(*, repository=None, revision_strategy=None, redelivery=None, changed=None, conflict=None):
    return RevisionIngestor(
        repository=repository or InMemorySourceRevisionRepository(),
        identity_strategy=Identity(), digest_strategy=Digest(),
        revision_strategy=revision_strategy or ByDigest(),
        redelivery_policy=redelivery or ReturnExisting(),
        changed_content_policy=changed or StoreChanged(),
        conflict_policy=conflict or RejectConflict(),
    )


def ingest(ingestor, content=b"source bytes", **kwargs):
    return ingestor.ingest(
        tenant_id="tenant-a", source_system="drive", source_instance="instance-a",
        native_source_id="document-7", content=content, extraction=normalized(),
        metadata=(("fixture", "known-document"),), **kwargs,
    )


def test_revision_record_is_immutable_and_preserves_full_m11_extraction_and_locators():
    record = ingest(build())

    with pytest.raises(FrozenInstanceError):
        record.content_digest = "changed"
    assert record.extraction.pages[0].text == "Alpha\nBeta"
    assert record.extraction.source_result.pages[0].text == "Alpha\r\nBeta"
    assert record.extraction.pages[0].offset_map.page_id == "p0"
    assert record.extraction_identity.extractor_id == "test-parser"
    assert record.extraction_identity.extractor_version == "v1"
    assert record.content == b"source bytes"


def test_exact_revision_lookup_returns_only_the_requested_revision():
    repository = InMemorySourceRevisionRepository()
    ingestor = build(repository=repository)
    first = ingest(ingestor, b"one")
    second = ingest(ingestor, b"two", prior_revision_identity=first.revision_identity)

    assert repository.get(tenant_id="tenant-a", source_identity=first.source_identity,
                          revision_identity=first.revision_identity) == first
    assert repository.get(tenant_id="tenant-a", source_identity=second.source_identity,
                          revision_identity=second.revision_identity) == second
    with pytest.raises(SourceRevisionError) as missing:
        repository.get(tenant_id="tenant-a", source_identity=first.source_identity,
                       revision_identity=RevisionIdentity("nonexistent"))
    assert missing.value.diagnostic.code is RevisionDiagnosticCode.REVISION_NOT_FOUND


def test_tenant_is_part_of_every_repository_boundary_and_isolation_key():
    repository = InMemorySourceRevisionRepository()
    record = ingest(build(repository=repository))

    with pytest.raises(SourceRevisionError) as missing:
        repository.get(tenant_id="tenant-b", source_identity=record.source_identity,
                       revision_identity=record.revision_identity)
    assert missing.value.diagnostic.code is RevisionDiagnosticCode.CROSS_TENANT_ACCESS
    with pytest.raises(SourceRevisionError) as mismatch:
        repository.put(tenant_id="tenant-b", revision=record)
    assert mismatch.value.diagnostic.code is RevisionDiagnosticCode.CROSS_TENANT_ACCESS


@pytest.mark.parametrize("field", ["tenant_id", "source_system", "source_instance", "native_source_id"])
def test_missing_identity_fields_fail_with_structured_diagnostic(field):
    args = dict(tenant_id="tenant-a", source_system="drive", source_instance="instance-a",
                native_source_id="document-7", content=b"x", extraction=normalized())
    args[field] = " "
    with pytest.raises(SourceRevisionError) as error:
        build().ingest(**args)
    assert error.value.diagnostic.code is RevisionDiagnosticCode.MISSING_IDENTITY


def test_invalid_digest_and_empty_strategy_identity_are_structured():
    class BadDigest(Digest):
        def compute(self, _content):
            return "not-a-valid-digest"

    ingestor = RevisionIngestor(
        repository=InMemorySourceRevisionRepository(), identity_strategy=Identity(),
        digest_strategy=BadDigest(), revision_strategy=ByDigest(), redelivery_policy=ReturnExisting(),
        changed_content_policy=StoreChanged(), conflict_policy=RejectConflict(),
    )
    with pytest.raises(SourceRevisionError) as error:
        ingest(ingestor)
    assert error.value.diagnostic.code is RevisionDiagnosticCode.INVALID_DIGEST

    class MissingIdentity:
        def identify(self, **_kwargs):
            return SourceIdentity("")

    ingestor.identity_strategy = MissingIdentity()
    with pytest.raises(SourceRevisionError) as error:
        ingest(ingestor)
    assert error.value.diagnostic.code is RevisionDiagnosticCode.MISSING_IDENTITY


def test_identity_and_revision_rules_are_injected():
    class OwnerIdentity:
        def identify(self, **_kwargs):
            return SourceIdentity("owner-supplied-source-token")

    class OwnerRevision:
        def identify_revision(self, **_kwargs):
            return RevisionIdentity("owner-supplied-revision-token")

    ingestor = build()
    ingestor.identity_strategy = OwnerIdentity()
    ingestor.revision_strategy = OwnerRevision()
    result = ingest(ingestor)
    assert result.source_identity.value == "owner-supplied-source-token"
    assert result.revision_identity.value == "owner-supplied-revision-token"


def test_same_content_redelivery_uses_injected_policy_and_is_idempotent():
    class CountRedeliveries:
        calls = 0

        def decide(self, existing, incoming):
            self.calls += 1
            assert existing.content_digest == incoming.content_digest
            return Decision.RETURN_EXISTING

    policy = CountRedeliveries()
    ingestor = build(redelivery=policy)
    first = ingest(ingestor)
    again = ingest(ingestor)
    assert again is first
    assert policy.calls == 1


def test_changed_content_uses_injected_policy_and_creates_distinct_exact_revision():
    class CountChanges:
        calls = 0

        def decide(self, prior, incoming):
            self.calls += 1
            assert prior.content_digest != incoming.content_digest
            return Decision.STORE

    policy = CountChanges()
    ingestor = build(changed=policy)
    first = ingest(ingestor, b"old")
    second = ingest(ingestor, b"new", prior_revision_identity=first.revision_identity)
    assert first.revision_identity != second.revision_identity
    assert policy.calls == 1
    assert ingestor.repository.get(tenant_id="tenant-a", source_identity=first.source_identity,
                                   revision_identity=first.revision_identity) is first


def test_conflicting_metadata_for_same_revision_is_rejected_without_mutation():
    repository = InMemorySourceRevisionRepository()
    ingestor = build(repository=repository, revision_strategy=ConstantRevision())
    first = ingest(ingestor, b"old")
    with pytest.raises(SourceRevisionError) as error:
        ingest(ingestor, b"new")
    assert error.value.diagnostic.code is RevisionDiagnosticCode.CONFLICTING_REVISION_METADATA
    assert repository.get(tenant_id="tenant-a", source_identity=first.source_identity,
                          revision_identity=first.revision_identity) is first


def test_rejected_changed_content_does_not_mutate_repository():
    class RejectChanged:
        def decide(self, _prior, _incoming):
            return Decision.REJECT

    repository = InMemorySourceRevisionRepository()
    ingestor = build(repository=repository, changed=RejectChanged())
    first = ingest(ingestor, b"old")
    with pytest.raises(SourceRevisionError):
        ingest(ingestor, b"new", prior_revision_identity=first.revision_identity)
    with pytest.raises(SourceRevisionError):
        repository.get(tenant_id="tenant-a", source_identity=first.source_identity,
                       revision_identity=RevisionIdentity(f"test-revision:{sha256(b'new').hexdigest()}"))


def test_deterministic_injected_strategies_produce_equal_records():
    assert ingest(build()) == ingest(build())

