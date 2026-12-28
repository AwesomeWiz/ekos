"""Projection-only regression from Antony c9b6117. No pilot or provider calls."""
from dataclasses import replace
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tide-research"))
from knowledge.source_identity import SourceIdentity, storage_id
from services.certified_projection import ProjectedSource, read_relationship, search_document
from tide.certified_acl import Certificate, EffectiveACL, publish
from tide.maintenance import Maintenance
from tide.model import Principal
from tide.policy import ReadRule, TenantPolicy
from tide.store import Ledger
from tide.visibility import ReadUnavailable


IDENTITY = SourceIdentity("tenant", "connector", "72", "alpha/core")
USER = Principal("tenant", "employee")


@pytest.mark.parametrize("change", ["none", "endpoint", "document", "revision", "projection", "connector", "user", "missing"])
def test_projection_admission(tmp_path, change):
    projection = "a" * 64
    repo = IDENTITY.resource("repository")
    doc, edge, end = [ProjectedSource(IDENTITY, kind, native, "rev", projection) for kind, native in
                      (("document", "guide"), ("issue", "id-12"), ("commit", "commit-id"))]
    start = ProjectedSource(IDENTITY, "repository", None, "rev", projection)
    refs = [p.reference() for p in (doc, edge, start, end)]
    keys = tuple(ref.resource_id for ref in refs)
    cert = Certificate(USER.tenant, IDENTITY.source_instance, repo, "cert", keys, (("employee", "95"),),
                       1, 30, True, True, True, queries=tuple(storage_id(projection, k) for k in keys),
                       versions=tuple((r.source_id, r.version, r.resource_id) for r in refs))
    rules = frozenset(ReadRule(r, "employee", False, True) for r in keys)
    acl = EffectiveACL("test", "upstream", TenantPolicy(USER.tenant, frozenset(), rules), (cert,))
    with Ledger(tmp_path / "ledger") as ledger:
        m = Maintenance(ledger)
        publish(m, m.fence(USER.tenant), "initial", acl)
        if change in ("endpoint", "document"):
            resource = (end if change == "endpoint" else doc).reference().resource_id
            policy = replace(acl.policy, rules=rules | {ReadRule(resource, "employee", False, False)})
            publish(m, m.fence(USER.tenant), "withdraw", replace(acl, policy=policy))
        user = replace(USER, principal_id="other") if change == "user" else USER
        identity = replace(IDENTITY, connector_id="other") if change == "connector" else IDENTITY
        if change == "revision":
            doc = replace(doc, revision="other")
        if change == "missing":
            doc = replace(doc, native="unregistered")
        with ledger.read_view(USER.tenant) as view:
            args = (view, user, identity, "b" * 64 if change == "projection" else projection)
            graph, search = Mock(), Mock()
            graph.run.return_value = []
            def check():
                read_relationship(*args, graph_session=graph, edge=edge, start=start, end=end, provenance=(doc,), now=5)
                search_document(*args, search=search, query="guide", top_k=1, document=doc, provenance=(start,), now=5)
            if change == "none":
                check()
                assert {"resource_key": doc.reference().resource_id} in search.search.call_args.kwargs["where"]["$and"]
                assert graph.run.call_args.kwargs["end"] == end.reference().resource_id
            else:
                with pytest.raises(ReadUnavailable):
                    check()
                graph.run.assert_not_called()
                search.search.assert_not_called()
                if change == "document":
                    with pytest.raises(ReadUnavailable):
                        search_document(*args, search=search, query="guide", top_k=1, document=doc, provenance=(start,), now=5)
