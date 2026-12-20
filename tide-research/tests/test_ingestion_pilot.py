"""Certified temporal ingestion pilot: GitHub and Jira into the A2 ledger (Phase 2, Workstream 3).

Fake transports only (no network). Each test names the ingestion requirement it checks:
observation-window certification, freshness, out-of-order protection, tombstones, reconciliation
against concurrent refreshes, native source binding, vanished-record classification, missed
synchronization recovery, historical corrections, rejected snapshots, and the R-2 key check.
"""

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import pytest

from issue_examples import result_shape
from test_connectors import (
    GH_REV, JIRA_PRIORITY, JIRA_REV, JIRA_STATUS, P100, REPO, FakeHttp, JiraSource, evaluate_at, hist, iso,
    jira_world, ledger_and_maintenance,
)
from tide.connectors.core import Response, RetryPolicy, SyncRunner, TransientError
from tide.connectors.github import GitHubRepositoryAdapter
from tide.connectors.jira import JiraIssueAdapter, webhook_keys as jira_keys
from tide.connectors.ownership import SqlOwnershipAdapter
from tide.dependencies import LogicalGuard
from tide.evaluator import evaluate
from tide.issue_model import CountOpenHighPriorityQuery, EntityId, IssuePriority, IssueStatus, OpenHighPriorityQuery
from tide.issue_snapshot import WorkflowMapping
from tide.maintenance import EvidenceDraft
from tide.model import AuthorizationContext, Principal, ServiceOwnersQuery, SnapshotPoint
from tide.store import CoverageClaim, Ledger, LedgerIntegrityError, SqliteSnapshotReader

T = "synthetic:tenant"
UTC = timezone.utc
S0 = datetime(2026, 3, 1, tzinfo=UTC)
DAY = timedelta(days=1)
GH_STATUS = {"open": IssueStatus.OPEN, "closed": IssueStatus.CLOSED}
GH_LABELS = {"priority:high": IssuePriority.HIGH}
AUTH = AuthorizationContext(Principal(T, "synthetic:user:analyst"), 0)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def jira(http, project="100", attested=None):
    return JiraIssueAdapter(http, T, "demo", project, "DEMO", JIRA_REV, JIRA_STATUS, JIRA_PRIORITY,
                            base_url="https://jira.example", history_since=attested)


def certification(ledger, relation, key, at, epoch=None):
    with ledger.read_view(T) as view:
        point = SnapshotPoint(at, ledger.head() if epoch is None else epoch)
        return view.certification(relation, key, point), view.certify_fresh(relation, key, point)


def dispositions(ledger):
    conn = ledger._connect()
    try:
        return [r[0] for r in conn.execute("SELECT disposition FROM change_events ORDER BY committed_epoch")]
    finally:
        conn.close()


def one_issue_world(tmp_path, *, attested=None, clock_at=S0 + 10 * DAY):
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    source.put("7", "100", S0, [], "1", "100", S0)
    source.install(http)
    clock = Clock(clock_at)
    runner = SyncRunner(m, jira(http, attested=attested), T, clock=clock)
    return ledger, m, source, http, clock, runner


# ---------------------------------------------------------------- observation window (never infer history)

def test_a_current_state_listing_certifies_only_from_the_observation_period(tmp_path):
    ledger, m, source, http, clock, runner = one_issue_world(tmp_path)
    runner.sync_incremental()
    assert runner.reconcile("r1").status == "applied"
    query = CountOpenHighPriorityQuery(P100)
    # The changelog says issue 7 was open and HIGH since S0, but the connector first observed the project at
    # S0+10d: before that, an issue could have left for an unregistered project or been deleted unseen.
    assert evaluate_at(ledger, query, S0 + 5 * DAY) == {"status": "insufficient_data"}
    assert evaluate_at(ledger, query, S0 + 11 * DAY)["visible_count"] == 1
    cert, _ = certification(ledger, "issue", P100, S0 + 11 * DAY)
    assert {c.valid_from for c in cert.certificates if c.partition_key == P100} == {S0 + 10 * DAY}

    clock.now = S0 + 12 * DAY                       # continuous: a second reconciliation keeps the period
    assert runner.reconcile("r2").status == "applied"
    assert evaluate_at(ledger, query, S0 + 11 * DAY)["visible_count"] == 1

    clock.now = S0 + 15 * DAY                       # any gap restarts it
    m.mark_gap(T, "jira:demo", "project-100", "synthetic feed outage")
    clock.now = S0 + 20 * DAY
    assert runner.reconcile("r3").status == "applied"
    assert evaluate_at(ledger, query, S0 + 16 * DAY) == {"status": "insufficient_data"}
    assert evaluate_at(ledger, query, S0 + 21 * DAY)["visible_count"] == 1
    ledger.close()


def test_an_attested_history_start_is_used_verbatim(tmp_path):
    ledger, m, source, http, clock, runner = one_issue_world(tmp_path, attested=S0 - DAY)
    runner.sync_incremental()
    runner.reconcile("r1")
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), S0 + 5 * DAY)["visible_count"] == 1
    ledger.close()


# ---------------------------------------------------------------- freshness

def test_freshness_is_versioned_and_separate_from_certification(tmp_path):
    ledger, m, source, http, clock, runner = one_issue_world(tmp_path)
    runner.reconcile("r1")                                   # read start S0+10d
    first_epoch = ledger.head()
    cert, fresh = certification(ledger, "issue", P100, S0 + 10 * DAY)
    assert cert.certified and cert.freshness_tracked and cert.fresh_through == S0 + 10 * DAY and fresh
    cert, fresh = certification(ledger, "issue", P100, S0 + 11 * DAY)
    assert cert.certified and not fresh                      # certified interval is open, but no feed ran since

    clock.now = S0 + 12 * DAY
    runner.sync_incremental()                                # a feed pass that reached its end
    cert, fresh = certification(ledger, "issue", P100, S0 + 11 * DAY)
    assert cert.fresh_through == S0 + 12 * DAY and fresh
    old, _ = certification(ledger, "issue", P100, S0 + 11 * DAY, epoch=first_epoch)
    assert old.fresh_through == S0 + 10 * DAY                # transaction-time versioned
    with ledger.read_view(T) as view:
        heads = view.fence()
    assert heads.coverage_generation == m.fence(T).coverage_generation   # freshness never bumps coverage

    m.mark_gap(T, "jira:demo", "project-100", "synthetic gap")
    clock.now = S0 + 13 * DAY
    runner.sync_incremental()                                # a pass on an uncertified scope records nothing
    cert, fresh = certification(ledger, "issue", P100, S0 + 11 * DAY)
    assert not cert.certified and not fresh and cert.fresh_through == S0 + 12 * DAY
    ledger.close()


def test_direct_claims_have_no_feed_and_no_freshness(tmp_path):
    ledger = Ledger(tmp_path / "d.db", synchronous="NORMAL")
    ledger.restore(T, [], head_epoch=1, coverage=[CoverageClaim("ownership", "svc:a", True)], unit_id="boot")
    cert, fresh = certification(ledger, "ownership", "svc:a", S0)
    assert cert.certified and not cert.freshness_tracked and fresh
    ledger.close()


# ---------------------------------------------------------------- out-of-order deliveries and tombstones

def _stalling_issue_route(source, http, issue_id, read_old, release):
    calls = []

    def handler(params):
        calls.append(1)
        body = source.issues.get(issue_id)
        body = None if body is None else json.loads(json.dumps(body))
        if len(calls) == 1:                     # the slow reader saw the OLD state, then stalls
            read_old.set()
            release.wait(10)
        return body if body is not None else Response(404, {"errorMessages": ["not found"]})
    http.route(f"/rest/api/3/issue/{issue_id}", handler)


def test_a_slow_refresh_never_overwrites_a_newer_one(tmp_path):
    ledger, m, source, http, clock, runner = one_issue_world(tmp_path, attested=S0 - DAY)
    runner.sync_incremental()
    runner.reconcile("r1")
    # An intermediate state (priority lowered at S0+2d) that no delivery has applied yet: the slow
    # reader sees it, so only observation order (not event dedupe) can keep it from landing last.
    lowered = S0 + 2 * DAY
    source.put("7", "100", S0, [hist("20", lowered, ("priority", "100", "300"))], "1", "300", lowered)
    read_old, release = threading.Event(), threading.Event()
    _stalling_issue_route(source, http, "7", read_old, release)
    slow = threading.Thread(target=runner.refresh, args=("jira:demo:issue:7",))
    slow.start()
    assert read_old.wait(10)
    closed = S0 + 3 * DAY
    source.put("7", "100", S0, [hist("20", lowered, ("priority", "100", "300")),
                                hist("30", closed, ("status", "1", "9"))], "9", "300", closed)
    assert runner.refresh("jira:demo:issue:7").applied == 1        # newer ticket, applied first
    release.set()
    slow.join(10)
    assert dispositions(ledger)[-1] == "stale_not_applied"
    # the newer state stands: HIGH until S0+2d, then LOW (and closed at S0+3d)
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), S0 + DAY)["visible_count"] == 1
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), S0 + 4 * DAY)["visible_count"] == 0
    conn = ledger._connect()
    try:
        closed_versions = conn.execute("SELECT COUNT(*) FROM fact_versions WHERE tx_to IS NULL AND "
                                       "fields LIKE '%\"9\"%'").fetchone()[0]
    finally:
        conn.close()
    assert closed_versions == 1                                    # the CLOSED version is open in the ledger
    assert m.scope_status(T, "jira:demo", "project-100")["status"] == "complete"
    ledger.close()


def test_a_confirmed_deletion_is_a_tombstone_an_older_upsert_cannot_resurrect(tmp_path):
    ledger, m, source, http, clock, runner = one_issue_world(tmp_path, attested=S0 - DAY)
    runner.sync_incremental()
    runner.reconcile("r1")
    # An intermediate state (priority lowered at S0+2d) that no delivery has applied yet: the slow
    # reader sees it, so only observation order (not event dedupe) can keep it from landing last.
    lowered = S0 + 2 * DAY
    source.put("7", "100", S0, [hist("20", lowered, ("priority", "100", "300"))], "1", "300", lowered)
    read_old, release = threading.Event(), threading.Event()
    _stalling_issue_route(source, http, "7", read_old, release)
    slow = threading.Thread(target=runner.refresh, args=("jira:demo:issue:7",))
    slow.start()
    assert read_old.wait(10)
    del source.issues["7"]
    deleted_key = jira_keys(jira(http))({"webhookEvent": "jira:issue_deleted", "issue": {"id": "7"}})[0]
    assert deleted_key == "jira:demo:issue:7#deleted"
    assert runner.refresh(deleted_key).applied == 1                  # signed deletion + 404: confirmed
    release.set()
    slow.join(10)
    assert dispositions(ledger)[-1] == "stale_not_applied"
    assert m.source_observation(T, "jira:demo", "jira:demo:issue:7")["deleted"] == 1
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), S0 + DAY)["visible_count"] == 0
    ledger.close()


def test_an_unconfirmed_404_on_refresh_is_an_unknown_change_not_a_deletion(tmp_path):
    ledger, m, source, http, clock, runner = one_issue_world(tmp_path, attested=S0 - DAY)
    runner.sync_incremental()
    runner.reconcile("r1")
    del source.issues["7"]
    assert runner.refresh("jira:demo:issue:7").status == "unknown_change"
    assert m.scope_status(T, "jira:demo", "project-100")["status"] == "unknown_change"
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), S0 + DAY) == {"status": "insufficient_data"}
    ledger.close()


def test_reconciliation_keeps_records_observed_after_its_listing_started(tmp_path):
    ledger, m, source, http, clock, runner = one_issue_world(tmp_path, attested=S0 - DAY)
    other = SyncRunner(m, jira(http, attested=S0 - DAY), T, clock=clock)
    runner.sync_incremental()
    runner.reconcile("r1")
    search, fired = http.routes["/rest/api/3/search"], []

    def listing_with_concurrent_refreshes(params):
        body = search(params)                    # the listing's view: before the changes below
        if "ORDER BY id" in params["jql"] and not fired:
            fired.append(1)
            closed = S0 + 3 * DAY
            source.put("7", "100", S0, [hist("30", closed, ("status", "1", "9"))], "9", "100", closed)
            source.put("9", "100", S0 + 2 * DAY, [], "1", "100", S0 + 2 * DAY)
            source.install(http)
            other.refresh("jira:demo:issue:7")
            other.refresh("jira:demo:issue:9")
        return body
    http.route("/rest/api/3/search", listing_with_concurrent_refreshes)
    assert runner.reconcile("r2").status == "applied"             # issue 9 is not a false "omitted" gap
    rows = evaluate_at(ledger, OpenHighPriorityQuery(P100), S0 + 4 * DAY)["rows"]
    assert [r["issue_id"] for r in rows] == ["jira:demo:issue:9"]   # 7 stays closed, 9 stays
    ledger.close()


# ---------------------------------------------------------------- GitHub: native binding and vanished records

class GitHubFake:
    """A repository served under its CURRENT full name; old names redirect (GitHub's rename behaviour)."""

    def __init__(self, full_name="demo-org/demo-repo", repo_id=41):
        self.full_name, self.repo_id = full_name, repo_id
        self.aliases: dict[str, str] = {}
        self.issues: dict[int, dict] = {}
        self.events: dict[int, list] = {}
        self.forced: dict[int, Response] = {}
        self.calls: list[str] = []

    def add_issue(self, number, issue_id, *, labeled_at=S0 + timedelta(hours=1), state="open"):
        self.issues[number] = {"id": issue_id, "number": number, "state": state,
                               "labels": [{"name": "priority:high"}], "created_at": iso(S0),
                               "updated_at": iso(labeled_at)}
        self.events[number] = [{"id": 900 + number, "event": "labeled", "label": {"name": "priority:high"},
                                "created_at": iso(labeled_at)}]

    def __call__(self, method, url, headers, params):
        self.calls.append(url)
        parsed = urlparse(url)
        if parsed.netloc != "api.github.example":
            return Response(599, {"message": "foreign host contacted"})
        parts = parsed.path.strip("/").split("/")
        if parts[0] == "user":
            return Response(200, {"id": int(parts[1]), "created_at": iso(S0 - 400 * DAY)})
        name = "/".join(parts[1:3])
        if name in self.aliases and len(parts) == 3:
            return Response(301, {}, {"location": self.aliases[name]})
        if name != self.full_name:
            return Response(404, {"message": "Not Found"})
        rest = parts[3:]
        repo_url = f"https://api.github.example/repos/{self.full_name}"
        if not rest:
            return Response(200, {"id": self.repo_id, "full_name": self.full_name})
        if rest == ["issues"]:
            return Response(200, [{**i, "repository_url": repo_url} for i in self.issues.values()])
        if rest == ["commits"]:
            return Response(200, [])
        number = int(rest[1])
        if len(rest) == 3:
            return Response(200, self.events.get(number, []))
        if number in self.forced:
            return self.forced[number]
        if number not in self.issues:
            return Response(404, {"message": "Not Found"})
        return Response(200, {**self.issues[number], "repository_url": repo_url})


def github_world(tmp_path, fake, *, attested=S0 - DAY):
    mapping = WorkflowMapping(EntityId.parse(T, REPO), GH_REV, GH_STATUS, GH_LABELS)
    ledger, m = ledger_and_maintenance(tmp_path, [mapping])
    adapter = GitHubRepositoryAdapter(fake, T, "demo", "demo-org", "demo-repo", "41", GH_REV, GH_STATUS, GH_LABELS,
                                      base_url="https://api.github.example", history_since=attested)
    runner = SyncRunner(m, adapter, T, clock=Clock(S0 + 10 * DAY), retry=RetryPolicy(max_attempts=1))
    return ledger, m, adapter, runner


def gh_count(ledger, at):
    return evaluate_at(ledger, CountOpenHighPriorityQuery(REPO), at)


def test_github_binding_follows_a_rename_and_refuses_a_recreated_repository(tmp_path):
    fake = GitHubFake()
    fake.add_issue(5, 8042)
    ledger, m, adapter, runner = github_world(tmp_path, fake)
    assert runner.reconcile("r1").status == "applied"
    before = ledger.head()
    fake.full_name = "demo-org/renamed"                                     # renamed: same native id
    fake.aliases["demo-org/demo-repo"] = "https://api.github.example/repos/demo-org/renamed"
    report = runner.reconcile("r2")
    assert report.status == "applied" and report.applied == 0               # identities unchanged
    assert adapter.repo_path == "/repos/demo-org/renamed"
    assert gh_count(ledger, S0 + 2 * DAY)["visible_count"] == 1
    assert ledger.head() > before

    fake.full_name, fake.aliases = "demo-org/demo-repo", {}                 # deleted and recreated: new native id
    fake.repo_id = 99
    assert runner.reconcile("r3").status == "listing_failed"
    assert m.scope_status(T, "github:demo", "repository-41")["status"] == "gap"
    assert runner.sync_incremental().status == "binding_mismatch"
    assert gh_count(ledger, S0 + 2 * DAY) == {"status": "insufficient_data"}
    ledger.close()


def test_github_redirects_never_leave_the_configured_api_origin(tmp_path):
    fake = GitHubFake()
    fake.add_issue(5, 8042)
    fake.aliases["demo-org/demo-repo"] = "https://attacker.example/repos/x/y"
    fake.full_name = "demo-org/elsewhere"
    ledger, m, adapter, runner = github_world(tmp_path, fake)
    assert runner.reconcile("r1").status == "listing_failed"
    assert not any("attacker.example" in url for url in fake.calls)
    ledger.close()


def test_github_vanished_issue_classification(tmp_path):
    fake = GitHubFake()
    for number, native in ((5, 8042), (6, 8043), (7, 8044), (8, 8045)):
        fake.add_issue(number, native)
    ledger, m, adapter, runner = github_world(tmp_path, fake)
    assert runner.reconcile("r1").status == "applied"
    assert gh_count(ledger, S0 + 2 * DAY)["visible_count"] == 4
    assert m.source_observation(T, "github:demo", "github:demo:issue:8042")["locator"] == "5"

    # 410 Gone: deleted from a repository the caller can read -> deletion.
    fake.forced[5] = Response(410, {"message": "This issue was deleted"})
    del fake.issues[5]
    assert runner.reconcile("r2").status == "applied"
    assert gh_count(ledger, S0 + 2 * DAY)["visible_count"] == 3

    # 404: deleted or transferred where the caller cannot read -> not certified, nothing deleted.
    fake.forced[6] = Response(404, {"message": "Not Found"})
    del fake.issues[6]
    assert runner.reconcile("r3").status == "not_certified"
    assert gh_count(ledger, S0 + 2 * DAY) == {"status": "insufficient_data"}
    runner.resolve_vanished("github:demo:issue:8043", "deleted", note="admin confirmed deletion")
    assert runner.reconcile("r4").status == "applied"
    assert gh_count(ledger, S0 + 2 * DAY)["visible_count"] == 2

    # 301: transferred; GitHub documents no identity or history guarantee -> not certified until resolved.
    fake.forced[7] = Response(301, {}, {"location": "https://api.github.example/repos/demo-org/other/issues/1"})
    del fake.issues[7]
    assert runner.reconcile("r5").status == "not_certified"
    moved = S0 + 5 * DAY
    runner.resolve_vanished("github:demo:issue:8044", "departed", departed_at=moved)
    assert runner.reconcile("r6").status == "applied"
    assert gh_count(ledger, moved - timedelta(hours=1))["visible_count"] == 2    # history here is kept
    assert gh_count(ledger, moved + timedelta(hours=1))["visible_count"] == 1    # nothing asserted after it
    assert runner.reconcile("r7").status == "applied"                          # the resolution keeps applying

    # Still readable here but missing from the listing -> the listing is inconsistent: not certified.
    listed = fake.issues.pop(8)
    fake.forced[8] = Response(200, {**listed, "repository_url": "https://api.github.example/repos/demo-org/demo-repo"})
    assert runner.reconcile("r8").status == "not_certified"
    ledger.close()


# ---------------------------------------------------------------- ownership: single-service scopes

def owners_db(tmp_path, rows):
    db = tmp_path / "owners.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE service_owners (id INTEGER PRIMARY KEY, service_id TEXT, owner_id TEXT, "
                 "valid_from TEXT, valid_to TEXT, updated_at TEXT)")
    conn.executemany("INSERT INTO service_owners VALUES (?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()
    return db


def owners_at(ledger, service, at):
    point = SnapshotPoint(at, ledger.head())
    snapshot = SqliteSnapshotReader(ledger)(tenant=T, query=ServiceOwnersQuery(service), point=point)
    return result_shape(evaluate(ServiceOwnersQuery(service), snapshot, AUTH, lambda c, r: True,
                                 requested_point=point))


def sql_exec(db, sql, *args):
    conn = sqlite3.connect(db)
    conn.execute(sql, args)
    conn.commit()
    conn.close()


def test_single_service_scopes_tell_a_moved_row_from_a_deleted_one(tmp_path):
    db = owners_db(tmp_path, [(1, "svc:a", "team:x", "2026-01-01T00:00:00+00:00", None, "2026-02-01T00:00:00+00:00"),
                              (2, "svc:a", "team:y", "2026-01-01T00:00:00+00:00", None, "2026-02-01T00:00:00+00:00")])
    ledger, m = ledger_and_maintenance(tmp_path)
    clock = Clock(S0)
    connect = lambda: sqlite3.connect(db)
    ra = SyncRunner(m, SqlOwnershipAdapter("sql:owners", "svc-a", "svc:a", connect=connect), T, clock=clock)
    rb = SyncRunner(m, SqlOwnershipAdapter("sql:owners", "svc-b", "svc:b", connect=connect), T, clock=clock)
    assert ra.reconcile("1").status == rb.reconcile("1").status == "applied"
    assert sorted(r["owner_id"] for r in owners_at(ledger, "svc:a", S0 + DAY)["rows"]) == ["team:x", "team:y"]

    sql_exec(db, "UPDATE service_owners SET service_id = 'svc:b', updated_at = '2026-02-02T00:00:00+00:00' WHERE id = 1")
    sql_exec(db, "DELETE FROM service_owners WHERE id = 2")
    clock.now = S0 + DAY
    assert ra.reconcile("2").status == "applied"
    assert [a["kind"] for a in m.move_audit(T)] == ["moved_out"]                 # row 1 left svc:a
    assert m.scope_status(T, "sql:owners", "svc-b")["status"] == "gap"          # its arrival was never reported
    assert owners_at(ledger, "svc:b", S0 + 2 * DAY) == {"status": "insufficient_data"}
    assert rb.reconcile("2").status == "applied"
    assert [r["owner_id"] for r in owners_at(ledger, "svc:b", S0 + 2 * DAY)["rows"]] == ["team:x"]
    assert owners_at(ledger, "svc:a", S0 + 2 * DAY)["rows"] == []                # row 2 deleted, exact empty
    ledger.close()


# ---------------------------------------------------------------- missed synchronization and corrections

def test_a_feed_outage_shows_as_staleness_and_recovery_needs_no_cursor(tmp_path):
    ledger, m, source, http, clock, runner = one_issue_world(tmp_path)
    runner.sync_incremental()
    runner.reconcile("r1")
    closed = S0 + 11 * DAY
    source.put("7", "100", S0, [hist("30", closed, ("status", "1", "9"))], "9", "100", closed)
    source.put("8", "100", S0 + 11 * DAY, [], "1", "100", S0 + 11 * DAY)
    search = http.routes["/rest/api/3/search"]
    http.route("/rest/api/3/search", lambda p: Response(503, {}))
    runner.retry = RetryPolicy(max_attempts=2, sleep=lambda s: None)
    clock.now = S0 + 12 * DAY
    with pytest.raises(TransientError):
        runner.sync_incremental()
    cert, fresh = certification(ledger, "issue", P100, S0 + 11.5 * DAY)
    assert cert.certified and not fresh                    # the stale answer is visible as stale

    conn = ledger._connect()                               # the cursor is lost as well
    conn.execute("DELETE FROM connector_cursors WHERE name = 'changes'")
    conn.close()
    source.install(http)
    clock.now = S0 + 13 * DAY
    report = runner.sync_incremental()
    assert report.applied == 2
    assert runner.sync_incremental().applied == 0          # a second pass re-reads and dedupes
    cert, fresh = certification(ledger, "issue", P100, S0 + 12 * DAY)
    assert fresh and evaluate_at(ledger, CountOpenHighPriorityQuery(P100), S0 + 12 * DAY)["visible_count"] == 1
    ledger.close()


def test_an_effective_time_correction_is_applied_and_the_old_belief_stays_queryable(tmp_path):
    db = owners_db(tmp_path, [(1, "svc:a", "team:x", "2026-02-01T00:00:00+00:00", None, "2026-02-01T00:00:00+00:00")])
    ledger, m = ledger_and_maintenance(tmp_path)
    adapter = SqlOwnershipAdapter("sql:owners", "svc-a", "svc:a", datetime(2025, 1, 1, tzinfo=UTC),
                                  connect=lambda: sqlite3.connect(db))   # attested: the table is the full record
    runner = SyncRunner(m, adapter, T, clock=Clock(S0))
    runner.reconcile("1")
    jan20 = datetime(2026, 1, 20, tzinfo=UTC)
    assert owners_at(ledger, "svc:a", jan20)["rows"] == []
    before = ledger.head()
    sql_exec(db, "UPDATE service_owners SET valid_from = '2026-01-15T00:00:00+00:00', "
                 "updated_at = '2026-02-10T00:00:00+00:00' WHERE id = 1")
    assert runner.sync_incremental().applied == 1
    assert [r["owner_id"] for r in owners_at(ledger, "svc:a", jan20)["rows"]] == ["team:x"]
    point = SnapshotPoint(jan20, before)                   # transaction time: what was believed before
    snapshot = SqliteSnapshotReader(ledger)(tenant=T, query=ServiceOwnersQuery("svc:a"), point=point)
    old = result_shape(evaluate(ServiceOwnersQuery("svc:a"), snapshot, AUTH, lambda c, r: True, requested_point=point))
    assert old["rows"] == []
    ledger.close()


def test_a_snapshot_that_rewrites_a_stored_version_decertifies_instead_of_raising(tmp_path):
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    source.put("7", "100", S0, [hist("11", S0 + 2 * DAY, ("priority", "300", "100"))], "1", "100", S0 + 2 * DAY)
    source.install(http)
    runner = SyncRunner(m, jira(http, attested=S0 - DAY), T, clock=Clock(S0 + 10 * DAY))
    assert runner.reconcile("r1").status == "applied"
    # The same history entry id now carries another time: version ids collide with other content (L1).
    source.put("7", "100", S0, [hist("11", S0 + 3 * DAY, ("priority", "300", "100"))], "1", "100", S0 + 3 * DAY)
    source.install(http)
    assert runner.reconcile("r2").status == "rejected"
    assert m.scope_status(T, "jira:demo", "project-100")["status"] == "gap"
    assert evaluate_at(ledger, CountOpenHighPriorityQuery(P100), S0 + 5 * DAY) == {"status": "insufficient_data"}
    ledger.close()


# ---------------------------------------------------------------- R-2: full canonical key on install and evict

def test_install_and_evict_compare_the_full_canonical_key(tmp_path, monkeypatch):
    import tide.maintenance as maintenance
    ledger, m = ledger_and_maintenance(tmp_path)
    monkeypatch.setattr(maintenance, "evidence_id", lambda tenant, key: "f" * 32)   # force an index collision
    guard = (LogicalGuard("ownership", "service_id", "svc:a"),)
    fence = m.fence(T)
    assert m.install(fence, EvidenceDraft(T, "key-a", {"rows": []}, (), (), guard, fence.data_epoch)) == "installed"
    with pytest.raises(LedgerIntegrityError):
        m.install(fence, EvidenceDraft(T, "key-b", {"rows": ["other"]}, (), (), guard, fence.data_epoch))
    assert m.lookup(T, "key-a").result == {"rows": []}            # the first entry is intact
    assert m.evict(T, "key-b") is False and m.lookup(T, "key-a") is not None
    assert m.evict(T, "key-a") is True and m.lookup(T, "key-a") is None
    ledger.close()
