"""A2 lifecycle and failure injection, driven through the connectors (Phase 2, Workstream 4).

Each test starts from source changes (fake Jira and GitHub transports, no network), lets the SyncRunner
ingest them, and checks what happens to cached answers: which evidence is dirtied, by which guard, and
that every entry ``reusable`` would still serve equals a fresh B0 evaluation (I1/I4, ``Cache.check``).

Evidence is installed by a test-only A1 stand-in with the four provisional C-09 guards of the
independent oracle (``tide_oracle.guards``, G-1..G-4), the ``issue`` wildcard included: they stay until
P-14 and C-09 are settled. The invalidation log keeps the first hit per entry (often a record
dependency), so tests that name a guard also install a guard-only probe (``Cache.probe``: the targeted
guards, no wildcard, no record dependencies; test-only) to show which targeted guard alone catches the
change. Production entries always carry all four.

Covered: renames (Jira project key, GitHub repository), project and repository moves, source deletion,
mapping changes, historical corrections, absent joins (including a commit the incremental feed cannot
see), exact empty results, concurrent ingestion, restore, and policy lineage rotation.
"""

import json
import threading
from datetime import timedelta

import pytest

from issue_examples import result_shape
from test_connectors import (
    ATTESTED, GH_REV, JIRA_PRIORITY, JIRA_STATUS, P100, P200, REPO, FakeHttp, JiraSource, github_adapter,
    github_source, hist, iso, jira_world, ledger_and_maintenance,
)
from test_ingestion_pilot import DAY, GH_LABELS, GH_STATUS, S0, Clock, GitHubFake, github_world, jira
from test_maintenance_a2 import witnessed
from tide.connectors.core import Response, SyncRunner
from tide.connectors.jira import JiraIssueAdapter
from tide.dependencies import TIME_BASIS, UNSCOPED, WILDCARD, LogicalGuard
from tide.evaluator import evaluate
from tide.issue_model import (
    CountOpenHighPriorityQuery, EntityId, IssuePriority, IssueResolversQuery, OpenHighPriorityQuery,
)
from tide.issue_snapshot import WorkflowMapping
from tide.maintenance import EvidenceDraft, Maintenance, evidence_id
from tide.model import AuthorizationContext, Principal, SnapshotPoint
from tide.ops import backup, restore, verify
from tide.store import IdempotencyConflict, Ledger, SqliteIssueSnapshotReader
from tide.store_codec import canonical

T = "synthetic:tenant"
PRINCIPAL = Principal(T, "synthetic:user:analyst")
ISSUE = "github:demo:issue:8042"


def count(project):
    return CountOpenHighPriorityQuery(project)


def four_guards(query, *, targeted_only=False):
    """The oracle's provisional C-09 guards (G-1..G-4), generated from the bound query only. Relation
    wildcards use the r2 §9.4 spelling ``(relation, *, *)`` (R-9)."""
    if isinstance(query, (CountOpenHighPriorityQuery, OpenHighPriorityQuery)):
        targeted = (LogicalGuard("issue", "project_id", query.project_id),
                    LogicalGuard("issue", "project_id", UNSCOPED),
                    LogicalGuard("issue", TIME_BASIS, "observed"))
        return targeted if targeted_only else targeted + (LogicalGuard("issue", WILDCARD, WILDCARD),)  # G-4
    assert isinstance(query, IssueResolversQuery)
    return (LogicalGuard("issue", "issue_id", query.issue_id), LogicalGuard("resolves", "issue_id", query.issue_id),
            LogicalGuard("commit_with_author", WILDCARD, WILDCARD), LogicalGuard("author", WILDCARD, WILDCARD))


class Cache:
    """A1 stand-in: fresh B0 answers, installed under the read fence with the four guards."""

    def __init__(self, ledger, m):
        self.ledger, self.m = ledger, m
        self.reader = SqliteIssueSnapshotReader(ledger)
        self.entries: dict[str, tuple[object, object]] = {}

    def fresh(self, query, at, epoch=None):
        point = SnapshotPoint(at, self.ledger.head() if epoch is None else epoch)
        snapshot, fence = self.reader.snapshot_and_fence(tenant=T, query=query, point=point)
        result = evaluate(query, snapshot, AuthorizationContext(PRINCIPAL, fence.policy_epoch), lambda c, r: True,
                          requested_point=point,
                          requested_mapping=snapshot.mapping.identity if snapshot.mapping else None)
        return json.loads(canonical(result_shape(result))), fence

    def _install(self, key, query, at, guards, dependencies):
        epoch = self.ledger.head()        # read BEFORE the view opens: a commit may land in between
        shape, fence = self.fresh(query, at, epoch)
        self.entries[key] = (query, at)
        # compile_epoch is the known epoch actually evaluated: install refuses it if below the fence's data epoch.
        return self.m.install(fence, EvidenceDraft(T, key, shape, (), dependencies(shape), guards, epoch))

    def install(self, key, query, at):
        return self._install(key, query, at, four_guards(query), witnessed)

    def probe(self, key, query, at):
        """Test-only: the targeted guards alone, no record dependencies (see the module docstring)."""
        return self._install(key, query, at, four_guards(query, targeted_only=True), lambda shape: ())

    def state(self, key):
        record = self.m.lookup(T, key)
        return None if record is None else record.state

    def served(self, key):
        record = self.m.reusable(T, key)
        return None if record is None else record.result

    def fired(self, key):
        """Invalidation details recorded for one entry (e.g. 'issue.project_id=<P>')."""
        eid = evidence_id(T, key)
        return {i["detail"] for i in self.m.invalidations(T) if i["evidence_id"] == eid}

    def check(self):
        """I1/I4: every entry reuse would serve equals a fresh evaluation now. Returns how many are served."""
        served = 0
        for key, (query, at) in self.entries.items():
            record = self.m.reusable(T, key)
            if record is not None:
                served += 1
                assert record.result == self.fresh(query, at)[0], key
        return served


def jira_pair(tmp_path, *, clock_at=S0 + 10 * DAY):
    """Issue 7 open and HIGH in project 100 since S0; projects 100 and 200 reconciled (attested history)."""
    ledger, m = jira_world(tmp_path)
    source, http = JiraSource(), FakeHttp()
    source.put("7", "100", S0, [], "1", "100", S0)
    source.install(http)
    clock = Clock(clock_at)
    r100 = SyncRunner(m, jira(http, "100", attested=ATTESTED), T, clock=clock)
    r200 = SyncRunner(m, jira(http, "200", attested=ATTESTED), T, clock=clock)
    r100.sync_incremental()
    assert r100.reconcile("r0").status == "applied" and r200.reconcile("r0").status == "applied"
    return ledger, m, source, http, clock, r100, r200, Cache(ledger, m)


# ---------------------------------------------------------------- renames

def test_a_jira_project_key_rename_changes_no_fact_and_dirties_nothing(tmp_path):
    ledger, m, source, http, clock, r100, r200, cache = jira_pair(tmp_path)
    assert cache.install("k100", count(P100), S0 + 5 * DAY) == "installed"
    data, coverage = ledger.heads(T).data_epoch, ledger.heads(T).coverage_generation
    issue = source.issues["7"]                     # DEMO-7 becomes RENAMED-7; ids are unchanged
    issue["key"] = "RENAMED-7"
    issue["fields"]["updated"] = iso(S0 + 6 * DAY, True)
    source.install(http)
    clock.now = S0 + 11 * DAY
    assert r100.sync_incremental().status == "ok"
    assert r100.reconcile("r1").status == "applied"
    assert (ledger.heads(T).data_epoch, ledger.heads(T).coverage_generation) == (data, coverage)
    assert cache.state("k100") == "READY" and cache.served("k100") is not None
    assert cache.check() == 1
    ledger.close()


def test_a_github_repository_rename_changes_no_fact_and_dirties_nothing(tmp_path):
    fake = GitHubFake()
    fake.add_issue(5, 8042)
    ledger, m, adapter, runner = github_world(tmp_path, fake)
    assert runner.reconcile("r1").status == "applied"
    cache = Cache(ledger, m)
    assert cache.install("repo", count(REPO), S0 + 2 * DAY) == "installed"
    data, coverage = ledger.heads(T).data_epoch, ledger.heads(T).coverage_generation
    fake.full_name = "demo-org/renamed"
    fake.aliases["demo-org/demo-repo"] = "https://api.github.example/repos/demo-org/renamed"
    assert runner.sync_incremental().status == "ok"
    assert runner.reconcile("r2").status == "applied"
    assert adapter.repo_path == "/repos/demo-org/renamed"
    assert (ledger.heads(T).data_epoch, ledger.heads(T).coverage_generation) == (data, coverage)
    assert cache.state("repo") == "READY" and cache.check() == 1
    ledger.close()


# ---------------------------------------------------------------- moves

def test_a_project_move_dirties_both_projects_through_the_old_and_new_images(tmp_path):
    ledger, m, source, http, clock, r100, r200, cache = jira_pair(tmp_path)
    move = S0 + 3 * DAY
    before, after = move - DAY, move + DAY
    for key, query, at in (("p100-after", count(P100), after), ("p200-after", count(P200), after),
                           ("p100-before", count(P100), before)):
        assert cache.install(key, query, at) == "installed"
    assert cache.probe("p100~targeted", count(P100), after) == cache.probe("p200~targeted", count(P200), after) \
        == "installed"
    source.put("7", "200", S0, [hist("20", move, ("project", "100", "200"))], "1", "100", move)
    source.install(http)
    clock.now = S0 + 11 * DAY
    assert r200.sync_incremental().applied == 1
    assert {cache.state(k) for k in cache.entries} == {"DIRTY"}
    assert cache.fired("p100~targeted") == {f"issue.project_id={P100}"}   # old image, targeted guard G-1
    assert cache.fired("p200~targeted") == {f"issue.project_id={P200}"}   # new image, targeted guard G-1
    assert r100.reconcile("r1").status == "applied" and r200.reconcile("r1").status == "applied"
    assert cache.fresh(count(P100), before)[0]["visible_count"] == 1    # history in the old project is kept
    assert cache.fresh(count(P100), after)[0]["visible_count"] == 0
    assert cache.fresh(count(P200), after)[0]["visible_count"] == 1
    # The before-move count is unchanged, but its witness is not: the open version c-open was split at
    # the move into c-h20 (closed) and the version in project 200. Dirtying it was required.
    then, now = m.lookup(T, "p100-before").result, cache.fresh(count(P100), before)[0]
    assert then["visible_count"] == now["visible_count"] and then["evidence"] != now["evidence"]
    assert cache.check() == 0
    ledger.close()


def test_a_repository_transfer_decertifies_until_resolved_and_keeps_history_before_it(tmp_path):
    fake = GitHubFake()
    fake.add_issue(5, 8042)
    fake.add_issue(6, 8043)
    ledger, m, adapter, runner = github_world(tmp_path, fake)
    assert runner.reconcile("r1").status == "applied"
    cache = Cache(ledger, m)
    early, late = S0 + 2 * DAY, S0 + 8 * DAY
    assert cache.install("early", count(REPO), early) == "installed"
    assert cache.install("late", count(REPO), late) == "installed"
    fake.forced[5] = Response(301, {}, {"location": "https://api.github.example/repos/demo-org/other/issues/1"})
    del fake.issues[5]                                   # transferred out: no longer listed here
    assert runner.reconcile("r2").status == "not_certified"
    assert {cache.state(k) for k in cache.entries} == {"DIRTY"}           # coverage loss dirties, never empties
    assert cache.fresh(count(REPO), late)[0] == {"status": "insufficient_data"}
    assert cache.install("during", count(REPO), late) == "installed"     # an abstention can be cached too
    moved = S0 + 5 * DAY
    runner.resolve_vanished(ISSUE, "departed", departed_at=moved, note="operator confirmed the transfer")
    assert runner.reconcile("r3").status == "applied"
    assert cache.state("during") == "DIRTY"
    assert cache.fresh(count(REPO), early)[0]["visible_count"] == 2      # history before the transfer kept
    assert cache.fresh(count(REPO), late)[0]["visible_count"] == 1       # nothing asserted after it
    assert cache.check() == 0
    ledger.close()


# ---------------------------------------------------------------- source deletion

def test_a_confirmed_source_deletion_dirties_through_the_old_image_and_an_ambiguous_one_decertifies(tmp_path):
    fake = GitHubFake()
    fake.add_issue(5, 8042)
    fake.add_issue(6, 8043)
    ledger, m, adapter, runner = github_world(tmp_path, fake)
    assert runner.reconcile("r1").status == "applied"
    cache = Cache(ledger, m)
    at = S0 + 2 * DAY
    assert cache.install("a", count(REPO), at) == cache.probe("a~targeted", count(REPO), at) == "installed"
    fake.forced[5] = Response(410, {"message": "This issue was deleted"})
    del fake.issues[5]
    assert runner.reconcile("r2").status == "applied"
    assert cache.state("a") == "DIRTY" and cache.fired("a~targeted") == {f"issue.project_id={REPO}"}
    assert cache.fresh(count(REPO), at)[0]["visible_count"] == 1
    assert m.source_observation(T, "github:demo", ISSUE)["deleted"]       # a tombstone, not a forgotten row

    assert cache.install("b", count(REPO), at) == "installed"
    fake.forced[6] = Response(404, {"message": "Not Found"})            # deleted OR moved out of reach
    del fake.issues[6]
    assert runner.reconcile("r3").status == "not_certified"
    assert cache.state("b") == "DIRTY"
    assert cache.fresh(count(REPO), at)[0] == {"status": "insufficient_data"}
    assert cache.check() == 0
    ledger.close()


# ---------------------------------------------------------------- mapping changes

def test_a_mapping_change_blocks_reuse_and_renormalization_writes_new_versions(tmp_path):
    ledger, m, source, http, clock, r100, r200, cache = jira_pair(tmp_path)
    source.put("8", "100", S0, [], "1", "300", S0)                     # LOW under mapping @1: not counted
    source.install(http)
    r100.sync_incremental()
    at = S0 + 5 * DAY
    assert cache.install("k", count(P100), at) == "installed"
    assert cache.served("k")["visible_count"] == 1
    old_epoch = ledger.head()
    revision, priority = "synthetic:jira-demo@2", {**JIRA_PRIORITY, "300": IssuePriority.HIGH}
    widened = WorkflowMapping(EntityId.parse(T, P100), revision, JIRA_STATUS, priority)
    out = m.publish_mapping(T, widened, change_id="synthetic:mapping:1")
    assert out["status"] == "applied" and out["closed"] == 1
    assert m.publish_mapping(T, widened, change_id="synthetic:mapping:1")["status"] == "duplicate"
    with pytest.raises(IdempotencyConflict):
        m.publish_mapping(T, WorkflowMapping(EntityId.parse(T, P100), "synthetic:jira-demo@3", JIRA_STATUS,
                                             JIRA_PRIORITY), change_id="synthetic:mapping:1")
    assert cache.state("k") == "READY" and cache.served("k") is None    # generation moved: not reusable
    assert m.fence(T).mapping_generation == out["mapping_generation"]
    # Issue 8 was normalized under @1 (raw "300" = LOW); the active mapping says HIGH. The stored value
    # disagrees with the mapping, so B0 abstains: never a silent count under a mapping nobody applied.
    assert cache.fresh(count(P100), at)[0] == {"status": "insufficient_data"}
    assert cache.fresh(count(P100), at, epoch=old_epoch)[0]["visible_count"] == 1   # old mapping, old epoch
    # The adapter is reconfigured with @2; reconciliation re-normalizes into new mapping-qualified versions
    # (an @1 version id is never rewritten with @2 content: L1).
    adapter = JiraIssueAdapter(http, T, "demo", "100", "DEMO", revision, JIRA_STATUS, priority,
                               base_url="https://jira.example", history_since=ATTESTED)
    clock.now = S0 + 11 * DAY
    assert SyncRunner(m, adapter, T, clock=clock).reconcile("r-mapping").status == "applied"
    assert cache.fresh(count(P100), at)[0]["visible_count"] == 2
    assert cache.fresh(count(P100), at, epoch=old_epoch)[0]["visible_count"] == 1
    assert cache.install("k", count(P100), at) == "installed" and cache.served("k")["visible_count"] == 2
    with ledger.read_view(T) as view:                                   # exactly one open revision per scope
        assert view.mapping(EntityId.parse(T, P100), SnapshotPoint(at, ledger.head())).revision == revision
    conn = ledger._connect()
    try:
        open_versions = {r[0] for r in conn.execute("SELECT version FROM fact_versions WHERE tx_to IS NULL AND "
                                                    "fact_id LIKE 'jira:demo:issue:%'")}
    finally:
        conn.close()
    assert open_versions and all(v.endswith(f"~{revision}") for v in open_versions)
    assert cache.check() == 1 and verify(tmp_path / "l.db").ok
    ledger.close()


# ---------------------------------------------------------------- historical corrections

def test_a_historical_correction_dirties_the_evidence_and_the_old_belief_stays_queryable(tmp_path):
    ledger, m, source, http, clock, r100, r200, cache = jira_pair(tmp_path)
    at = S0 + 2 * DAY
    assert cache.install("k", count(P100), at) == cache.probe("k~targeted", count(P100), at) == "installed"
    believed = ledger.head()
    # The source now reports that the issue was LOW from S0+1d to S0+3d (a backfilled correction).
    source.put("7", "100", S0, [hist("31", S0 + DAY, ("priority", "100", "300")),
                                hist("32", S0 + 3 * DAY, ("priority", "300", "100"))], "1", "100", S0 + 6 * DAY)
    source.install(http)
    clock.now = S0 + 11 * DAY
    assert r100.sync_incremental().applied == 1
    assert cache.state("k") == "DIRTY" and cache.fired("k~targeted") == {f"issue.project_id={P100}"}
    assert cache.fresh(count(P100), at)[0]["visible_count"] == 0
    assert cache.fresh(count(P100), at, epoch=believed)[0]["visible_count"] == 1   # what was known before
    assert cache.fresh(count(P100), S0 + 4 * DAY)[0]["visible_count"] == 1
    assert cache.check() == 0
    ledger.close()


# ---------------------------------------------------------------- absent joins

def github_resolver_world(tmp_path):
    mapping = WorkflowMapping(EntityId.parse(T, REPO), GH_REV, GH_STATUS, GH_LABELS)
    ledger, m = ledger_and_maintenance(tmp_path, [mapping])
    http = FakeHttp()
    github_source(http)                                   # issue 5 is closed at T0+2d by commit aaaa
    commits: list[dict] = []

    def listed(params):                                   # GitHub filters commits by COMMIT date
        since = params.get("since", "")
        return [c for c in commits if c["commit"]["committer"]["date"] >= since]
    http.route("/repos/demo-org/demo-repo/commits", listed)
    return ledger, m, commits, SyncRunner(m, github_adapter(http), T)


def commit(sha, at):
    return {"sha": sha, "author": {"id": 601}, "commit": {"committer": {"date": iso(at)}}}


def test_an_absent_join_partner_arriving_late_dirties_the_empty_answer(tmp_path):
    ledger, m, commits, runner = github_resolver_world(tmp_path)
    commits.append(commit("bbbb", S0 + 3 * DAY))         # an unrelated, later commit moves the cursor
    runner.sync_incremental()
    assert runner.reconcile("r1").status == "applied"
    cache = Cache(ledger, m)
    at = S0 + 3 * DAY
    resolvers = IssueResolversQuery(ISSUE)
    assert cache.fresh(resolvers, at)[0] == {"status": "exact", "rows": []}   # resolved, but no commit row yet
    assert cache.install("resolvers", resolvers, at) == "installed"
    # Commit aaaa (dated S0+1.5d) becomes visible only now, e.g. pushed late: its commit date is before the
    # cursor, so the incremental feed cannot see it. Only reconciliation finds it.
    commits.append(commit("aaaa", S0 + DAY + timedelta(hours=12)))
    assert runner.sync_incremental().applied == 0
    assert cache.state("resolvers") == "READY" and cache.check() == 1
    assert runner.reconcile("r2").status == "applied"
    assert cache.state("resolvers") == "DIRTY"
    assert "commit_with_author.*=*" in cache.fired("resolvers")               # the wildcard guard G-3
    rows = cache.fresh(resolvers, at)[0]["rows"]
    assert [(r["commit_id"], r["author_id"]) for r in rows] == [("github:demo:commit:41:aaaa",
                                                                 "github:demo:account:601")]
    assert cache.check() == 0
    ledger.close()


# ---------------------------------------------------------------- exact empty results

def test_an_exact_empty_result_is_cached_with_guards_and_dirtied_by_a_new_member(tmp_path):
    ledger, m, source, http, clock, r100, r200, cache = jira_pair(tmp_path)
    at = S0 + 5 * DAY
    assert cache.fresh(count(P200), at)[0]["visible_count"] == 0           # certified and empty: exact zero
    assert cache.install("empty", count(P200), at) == "installed"
    assert cache.install("list", OpenHighPriorityQuery(P200), at) == "installed"
    assert cache.probe("empty~targeted", count(P200), at) == "installed"
    source.put("9", "200", S0 + 4 * DAY, [], "1", "100", S0 + 4 * DAY)
    source.install(http)
    clock.now = S0 + 11 * DAY
    assert r200.sync_incremental().applied == 1
    assert cache.state("empty") == cache.state("list") == "DIRTY"
    assert cache.fired("empty~targeted") == {f"issue.project_id={P200}"}   # the new image, G-1
    assert cache.fresh(count(P200), at)[0]["visible_count"] == 1
    m.mark_gap(T, "jira:demo", "project-200", "synthetic outage")
    assert cache.fresh(count(P200), at)[0] == {"status": "insufficient_data"}   # unknown, never empty
    assert cache.check() == 0
    ledger.close()


# ---------------------------------------------------------------- concurrent ingestion

def test_concurrent_ingestion_on_two_scopes_keeps_the_ledger_consistent_and_reuse_sound(tmp_path):
    ledger, m, source, http, clock, r100, r200, cache = jira_pair(tmp_path)
    at = S0 + 20 * DAY
    errors: list[BaseException] = []

    def run(fn):
        try:
            fn()
        except BaseException as error:  # noqa: BLE001 - surfaced by the assertion below
            errors.append(error)

    expected = {"100": {"7"}, "200": set()}
    for step in range(1, 7):
        # The source changes between rounds; both runners and an installer then race inside one round.
        n = str(100 + step)
        project = "100" if step % 2 else "200"
        source.put(n, project, S0 + step * DAY, [], "1", "100", S0 + step * DAY)
        expected[project].add(n)
        if step == 4:                                   # issue 7 moves 100 -> 200 inside the round
            source.put("7", "200", S0, [hist("40", S0 + 4 * DAY, ("project", "100", "200"))], "1", "100",
                       S0 + 4 * DAY)
            expected["100"].discard("7")
            expected["200"].add("7")
        source.install(http)
        clock.now = S0 + (20 + step) * DAY
        # The installers may lose the race and get "stale"; check() then proves nothing stale is served.
        threads = [threading.Thread(target=run, args=(r100.sync_incremental,)),
                   threading.Thread(target=run, args=(r200.sync_incremental,)),
                   threading.Thread(target=run, args=(lambda s=step: cache.install(f"p100-{s}", count(P100), at),)),
                   threading.Thread(target=run, args=(lambda s=step: cache.install(f"p200-{s}", count(P200), at),))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert not errors, errors
        cache.check()                                   # whatever installed and survived is sound
    for rid, runner in (("final", r100), ("final", r200)):
        assert runner.reconcile(rid).status == "applied"
    assert cache.fresh(count(P100), at)[0]["visible_count"] == len(expected["100"])
    assert cache.fresh(count(P200), at)[0]["visible_count"] == len(expected["200"])
    assert verify(tmp_path / "l.db").ok
    conn = ledger._connect()
    try:                                                # every delivery is accounted for, none applied twice
        dispositions = {r[0] for r in conn.execute("SELECT disposition FROM change_events")}
        overlaps = conn.execute(
            "SELECT COUNT(*) FROM fact_versions a JOIN fact_versions b ON a.tenant = b.tenant AND "
            "a.fact_id = b.fact_id AND a.rowid < b.rowid WHERE a.tx_to IS NULL AND b.tx_to IS NULL AND "
            "a.version = b.version").fetchone()[0]
    finally:
        conn.close()
    assert dispositions <= {"applied", "applied_after_gap", "stale_not_applied"} and overlaps == 0
    cache.check()
    ledger.close()


# ---------------------------------------------------------------- restore and lineage rotation

def test_restore_resumes_ingestion_in_a_new_lineage_and_rotation_dirties_everything(tmp_path):
    ledger, m, source, http, clock, r100, r200, cache = jira_pair(tmp_path)
    at = S0 + 5 * DAY
    assert cache.install("k", count(P100), at) == "installed"
    shape, fence = cache.fresh(count(P100), at)
    assert backup(ledger, tmp_path / "b.db").ok
    lineage, report = restore(tmp_path / "b.db", tmp_path / "r.db")
    assert report.ok and lineage != ledger.lineage_id
    ledger.close()

    with Ledger(tmp_path / "r.db") as restored:
        rm = Maintenance(restored)
        again = Cache(restored, rm)
        again.entries = dict(cache.entries)
        assert again.state("k") == "DIRTY" and again.served("k") is None
        assert rm.install(fence, EvidenceDraft(T, "k2", shape, (), (), four_guards(count(P100)),
                                               fence.data_epoch)) == "stale"      # a pre-restore fence
        # Connector cursors and scope state were restored with the data: ingestion resumes incrementally.
        runner = SyncRunner(rm, jira(http, "100", attested=ATTESTED), T, clock=clock)
        assert rm.scope_status(T, "jira:demo", "project-100")["status"] == "complete"
        source.put("8", "100", S0 + 2 * DAY, [], "1", "100", S0 + 2 * DAY)
        source.install(http)
        clock.now = S0 + 12 * DAY
        assert runner.sync_incremental().applied == 1
        assert again.fresh(count(P100), at)[0]["visible_count"] == 2
        assert again.install("k", count(P100), at) == "installed" and again.check() == 1

        rotated = rm.rotate_policy_lineage("synthetic: policy authority restored from its own backup")
        assert rotated["policy_epochs"][T] == rm.fence(T).policy_epoch
        assert again.state("k") == "DIRTY" and again.served("k") is None
        assert any(i["reason"] == "policy_lineage" for i in rm.invalidations(T))
        assert again.install("k", count(P100), at) == "installed" and again.check() == 1
        assert verify(tmp_path / "r.db").ok
