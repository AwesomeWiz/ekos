from dataclasses import FrozenInstanceError
from hashlib import sha256

import pytest

from tide.document_pilot import (
    DerivativeIdentity, DerivativeLocator, DerivativeRecord, ExtractionIdentity, ExtractionStatus,
    InMemoryLineageRepository, InMemorySourceRevisionRepository, LineageDiagnosticCode,
    LineageError, LineageParent, LocatorMapping, MappingStatus, PageContent,
    RevisionIdentity, SourceIdentity, SourceRevision, TextBlock, TextRegion, make_extraction_result,
    normalize_extraction, SourceLocator, LocatorTarget, validate_locator,
)


def source_revision(tenant="t", rev="r1"):
    content = b"parent bytes"
    page = PageContent("p1", 0, "alpha", (TextRegion("whole", 0, 5),),
                       blocks=(TextBlock("whole", 0, 0, 5),))
    result = make_extraction_result(input_digest=sha256(content).hexdigest(), extractor_id="x",
                                    extractor_version="1", status=ExtractionStatus.COMPLETE,
                                    pages=(page,))
    extraction = normalize_extraction(result)
    return SourceRevision(tenant, "sys", "inst", "native", SourceIdentity("s"),
                          RevisionIdentity(rev), content, sha256(content).hexdigest(),
                          ExtractionIdentity("x", "1", result.input_digest, result.output_digest),
                          (), extraction)


def record(parent, identity="d1", *, parents=None, mappings=(), digests=None):
    return DerivativeRecord(
        parent.tenant_id, DerivativeIdentity(identity), parent.source_identity,
        parent.revision_identity, parent.extraction_identity,
        tuple(parents or (parent,)), "merge", (("mode", "safe"),), "tool", "2",
        "cfg-digest", tuple((parent_digest(parent),) * len(parents or (parent,)) if digests is None else digests),
        "output-digest", "2026-01-01T00:00:00Z", "pilot", tuple(mappings),
    )


def parent_digest(parent):
    return "output-digest" if parent.derivative_identity is not None else sha256(b"parent bytes").hexdigest()


def setup():
    repo = InMemorySourceRevisionRepository()
    rev = source_revision()
    repo.put(tenant_id="t", revision=rev)
    return rev, InMemoryLineageRepository(repo)


def expect(code, call):
    with pytest.raises(LineageError) as e:
        call()
    assert e.value.diagnostic.code is code


def test_valid_single_parent_and_immutable_exact_identity_references():
    rev, repo = setup()
    parent = LineageParent("t", rev.source_identity, rev.revision_identity, rev.extraction_identity)
    item = record(parent)
    repo.put(tenant_id="t", record=item)
    assert repo.get(tenant_id="t", derivative_identity=item.derivative_identity) is item
    assert item.source_identity == rev.source_identity
    with pytest.raises(FrozenInstanceError):
        item.transformation_type = "changed"


def test_explicit_multi_parent_requires_one_input_digest_per_parent():
    rev, repo = setup()
    p = LineageParent("t", rev.source_identity, rev.revision_identity, rev.extraction_identity)
    q = LineageParent("t", rev.source_identity, RevisionIdentity("r2"), rev.extraction_identity)
    expect(LineageDiagnosticCode.WRONG_REVISION,
           lambda: repo.put(tenant_id="t", record=record(p, parents=(p, q))))
    # Invalid insert was atomic; after independently adding the exact second revision, write succeeds.
    rev2 = source_revision(rev="r2")
    repo.source_revisions.put(tenant_id="t", revision=rev2)
    repo.put(tenant_id="t", record=record(p, parents=(p, q)))


def test_missing_parent_wrong_revision_and_cross_tenant_are_structured():
    rev, repo = setup()
    p = LineageParent("t", rev.source_identity, RevisionIdentity("absent"), rev.extraction_identity)
    expect(LineageDiagnosticCode.WRONG_REVISION, lambda: repo.put(tenant_id="t", record=record(p)))
    p2 = LineageParent("other", rev.source_identity, rev.revision_identity, rev.extraction_identity)
    expect(LineageDiagnosticCode.CROSS_TENANT, lambda: repo.put(tenant_id="t", record=record(p2)))
    missing = LineageParent("t", SourceIdentity("unknown"), RevisionIdentity("x"), rev.extraction_identity)
    expect(LineageDiagnosticCode.MISSING_PARENT, lambda: repo.put(tenant_id="t", record=record(missing)))


def test_cycle_duplicate_and_inconsistent_transformation_are_rejected_atomically():
    rev, repo = setup()
    p = LineageParent("t", rev.source_identity, rev.revision_identity, rev.extraction_identity)
    cyclic = LineageParent("t", rev.source_identity, rev.revision_identity,
                           rev.extraction_identity, DerivativeIdentity("self"))
    expect(LineageDiagnosticCode.CYCLE,
           lambda: repo.put(tenant_id="t", record=record(p, "self", parents=(cyclic,))))
    good = record(p)
    repo.put(tenant_id="t", record=good)
    expect(LineageDiagnosticCode.DUPLICATE_DERIVATIVE, lambda: repo.put(tenant_id="t", record=good))
    invalid = record(p, "bad", digests=())
    expect(LineageDiagnosticCode.INCONSISTENT_TRANSFORMATION,
           lambda: repo.put(tenant_id="t", record=invalid))
    with pytest.raises(LineageError):
        repo.get(tenant_id="t", derivative_identity=DerivativeIdentity("bad"))


def test_derivative_parent_traversal_is_deterministic_parent_first():
    rev, repo = setup()
    p = LineageParent("t", rev.source_identity, rev.revision_identity, rev.extraction_identity)
    first = record(p, "a")
    second = record(p, "b")
    repo.put(tenant_id="t", record=first)
    repo.put(tenant_id="t", record=second)
    pa = LineageParent("t", rev.source_identity, rev.revision_identity, rev.extraction_identity,
                       first.derivative_identity)
    pb = LineageParent("t", rev.source_identity, rev.revision_identity, rev.extraction_identity,
                       second.derivative_identity)
    root = record(pa, "root", parents=(pb, pa))
    repo.put(tenant_id="t", record=root)
    assert tuple(x.derivative_identity.value for x in repo.traverse(tenant_id="t", derivative_identity=root.derivative_identity)) == ("a", "b", "root")
    assert repo.traverse(tenant_id="t", derivative_identity=root.derivative_identity) == repo.traverse(tenant_id="t", derivative_identity=root.derivative_identity)


def test_locator_mappings_preserved_only_when_explicit_or_limitation_recorded():
    rev, repo = setup()
    p = LineageParent("t", rev.source_identity, rev.revision_identity, rev.extraction_identity)
    src = SourceLocator("t", rev.source_identity, rev.revision_identity, LocatorTarget.REGION,
                        "p1", 0, "whole", text_start=0, text_end=5)
    assert validate_locator(src, rev).original_end == 5
    dst = DerivativeLocator("t", DerivativeIdentity("d1"), "derived-region")
    mapping = LocatorMapping(p, MappingStatus.PRESERVED, dst, src)
    repo.put(tenant_id="t", record=record(p, mappings=(mapping,)))
    unavailable = LocatorMapping(p, MappingStatus.UNAVAILABLE, limitation="Transformation discarded page layout")
    repo.put(tenant_id="t", record=record(p, "unmapped", mappings=(unavailable,)))
    fabricated = LocatorMapping(p, MappingStatus.UNAVAILABLE, limitation="", source_locator=src)
    expect(LineageDiagnosticCode.INVALID_LOCATOR_MAPPING,
           lambda: repo.put(tenant_id="t", record=record(p, "invalid-map", mappings=(fabricated,))))
