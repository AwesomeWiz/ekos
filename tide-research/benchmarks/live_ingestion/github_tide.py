"""Live GitHub -> TIDE ledger -> fresh TIDE evaluation pilot (FI-1 first integrated milestone, provider leg).

Genuine provider ingestion through the EXISTING pipeline: ``tide.connectors.github.GitHubRepositoryAdapter`` and
``tide.connectors.core.SyncRunner`` against the real GitHub REST API, into a NEW private SQLite ledger. No direct
database inserts. Then fresh B0 evaluation over the ledger, the source-qualified certification report (Q-C1) and
one attempt of the V3 ``intelligence.durable_fresh.run_fresh`` gate.

Safety:

* public repositories only: the repository is resolved first and refused when ``private`` is true;
* the token is read from the environment (``GITHUB_TOKEN``) and is never printed, stored or passed as an argument;
  ``--anonymous`` explicitly uses unauthenticated public access instead (recorded in the manifest);
* the output manifest holds counts, native ids, digests and timings only, never provider content;
* the read policy used for B0 evaluation is a CONTROLLED research policy over public data, not a certified ACL.
  No ACL certificate is minted, so the V3 gate is expected to fail closed (``unavailable``) until Antony's
  certified issuer exists. That outcome is recorded, never bypassed.

Usage (from tide-research):
    python -m benchmarks.live_ingestion.github_tide --repo AwesomeWiz/ekos --output <new private dir>
"""

import argparse
import hashlib
import json
import os
import platform
import sys
import time
import tracemalloc
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from tide.connectors.core import Response, SyncRunner
from tide.connectors.github import GitHubRepositoryAdapter
from tide.evaluator import evaluate
from tide.issue_model import (CountOpenHighPriorityQuery, EntityId, IssuePriority, IssueResolversQuery, IssueStatus,
                              OpenHighPriorityQuery)
from tide.issue_snapshot import WorkflowMapping
from tide.maintenance import Maintenance
from tide.model import AuthorizationContext, Principal, SnapshotPoint
from tide.store import Ledger, SqliteIssueSnapshotReader

TENANT = "pilot:github-public"
INSTANCE = "public"                       # one GitHub instance: api.github.com
API = "https://api.github.com"
PRINCIPAL = Principal(TENANT, "pilot:research-reader")
MAPPING_REVISION = "github-public@1"


class Transport:
    """urllib transport with request accounting. Headers are never logged."""

    def __init__(self, token: str | None, timeout: float = 30.0):
        self.token, self.timeout = token, timeout
        self.requests = 0
        self.bytes = 0
        self.rate_remaining = None

    def __call__(self, method, url, headers, params):
        query = urllib.parse.urlencode(params) if params else ""
        target = url + (("&" if "?" in url else "?") + query if query else "")
        if urllib.parse.urlparse(target).netloc != urllib.parse.urlparse(API).netloc:
            raise ValueError("refusing a non-GitHub-API host")
        request = urllib.request.Request(target, method=method, headers=dict(headers))
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        request.add_header("X-GitHub-Api-Version", "2022-11-28")
        request.add_header("User-Agent", "aekos-tide-research-pilot")
        self.requests += 1
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw, status, got = response.read(), response.status, dict(response.headers.items())
        except urllib.error.HTTPError as error:
            raw, status, got = error.read(), error.code, dict(error.headers.items())
        self.bytes += len(raw)
        self.rate_remaining = got.get("X-RateLimit-Remaining", self.rate_remaining)
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            body = None
        return Response(status, body, got)


def counts(ledger, sql, *params):
    with ledger.read_view(TENANT) as view:
        return {row[0]: row[1] for row in view.conn.execute(sql, params)}


def digest_ids(ledger, relation):
    with ledger.read_view(TENANT) as view:
        ids = sorted(r[0] for r in view.conn.execute(
            "SELECT fact_id FROM fact_versions WHERE tenant = ? AND relation = ? AND tx_to IS NULL", (TENANT, relation)))
    return hashlib.sha256("\n".join(ids).encode()).hexdigest(), ids


def certification(ledger, relation, key, at):
    with ledger.read_view(TENANT) as view:
        report = view.certification(relation, key, SnapshotPoint(at, view.head))
    return {"relation": relation, "key": key, "certified": report.certified,
            "required": [[r.source_instance, r.scope_id, r.partition_key, r.role] for r in report.required],
            "unproven": [[r.source_instance, r.scope_id, r.partition_key, r.role] for r in report.unproven],
            "freshness_tracked": report.freshness_tracked,
            "fresh_through": None if report.fresh_through is None else report.fresh_through.isoformat()}


def fresh(ledger, query, at):
    """Fresh B0 evaluation under a CONTROLLED public-data read policy (not a certified ACL)."""
    point = SnapshotPoint(at, ledger.head())
    started = time.perf_counter()
    snapshot, fence = SqliteIssueSnapshotReader(ledger).snapshot_and_fence(tenant=TENANT, query=query, point=point)
    result = evaluate(query, snapshot, AuthorizationContext(PRINCIPAL, fence.policy_epoch), lambda c, r: True,
                      requested_point=point,
                      requested_mapping=snapshot.mapping.identity if snapshot.mapping else None)
    elapsed = (time.perf_counter() - started) * 1000
    out = {"template": query.template, "status": result.status, "latency_ms": round(elapsed, 2)}
    if hasattr(result, "visible_count"):
        out["visible_count"] = result.visible_count
    if hasattr(result, "rows"):
        out["rows"] = len(result.rows)
    return out


def v3_gate(ledger, adapter, query, at):
    """One genuine attempt of the V3 fresh gate. No ACL certificate is minted here."""
    from intelligence.durable_fresh import ControlledCatalog, FreshRequest, run_fresh
    from tide.release import ReleaseStore
    store = ReleaseStore(ledger)
    catalog = ControlledCatalog(TENANT, ((adapter.source_instance, adapter.scope_id),), frozenset(),
                                store.now() + 60_000_000)
    pending = run_fresh(store, PRINCIPAL, FreshRequest("live-gh-1", query, SnapshotPoint(at, ledger.head())),
                        catalog, admitted=lambda p: p == PRINCIPAL)
    return {"status": pending.status.value, "release_id": getattr(pending, "release_id", None),
            "reason": "no certified ACL certificate for the live scope (Antony's certified issuer not available)"}


STATUS = {"open": IssueStatus.OPEN, "closed": IssueStatus.CLOSED}


def ingest(ledger, m, transport, full_name, priority_label=None):
    owner, name = full_name.split("/")
    started = time.perf_counter()
    meta = transport("GET", f"{API}/repos/{owner}/{name}", {"accept": "application/vnd.github+json"}, {})
    if meta.status != 200 or not isinstance(meta.body, dict):
        return {"repository": full_name, "status": f"unavailable (HTTP {meta.status})"}
    if meta.body.get("private") is not False:
        return {"repository": full_name, "status": "refused: not a public repository"}
    labels = {priority_label: IssuePriority.HIGH} if priority_label else {}
    adapter = GitHubRepositoryAdapter(transport, TENANT, INSTANCE, owner, name, str(meta.body["id"]), MAPPING_REVISION,
                                      STATUS, labels)
    if priority_label:
        # A DECLARED operator mapping (controlled configuration, recorded in the manifest): the named label means
        # HIGH priority; status open/closed as GitHub states it. Without it priority is UNSUPPORTED.
        m.publish_mapping(TENANT, WorkflowMapping(EntityId.parse(TENANT, adapter.repository_token), MAPPING_REVISION,
                                                  STATUS, labels), change_id=f"mapping:{adapter.repository_token}")
    runner = SyncRunner(m, adapter, TENANT)
    runner.ensure_registered()
    before = transport.requests
    t0 = time.perf_counter()
    first = runner.reconcile("live:initial")
    first_ms, first_requests = (time.perf_counter() - t0) * 1000, transport.requests - before
    before, t0 = transport.requests, time.perf_counter()
    second = runner.reconcile("live:replay")
    second_ms, second_requests = (time.perf_counter() - t0) * 1000, transport.requests - before
    before, t0 = transport.requests, time.perf_counter()
    incremental = runner.sync_incremental()
    inc_ms, inc_requests = (time.perf_counter() - t0) * 1000, transport.requests - before
    return {"repository": meta.body["full_name"], "native_id": meta.body["id"], "private": False,
            "default_branch": meta.body.get("default_branch"), "source_instance": adapter.source_instance,
            "scope_id": adapter.scope_id, "repository_token": adapter.repository_token, "status": "ingested",
            "sync": {"initial": {"status": first.status, "applied": first.applied, "requests": first_requests,
                                 "ms": round(first_ms)},
                     "replay": {"status": second.status, "applied": second.applied, "requests": second_requests,
                                "ms": round(second_ms)},
                     "incremental": {"status": incremental.status, "applied": incremental.applied,
                                     "requests": inc_requests, "ms": round(inc_ms)}},
            "declared_priority_label": priority_label,
            "total_ms": round((time.perf_counter() - started) * 1000), "_adapter": adapter}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--repo", action="append", required=True, help="owner/name of a PUBLIC repository")
    parser.add_argument("--output", required=True, help="new private output directory")
    parser.add_argument("--priority-label", help="declare that this label means HIGH priority (publishes a mapping)")
    parser.add_argument("--anonymous", action="store_true",
                        help="explicitly use unauthenticated public API access (60 requests/hour)")
    args = parser.parse_args(argv)
    token = None if args.anonymous else (os.environ.get("GITHUB_TOKEN", "").strip() or None)
    if token is None and not args.anonymous:
        parser.error("GITHUB_TOKEN is not set; pass --anonymous to use unauthenticated public access explicitly")
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    transport = Transport(token)
    tracemalloc.start()
    ledger = Ledger(out / "ledger.db")
    try:
        m = Maintenance(ledger)
        repos = [ingest(ledger, m, transport, name, args.priority_label) for name in args.repo]
        at = datetime.now(timezone.utc)
        for repo in repos:
            adapter = repo.pop("_adapter", None)
            if adapter is None:
                continue
            repo["certification"] = [certification(ledger, r, k, at) for r, k in
                                     (("issue", adapter.repository_token), ("commit_with_author", "*"),
                                      ("author", "*"), ("resolves", "*"))]
            project = adapter.repository_token
            repo["fresh_evaluation"] = [fresh(ledger, OpenHighPriorityQuery(project), at),
                                        fresh(ledger, CountOpenHighPriorityQuery(project), at)]
            records = digest_ids(ledger, "issue")[1]
            issues = [i for i in records if i.split(":")[2] == "issue"]     # resolvers is defined for issues only
            repo["issue_records"] = {"issues": len(issues), "pull_requests": len(records) - len(issues)}
            repo["fresh_evaluation"] += [dict(fresh(ledger, IssueResolversQuery(i), at), issue=i) for i in issues[:20]]
            repo["v3_gate"] = v3_gate(ledger, adapter, CountOpenHighPriorityQuery(project), at)
        current, peak = tracemalloc.get_traced_memory()
        manifest = {
            "kind": "live-github-tide-pilot", "generated_at": datetime.now(timezone.utc).isoformat(),
            "tenant": TENANT, "authenticated": token is not None, "public_only": True,
            "api_requests": transport.requests, "api_bytes": transport.bytes,
            "rate_limit_remaining": transport.rate_remaining,
            "python": platform.python_version(), "peak_python_mib": round(peak / 2**20, 2),
            "ledger_bytes": (out / "ledger.db").stat().st_size,
            "open_fact_versions": counts(ledger, "SELECT relation, COUNT(*) FROM fact_versions WHERE tenant = ? "
                                                 "AND tx_to IS NULL GROUP BY relation", TENANT),
            "all_fact_versions": counts(ledger, "SELECT relation, COUNT(*) FROM fact_versions WHERE tenant = ? "
                                                "GROUP BY relation", TENANT),
            "fact_owners": counts(ledger, "SELECT source_instance, COUNT(*) FROM fact_owners WHERE tenant = ? "
                                          "GROUP BY source_instance", TENANT),
            "id_digests": {r: digest_ids(ledger, r)[0] for r in ("issue", "commit_with_author", "author", "resolves")},
            "repositories": repos,
            "classification": "LIVE provider ingestion; CONTROLLED read policy for B0; V3 release not admitted",
        }
    finally:
        ledger.close()
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("api_requests", "open_fact_versions", "fact_owners")}, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
