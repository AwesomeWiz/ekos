"""Connector framework and adapters against fake transports (no network)."""

import hashlib
import hmac
import json
import random
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from issue_examples import result_shape
from tide.connectors.core import (
    NotFound, PermanentError, RateLimited, Response, RetryPolicy, SyncRunner, TransientError, WebhookReceiver, check,
    verify_hmac_sha256,
)
from tide.connectors.github import GitHubRepositoryAdapter, webhook_keys as github_keys
from tide.connectors.jira import JiraIssueAdapter, webhook_keys as jira_keys
from tide.connectors.ownership import RestOwnershipAdapter, SqlOwnershipAdapter
from tide.evaluator import evaluate
from tide.issue_model import (
    CountOpenHighPriorityQuery, EntityId, IssuePriority, IssueResolversQuery, IssueStatus,
)
from tide.issue_snapshot import WorkflowMapping
from tide.maintenance import Maintenance
from tide.model import AuthorizationContext, Principal, SnapshotPoint, TimeBasis
from tide.store import Ledger, SqliteIssueSnapshotReader

T = "synthetic:tenant"
UTC = timezone.utc
T0 = datetime(2026, 3, 1, tzinfo=UTC)
JIRA_REV, GH_REV = "synthetic:jira-demo@1", "synthetic:github-demo@1"
JIRA_STATUS = {"1": IssueStatus.OPEN, "9": IssueStatus.CLOSED}
JIRA_PRIORITY = {"100": IssuePriority.HIGH, "300": IssuePriority.LOW}
P100, P200 = "jira:demo:project:100", "jira:demo:project:200"
REPO = "github:demo:repository:41"
AUTH = AuthorizationContext(Principal(T, "synthetic:user:analyst"), 0)
# These tests exercise historical mechanics (changelog reconstruction, moves, deletions, resolvers) on fake
# sources whose listings carry complete history, so they ATTEST it with ``history_since``. Without an
# attestation, certificates start at the scope's continuous observation period (test_ingestion_pilot.py).
ATTESTED = datetime(2025, 1, 1, tzinfo=UTC)


def iso(dt, jira=False):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000+0000") if jira else dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeHttp:
    """Routes (path) -> handler(params) -> Response. Records every call."""

    def __init__(self):
        self.routes, self.calls = {}, []

    def route(self, path, handler):
        self.routes[path] = handler

    def __call__(self, method, url, headers, params):
        path = url.split("://", 1)[-1].split("/", 1)[-1]
        path = "/" + path
        self.calls.append((method, path, dict(params)))
        handler = self.routes.get(path)
        if handler is None:
            return Response(404, {"message": "not found"})
        result = handler(dict(params))
        return result if isinstance(result, Response) else Response(200, result)


def ledger_and_maintenance(tmp_path, mappings=()):
    ledger = Ledger(tmp_path / "l.db", synchronous="NORMAL")
    ledger.restore(T, [], head_epoch=1, mappings=list(mappings), unit_id="bootstrap")
    return ledger, Maintenance(ledger)


def evaluate_at(ledger, query, at, mapping=True):
    point = SnapshotPoint(at, ledger.head())
    snapshot = SqliteIssueSnapshotReader(ledger)(tenant=T, query=query, point=point)
    return result_shape(evaluate(query, snapshot, AUTH, lambda c, r: True, requested_point=point,
                                 requested_mapping=snapshot.mapping.identity if snapshot.mapping else None))


# ---------------------------------------------------------------- framework

def test_retry_policy_backs_off_with_jitter_and_honours_retry_after():
    sleeps, attempts = [], []
    policy = RetryPolicy(max_attempts=4, base_delay=1.0, sleep=sleeps.append, rng=random.Random(1))

    def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise RateLimited("429", retry_after=7)
        if len(attempts) < 4:
            raise TransientError("503")
        return "ok"

    assert policy.call(flaky) == "ok"
    assert sleeps[0] == 7 and 0 <= sleeps[1] <= 2 and 0 <= sleeps[2] <= 4
    with pytest.raises(PermanentError):
        RetryPolicy(sleep=sleeps.append).call(lambda: (_ for _ in ()).throw(PermanentError("400")))
    with pytest.raises(TransientError):
        RetryPolicy(max_attempts=2, sleep=lambda s: None).call(lambda: (_ for _ in ()).throw(TransientError("x")))


def test_http_status_classification():
    assert check(Response(200, {})).status == 200
    for status, error in ((404, NotFound), (429, RateLimited), (503, TransientError), (408, TransientError),
                          (400, PermanentError), (401, PermanentError)):
        with pytest.raises(error):
            check(Response(status, {}))
    with pytest.raises(RateLimited):
        check(Response(403, {}, {"x-ratelimit-remaining": "0"}))


def test_hmac_signature_verification():
    body, secret = b'{"a":1}', b"synthetic-secret"
    good = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    assert verify_hmac_sha256(secret, body, good)
    assert not verify_hmac_sha256(secret, body + b" ", good)
    assert not verify_hmac_sha256(secret, body, None)
    assert not verify_hmac_sha256(b"", body, good)
    assert not verify_hmac_sha256(secret, body, good.replace("sha256=", "sha1="))


# ---------------------------------------------------------------- Jira

class JiraSource:
    """A tiny in-memory Jira: issues with changelogs, served through the REST v3 shapes."""

    def __init__(self):
        self.issues = {}

    def put(self, issue_id, project, created, histories, status, priority, updated):
        self.issues[issue_id] = {"id": issue_id, "key": f"DEMO-{issue_id}", "fields": {
            "created": iso(created, True), "updated": iso(updated, True), "status": {"id": status},
            "priority": {"id": priority}, "project": {"id": project}},
            "changelog": {"startAt": 0, "maxResults": 100, "total": len(histories), "histories": histories}}

    def install(self, http, *, truncate_changelog=False, page_size_changelog=None):
        def search(params):
            jql = params["jql"]
            project = jql.split("project = ")[1].split(" ")[0]
            rows = sorted((i for i in self.issues.values() if i["fields"]["project"]["id"] == project),
                          key=lambda i: (i["fields"]["updated"], i["id"]))
            start, size = int(params["startAt"]), int(params["maxResults"])
            out = []
            for issue in rows[start:start + size]:
                issue = json.loads(json.dumps(issue))
                if page_size_changelog is not None:
                    issue["changelog"]["histories"] = issue["changelog"]["histories"][:page_size_changelog]
                if truncate_changelog:
                    issue["changelog"]["histories"] = issue["changelog"]["histories"][:1]
                out.append(issue)
            return {"issues": out, "total": len(rows), "startAt": start}

        http.route("/rest/api/3/search", search)
        for issue_id, issue in self.issues.items():
            http.route(f"/rest/api/3/issue/{issue_id}",
                       lambda p, i=issue_id: self.issues.get(i) or Response(404, {"errorMessages": ["gone"]}))

            def changelog(params, i=issue_id):
                if truncate_changelog:
                    return {"values": []}
                histories = self.issues[i]["changelog"]["histories"]
                start = int(params["startAt"])
                return {"values": histories[start:start + 1]}
            http.route(f"/rest/api/3/issue/{issue_id}/changelog", changelog)


def jira_adapter(http, project="100", page_size=50):
    return JiraIssueAdapter(http, T, "demo", project, "DEMO", JIRA_REV, JIRA_STATUS, JIRA_PRIORITY,
                            base_url="https://jira.example", page_size=page_size, history_since=ATTESTED)


def jira_world(tmp_path):
    mappings = [WorkflowMapping(EntityId.parse(T, p), JIRA_REV, JIRA_STATUS, JIRA_PRIORITY) for p in (P100, P200)]
    return ledger_and_maintenance(tmp_path, mappings)


def hist(hid, at, *items):
    return {"id": hid, "created": iso(at, True),
            "items": [{"field": f, "fieldId": f, "from": a, "to": b} for f, a, b in items]}


def test_jira_history_becomes_effective_versions_and_time_travel_is_exact(tmp_path):
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    t1, t2 = T0 + timedelta(days=1), T0 + timedelta(days=2)
    source.put("7", "100", T0, [hist("11", t1, ("priority", "300", "100")), hist("12", t2, ("status", "1", "9"))],
               "9", "100", t2)
    source.put("8", "100", T0, [], "1", "100", T0)
    source.install(http)
    runner = SyncRunner(m, jira_adapter(http), T)
    report = runner.sync_incremental()
    assert report.applied == 2
    fact = jira_adapter(http).normalize(source.issues["7"])
    assert [(d.version, d.valid_from, d.valid_to) for d in fact.drafts] == [
        (f"c-h11~{JIRA_REV}", T0, t1), (f"h11-h12~{JIRA_REV}", t1, t2), (f"h12-open~{JIRA_REV}", t2, None)]
    assert all(d.time_basis is TimeBasis.EFFECTIVE for d in fact.drafts)

    query = CountOpenHighPriorityQuery(P100)
    assert evaluate_at(ledger, query, t1) == {"status": "insufficient_data"}   # never reconciled: not certified
    assert runner.reconcile("synthetic:rec:1").status == "applied"
    assert evaluate_at(ledger, query, T0 + timedelta(hours=1))["visible_count"] == 1   # 7 was LOW, 8 HIGH
    assert evaluate_at(ledger, query, t1 + timedelta(hours=1))["visible_count"] == 2
    assert evaluate_at(ledger, query, t2 + timedelta(hours=1))["visible_count"] == 1   # 7 closed

    again = runner.sync_incremental()  # overlapping minute cursor: re-reads, applies nothing
    assert again.applied == 0 and again.skipped >= 1


def test_jira_changelog_pagination_and_truncation(tmp_path):
    source = JiraSource()
    hs = [hist(str(10 + i), T0 + timedelta(hours=i + 1), ("status", "1" if i % 2 == 0 else "9",
                                                           "9" if i % 2 == 0 else "1")) for i in range(5)]
    source.put("7", "100", T0, hs, "9", "100", T0 + timedelta(hours=5))
    http = FakeHttp()
    source.install(http, page_size_changelog=2)
    fact = jira_adapter(http).normalize(json.loads(json.dumps({**source.issues["7"], "changelog": {
        **source.issues["7"]["changelog"], "histories": source.issues["7"]["changelog"]["histories"][:2]}})))
    assert len(fact.drafts) == 6   # the remaining 3 histories were fetched page by page

    ledger, m = jira_world(tmp_path)
    broken = FakeHttp()
    source.install(broken, truncate_changelog=True)
    runner = SyncRunner(m, jira_adapter(broken), T)
    runner.reconcile("synthetic:rec:initial")
    report = runner.sync_incremental()
    assert report.dead_lettered == 1 and runner.dead_letters()[0]["record_key"] == "jira:demo:issue:7"
    assert m.scope_status(T, "jira:demo", "project-100")["status"] == "unknown_change"   # decertified
    assert runner.reconcile("synthetic:rec:2").status == "not_certified"


def test_jira_project_move_keeps_history_in_the_old_project(tmp_path):
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    move = T0 + timedelta(days=3)
    source.put("7", "100", T0, [], "1", "100", T0)
    source.install(http)
    r100, r200 = SyncRunner(m, jira_adapter(http, "100"), T), SyncRunner(m, jira_adapter(http, "200"), T)
    r100.sync_incremental()
    r100.reconcile("a"), r200.reconcile("a")
    source.put("7", "200", T0, [hist("20", move, ("project", "100", "200"))], "1", "100", move)
    source.install(http)
    assert r200.sync_incremental().applied == 1
    assert r100.reconcile("b").status == "applied" and r200.reconcile("b").status == "applied"
    before, after = move - timedelta(hours=1), move + timedelta(hours=1)
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), before)["visible_count"] == 1
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), after)["visible_count"] == 0
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P200), after)["visible_count"] == 1


def test_jira_reconcile_discovers_deletions(tmp_path):
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    source.put("7", "100", T0, [], "1", "100", T0)
    source.put("8", "100", T0, [], "1", "100", T0)
    source.install(http)
    runner = SyncRunner(m, jira_adapter(http), T)
    runner.sync_incremental()
    runner.reconcile("a")
    del source.issues["8"]
    # Jira documents 404 as "not found or no permission": the vanished issue cannot be classified, so the
    # scope is not certified and nothing is deleted on a guess.
    assert runner.reconcile("b").status == "not_certified"
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), T0 + timedelta(days=1)) == {
        "status": "insufficient_data"}
    runner.resolve_vanished("jira:demo:issue:8", "deleted", note="confirmed with the project admin")
    assert runner.reconcile("c").status == "applied"
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), T0 + timedelta(days=1))["visible_count"] == 1


def test_jira_webhook_verifies_dedupes_and_refreshes(tmp_path):
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    source.put("7", "100", T0, [], "1", "100", T0)
    source.install(http)
    adapter = jira_adapter(http)
    runner = SyncRunner(m, adapter, T)
    runner.reconcile("a")
    secret = b"synthetic-secret"
    receiver = WebhookReceiver(runner, secret, jira_keys(adapter), signature_header="x-hub-signature",
                               delivery_header="x-atlassian-webhook-identifier")
    body = json.dumps({"webhookEvent": "jira:issue_created", "issue": {"id": "7"}}).encode()
    sig = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    assert receiver.handle({"X-Hub-Signature": "sha256=00", "X-Atlassian-Webhook-Identifier": "d1"}, body).status == 401
    ok = receiver.handle({"X-Hub-Signature": sig, "X-Atlassian-Webhook-Identifier": "d1"}, body)
    assert (ok.status, ok.outcome) == (202, "refreshed")
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), T0 + timedelta(days=1))["visible_count"] == 1
    assert receiver.handle({"X-Hub-Signature": sig, "X-Atlassian-Webhook-Identifier": "d1"}, body).outcome == "duplicate"

    del source.issues["7"]       # a signed jira:issue_deleted event plus a 404 on re-fetch: confirmed deletion
    body2 = json.dumps({"webhookEvent": "jira:issue_deleted", "issue": {"id": "7"}}).encode()
    sig2 = "sha256=" + hmac.new(secret, body2, hashlib.sha256).hexdigest()
    receiver.handle({"X-Hub-Signature": sig2, "X-Atlassian-Webhook-Identifier": "d2"}, body2)
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), T0 + timedelta(days=1))["visible_count"] == 0

    http.route("/rest/api/3/issue/9", lambda p: Response(503, {}))   # refetch fails -> unknown_change
    runner.retry = RetryPolicy(max_attempts=2, sleep=lambda s: None)
    body3 = json.dumps({"issue": {"id": "9"}}).encode()
    sig3 = "sha256=" + hmac.new(secret, body3, hashlib.sha256).hexdigest()
    assert receiver.handle({"X-Hub-Signature": sig3, "X-Atlassian-Webhook-Identifier": "d3"}, body3).outcome == \
        "unknown_change"
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), T0 + timedelta(days=1)) == {"status": "insufficient_data"}


# ---------------------------------------------------------------- GitHub

def github_source(http, *, reopen=False, transferred=False):
    t_close = T0 + timedelta(days=2)
    events = [{"id": 501, "event": "labeled", "label": {"name": "priority:high"}, "created_at": iso(T0 + timedelta(days=1))},
              {"id": 502, "event": "closed", "commit_id": "aaaa", "created_at": iso(t_close)}]
    if reopen:
        events.append({"id": 503, "event": "reopened", "created_at": iso(T0 + timedelta(days=4))})
    if transferred:
        events.append({"id": 504, "event": "transferred", "created_at": iso(T0 + timedelta(days=5))})
    issue = {"id": 8042, "number": 5, "state": "open" if reopen else "closed", "labels": [{"name": "priority:high"}],
             "created_at": iso(T0), "updated_at": iso(T0 + timedelta(days=4 if reopen else 2))}
    pr = {"id": 8043, "number": 6, "state": "open", "labels": [], "pull_request": {}, "created_at": iso(T0),
          "updated_at": iso(T0)}
    commit = {"sha": "aaaa", "author": {"id": 601}, "commit": {"committer": {"date": iso(T0 + timedelta(days=1, hours=12))}}}
    http.route("/repos/demo-org/demo-repo", lambda p: {"id": 41, "full_name": "demo-org/demo-repo"})
    http.route("/repos/demo-org/demo-repo/issues", lambda p: [issue, pr])
    http.route("/repos/demo-org/demo-repo/issues/5", lambda p: issue)
    http.route("/repos/demo-org/demo-repo/issues/5/events", lambda p: events)
    http.route("/repos/demo-org/demo-repo/issues/6/events", lambda p: [])
    http.route("/repos/demo-org/demo-repo/commits", lambda p: [commit])
    http.route("/user/601", lambda p: {"id": 601, "created_at": iso(T0 - timedelta(days=400))})
    return issue


def github_adapter(http):
    return GitHubRepositoryAdapter(http, T, "demo", "demo-org", "demo-repo", "41", GH_REV,
                                   {"open": IssueStatus.OPEN, "closed": IssueStatus.CLOSED},
                                   {"priority:high": IssuePriority.HIGH}, base_url="https://api.github.example",
                                   history_since=ATTESTED)


def test_github_issue_history_resolution_and_resolvers_query(tmp_path):
    mapping = WorkflowMapping(EntityId.parse(T, REPO), GH_REV, {"open": IssueStatus.OPEN, "closed": IssueStatus.CLOSED},
                              {"priority:high": IssuePriority.HIGH})
    ledger, m = ledger_and_maintenance(tmp_path, [mapping])
    http = FakeHttp()
    github_source(http)
    runner = SyncRunner(m, github_adapter(http), T)
    runner.sync_incremental()
    runner.reconcile("a")
    resolvers = IssueResolversQuery("github:demo:issue:8042")
    before = evaluate_at(ledger, resolvers, T0 + timedelta(days=1))
    after = evaluate_at(ledger, resolvers, T0 + timedelta(days=3))
    assert before == {"status": "exact", "rows": []}
    assert [(r["commit_id"], r["author_id"]) for r in after["rows"]] == [("github:demo:commit:41:aaaa",
                                                                         "github:demo:account:601")]
    count = CountOpenHighPriorityQuery(REPO)
    # Before labeling the open issue's priority is MISSING, and B0 abstains rather than guessing.
    assert evaluate_at(ledger, count, T0 + timedelta(hours=12)) == {"status": "insufficient_data"}
    assert evaluate_at(ledger, count, T0 + timedelta(days=1, hours=1))["visible_count"] == 1
    assert evaluate_at(ledger, count, T0 + timedelta(days=3))["visible_count"] == 0   # closed


def test_github_reopen_ends_the_resolution_episode(tmp_path):
    ledger, m = ledger_and_maintenance(tmp_path)
    http = FakeHttp()
    github_source(http, reopen=True)
    runner = SyncRunner(m, github_adapter(http), T)
    runner.sync_incremental()
    runner.reconcile("a")
    resolvers = IssueResolversQuery("github:demo:issue:8042")
    assert len(evaluate_at(ledger, resolvers, T0 + timedelta(days=3))["rows"]) == 1
    assert evaluate_at(ledger, resolvers, T0 + timedelta(days=5))["rows"] == []


def test_github_uninterpretable_history_is_dead_lettered(tmp_path):
    ledger, m = ledger_and_maintenance(tmp_path)
    http = FakeHttp()
    github_source(http, transferred=True)
    runner = SyncRunner(m, github_adapter(http), T)
    assert runner.reconcile("a").status == "not_certified"
    assert runner.dead_letters()[0]["record_key"] == "github:demo:issue:8042"


def test_github_webhook_refresh_by_number(tmp_path):
    ledger, m = ledger_and_maintenance(tmp_path)
    http = FakeHttp()
    issue = github_source(http)
    adapter = github_adapter(http)
    runner = SyncRunner(m, adapter, T)
    runner.reconcile("a")
    secret = b"synthetic-secret"
    receiver = WebhookReceiver(runner, secret, github_keys(adapter))
    body = json.dumps({"action": "edited", "issue": issue}).encode()
    sig = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    out = receiver.handle({"X-Hub-Signature-256": sig, "X-GitHub-Delivery": "g1"}, body)
    assert out.status == 202
    assert receiver.handle({"X-Hub-Signature-256": sig}, body).status == 400


# ---------------------------------------------------------------- SQL and REST ownership

def test_sql_ownership_incremental_reconcile_and_time_basis(tmp_path):
    db = tmp_path / "owners.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE service_owners (id INTEGER PRIMARY KEY, service_id TEXT, owner_id TEXT, "
                 "valid_from TEXT, valid_to TEXT, updated_at TEXT)")
    conn.executemany("INSERT INTO service_owners VALUES (?, ?, ?, ?, ?, ?)", [
        (1, "svc:pay", "team:a", "2026-01-01T00:00:00+00:00", None, "2026-03-01T00:00:00+00:00"),
        (2, "svc:search", "team:b", None, None, "2026-03-01T00:00:00+00:00")])
    conn.commit()
    conn.close()
    ledger, m = ledger_and_maintenance(tmp_path)
    adapter = SqlOwnershipAdapter("sql:owners", "service-owners", connect=lambda: sqlite3.connect(db), page_size=1)
    runner = SyncRunner(m, adapter, T)
    report = runner.sync_incremental()
    assert (report.applied, report.pages) == (2, 3)
    bases = {d.fields.service_id: d.time_basis for row in [1, 2]
             for d in adapter.fetch(f"sql:owners:ownership:{row}")[0].drafts}
    assert bases == {"svc:pay": TimeBasis.EFFECTIVE, "svc:search": TimeBasis.OBSERVED}
    assert runner.sync_incremental().applied == 0   # cursor resumes after the last row
    conn = sqlite3.connect(db)
    conn.execute("UPDATE service_owners SET owner_id = 'team:c', updated_at = '2026-03-02T00:00:00+00:00' WHERE id = 1")
    conn.execute("DELETE FROM service_owners WHERE id = 2")
    conn.commit()
    conn.close()
    assert runner.sync_incremental().applied == 1
    out = runner.reconcile("a")
    assert out.status == "applied" and out.applied == 1        # deletion discovered
    with pytest.raises(ValueError):
        SqlOwnershipAdapter("sql:x", "s", connect=lambda: None, table="owners; DROP TABLE x")


def test_rest_ownership_paginates_and_permissions_become_policy_epochs(tmp_path):
    http = FakeHttp()
    pages = {"": {"items": [{"id": "1", "service": "svc:a", "owner": "team:a", "updated_at": "2026-03-01T00:00:00Z",
                             "effective_from": "2026-01-01T00:00:00Z"}], "next_page_token": "p2"},
             "p2": {"items": [{"id": "2", "service": "svc:b", "owner": "team:b", "updated_at": "2026-03-02T00:00:00Z"},
                              {"id": "3", "service": "svc:c", "updated_at": "2026-03-02T00:00:00Z"}],
                    "next_page_token": None}}
    http.route("/v1/ownerships", lambda p: pages[p.get("page_token", "")])
    ledger, m = ledger_and_maintenance(tmp_path)
    adapter = RestOwnershipAdapter("rest:owners", "owners", transport=http)
    runner = SyncRunner(m, adapter, T)
    report = runner.sync_incremental()
    assert (report.applied, report.dead_lettered, report.pages) == (2, 1, 2)   # row 3 lacks an owner
    assert m.scope_status(T, "rest:owners", "owners")["status"] in ("unknown_change", "gap")
    assert runner.sync_permissions({"rest:owners:service:svc:a"})["policy_epoch"] == 1
    assert runner.sync_permissions({"rest:owners:service:svc:a"}) is None       # unchanged: no new epoch
    assert runner.sync_permissions(set())["policy_epoch"] == 2


@pytest.mark.parametrize("first,second", [([], ["doc"]), (["doc"], [])])
def test_recurring_permissions_and_stale_observations(tmp_path, first, second):
    from tide.store import LedgerIntegrityError, IdempotencyConflict

    ledger, maintenance = ledger_and_maintenance(tmp_path)
    def publish(resources, **kwargs):
        return maintenance.publish_permission_snapshot(T, "source", "scope", resources, **kwargs)

    assert publish(first)["policy_epoch"] == 1
    with ledger.read_view(T) as view:
        pin = view.fence()
    assert publish(second, expected=pin, event_id="mutation")["policy_epoch"] == 2
    assert publish(first)["policy_epoch"] == 3
    assert publish(first) is None
    assert publish(second, expected=pin, event_id="mutation") == {"status": "duplicate", "policy_epoch": 2}
    with pytest.raises(IdempotencyConflict):
        publish(first, expected=pin, event_id="mutation")
    with pytest.raises(LedgerIntegrityError):
        publish(second, expected=pin, event_id="late")
    with ledger.read_view(T) as view:
        assert view.fence().policy_epoch == 3


def test_parallel_permission_publishers_compare_predecessor(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from tide.store import LedgerIntegrityError

    ledger, maintenance = ledger_and_maintenance(tmp_path)
    with ledger.read_view(T) as view:
        pin = view.fence()
    ready = Barrier(2)
    def publish(identity):
        ready.wait(timeout=5)
        try:
            return maintenance.publish_permission_snapshot(T, "source", "scope", [identity],
                                                          expected=pin, event_id=identity)["status"]
        except LedgerIntegrityError:
            return "stale"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(publish, ("a", "b"))) == ["applied", "stale"]


def test_cursor_failure_rolls_back_policy_and_outbox(tmp_path):
    ledger, maintenance = ledger_and_maintenance(tmp_path)
    with ledger._write() as conn:
        conn.execute("CREATE TRIGGER reject_cursor BEFORE INSERT ON connector_cursors "
                     "BEGIN SELECT RAISE(ABORT, 'unavailable'); END")
    with pytest.raises(sqlite3.IntegrityError):
        maintenance.publish_permission_snapshot(T, "source", "scope", [])
    with ledger.read_view(T) as view:
        assert view.fence().policy_epoch == 0
        assert view.conn.execute("SELECT count(*) FROM policy_changes").fetchone()[0] == 0
        assert view.conn.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


def test_legacy_digest_cursor_requires_authoritative_republication(tmp_path):
    ledger, maintenance = ledger_and_maintenance(tmp_path)
    with ledger._write() as conn:
        conn.execute("INSERT INTO connector_cursors VALUES (?, ?, ?, ?, ?, ?)",
                     (T, "source", "scope", "acl", hashlib.sha256(b"[]").hexdigest(), 1))
    assert maintenance.publish_permission_snapshot(T, "source", "scope", [])["policy_epoch"] == 1
    assert maintenance.publish_permission_snapshot(T, "source", "scope", []) is None
