import json
from dataclasses import replace
from pathlib import Path
import sys
from unittest.mock import Mock

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tide-research"))
from knowledge.source_identity import SourceIdentity, storage_id
from services.certified_projection import ProjectedSource, read_relationship, search_document
from services.provider_acl_pilot import AccountReader, GitHubRepository, JiraIssue, observe_resource, synchronize
from tide.certified_acl import Certificate, Decision, EffectiveACL, acquire, publish
from tide.maintenance import Maintenance
from tide.model import Principal
from tide.policy import ReadRule, TenantPolicy
from tide.store import Ledger, LedgerIntegrityError
from tide.visibility import ReadUnavailable


IDENTITY = SourceIdentity("tenant", "connector", "72", "alpha/core")
USER = Principal("tenant", "employee")
CASES = [
    ("github", GitHubRepository(IDENTITY), "95", "https://api.github.com"),
    ("jira", JiraIssue("tenant", "cloud", "12", "72"), "employee-95", "https://example.atlassian.net"),
]


@pytest.mark.parametrize("provider,target,account,origin", CASES)
@pytest.mark.parametrize("failure", [401, 403, 404, 429, 503, "partial", "timeout", "account", "changed"])
def test_reconcile_provider(tmp_path, provider, target, account, origin, failure):
    responses = json.loads((Path(__file__).parent / "fixtures/provider-acl-singletons.json").read_text())[provider]
    mode = None

    def handle(request):
        assert request.method == "GET" and str(request.url).startswith(origin + "/")
        body = responses[request.url.path]
        if mode and request.url.path == next(iter(responses)):
            if mode == "account":
                body = dict(body, id=96, accountId="different")
        elif mode:
            if mode == "timeout":
                raise httpx.ReadTimeout("test")
            if mode == "partial":
                return httpx.Response(200, json=body, headers={"Link": '</remaining>; rel="next"'})
            if mode == "changed":
                body = dict(body, id=73)
            if isinstance(mode, int):
                return httpx.Response(mode)
        return httpx.Response(200, json=body)

    reader = AccountReader(target, account, origin, "synthetic", transport=httpx.MockTransport(handle))
    tenant, source, scope, resource = target.binding
    with Ledger(tmp_path / "ledger") as ledger:
        m = Maintenance(ledger)
        start = m.fence(tenant)
        def observe():
            return observe_resource(target, USER, account, reader, event_id="first", observed_us=10, ttl_us=20)
        first = observe()
        publish(m, start, "first", first)
        with ledger.read_view(tenant) as view:
            pin = acquire(view, USER, ((source, scope),), 29)
            assert pin.decide(resource, 29) == Decision.ALLOW
            assert pin.decide(resource + "-child", 29) == Decision.INDETERMINATE
            with pytest.raises(ReadUnavailable):
                acquire(view, USER, ((source, scope),), 30)
        mode = failure
        synchronize(m, target, USER, account, reader, event_id="withdraw", clock_us=lambda: 12, ttl_us=20)
        assert publish(m, start, "first", first)["status"] == "duplicate"
        with pytest.raises(LedgerIntegrityError):
            publish(m, start, "late", first)
        with ledger.read_view(tenant) as view, pytest.raises(ReadUnavailable):
            acquire(view, USER, ((source, scope),), 13)
        mode = None
        synchronize(m, target, USER, account, reader, event_id="return", clock_us=lambda: 14, ttl_us=20)
        with ledger.read_view(tenant) as view:
            assert acquire(view, USER, ((source, scope),), 15).fence.policy_epoch > pin.fence.policy_epoch
    reader.close()


def test_canonical_qualifiers():
    local = IDENTITY.resource("issue", "number-3")
    assert replace(IDENTITY, alias="beta/renamed").resource("issue", "number-3") == local
    for identity in (replace(IDENTITY, alias="beta/core", repository_id="73"), replace(IDENTITY, tenant="two"),
                     replace(IDENTITY, connector_id="another")):
        assert identity.resource("issue", "number-3") != local
    jira = CASES[1][1]
    assert jira.binding != replace(jira, instance="other-site").binding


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
