"""Workload measurements for the single-node SQLite ledger (Workstream: scalability).

The Phase 2 brief: "Do not introduce distributed infrastructure unless workload measurements justify
it." This script produces those measurements. It reports, for synthetic issue workloads:

* apply throughput (events/s) with synchronous=FULL and NORMAL;
* certified snapshot read latency (p50/p95) as the fact count grows;
* invalidation cost: apply latency as the number of installed evidence entries grows;
* reader latency while a writer commits continuously (WAL snapshot isolation under load).

Usage:  python bench/bench_ledger.py [--quick] [--out results.json]
"""

import argparse
import json
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tide.dependencies import UNSCOPED, LogicalGuard  # noqa: E402
from tide.events import ChangeEvent, VersionDraft  # noqa: E402
from tide.issue_model import (  # noqa: E402
    CountOpenHighPriorityQuery, EntityId, Issue, IssuePriority, IssueStatus, IssueValue, RecordKind, ValueState,
)
from tide.issue_snapshot import WorkflowMapping  # noqa: E402
from tide.maintenance import EvidenceDraft, Maintenance  # noqa: E402
from tide.model import SnapshotPoint, SourceReference, TimeBasis  # noqa: E402
from tide.store import Ledger, SqliteIssueSnapshotReader  # noqa: E402

T = "synthetic:bench"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
STATUS = {"1": IssueStatus.OPEN, "9": IssueStatus.CLOSED}
PRIORITY = {"100": IssuePriority.HIGH, "300": IssuePriority.LOW}
REV = "synthetic:bench@1"


def project(p):
    return f"jira:bench:project:{p}"


def make(path, projects, synchronous):
    ledger = Ledger(path, synchronous=synchronous)
    ledger.restore(T, [], head_epoch=1, unit_id="bootstrap",
                   mappings=[WorkflowMapping(EntityId.parse(T, project(p)), REV, STATUS, PRIORITY) for p in range(projects)])
    m = Maintenance(ledger)
    for p in range(projects):
        m.register_scope(T, "jira:bench", f"p{p}", [("issue", project(p))])
        m.reconcile(T, "jira:bench", f"p{p}", through_sequence=0, snapshot={}, reconciliation_id="init")
    return ledger, m


def event(n, version, p, seq, status="1"):
    fields = Issue(EntityId.parse(T, f"jira:bench:issue:{n}"), EntityId.parse(T, project(p)), RecordKind.ISSUE,
                   IssueValue(ValueState.KNOWN, status, STATUS[status]), IssueValue(ValueState.KNOWN, "100", IssuePriority.HIGH),
                   REV)
    draft = VersionDraft(str(version), fields, T0, None, project(p), SourceReference(f"src:{n}", str(version), project(p)),
                         TimeBasis.EFFECTIVE)
    return ChangeEvent(T, f"e:{version}", "jira:bench", f"p{p}", seq, "upsert", f"issue-{n}", "issue", T0, (draft,))


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def bench_apply(tmp, count, synchronous, projects=10):
    ledger, m = make(tmp / f"apply-{synchronous}.db", projects, synchronous)
    seq = [0] * projects
    start = time.perf_counter()
    for i in range(count):
        p = i % projects
        seq[p] += 1
        m.apply(event(i, i + 1, p, seq[p]))
    elapsed = time.perf_counter() - start
    return {"events": count, "seconds": round(elapsed, 3), "events_per_second": round(count / elapsed, 1)}


def bench_reads(tmp, sizes, samples, projects=10):
    out = []
    for size in sizes:
        ledger, m = make(tmp / f"read-{size}.db", projects, "NORMAL")
        seq = [0] * projects
        for i in range(size):
            p = i % projects
            seq[p] += 1
            m.apply(event(i, i + 1, p, seq[p]))
        reader = SqliteIssueSnapshotReader(ledger)
        query = CountOpenHighPriorityQuery(project(0))
        latencies = []
        for _ in range(samples):
            start = time.perf_counter()
            reader(tenant=T, query=query, point=SnapshotPoint(T0 + timedelta(days=1), ledger.head()))
            latencies.append((time.perf_counter() - start) * 1000)
        out.append({"facts": size, "p50_ms": round(pct(latencies, 0.5), 2), "p95_ms": round(pct(latencies, 0.95), 2)})
    return out


def bench_invalidation(tmp, evidence_counts, events=200, projects=50):
    out = []
    for count in evidence_counts:
        ledger, m = make(tmp / f"inv-{count}.db", projects, "NORMAL")
        for k in range(count):
            fence = m.fence(T)
            p = k % projects
            m.install(fence, EvidenceDraft(T, f"key:{k}", {"status": "exact", "visible_count": 0}, (), (),
                                           (LogicalGuard("issue", "project_id", project(p)),
                                            LogicalGuard("issue", "project_id", UNSCOPED)), fence.data_epoch))
        seq = [0] * projects
        latencies, dirtied = [], 0
        for i in range(events):
            p = i % projects
            seq[p] += 1
            start = time.perf_counter()
            receipt = m.apply(event(i, i + 1, p, seq[p]))
            latencies.append((time.perf_counter() - start) * 1000)
            dirtied += receipt.dirty_count
        out.append({"evidence": count, "apply_p50_ms": round(pct(latencies, 0.5), 2),
                    "apply_p95_ms": round(pct(latencies, 0.95), 2), "entries_dirtied": dirtied})
    return out


def bench_concurrent(tmp, seconds, projects=10):
    ledger, m = make(tmp / "conc.db", projects, "NORMAL")
    stop, writes = threading.Event(), [0]

    def writer():
        seq, i = [0] * projects, 0
        while not stop.is_set():
            p = i % projects
            seq[p] += 1
            m.apply(event(i, i + 1, p, seq[p]))
            i += 1
            writes[0] += 1

    thread = threading.Thread(target=writer)
    thread.start()
    reader, latencies, heads = SqliteIssueSnapshotReader(ledger), [], set()
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        start = time.perf_counter()
        snap = reader(tenant=T, query=CountOpenHighPriorityQuery(project(0)),
                      point=SnapshotPoint(T0 + timedelta(days=1), ledger.head()))
        latencies.append((time.perf_counter() - start) * 1000)
        heads.add(snap.committed_epoch)
    stop.set()
    thread.join()
    return {"seconds": seconds, "writes": writes[0], "reads": len(latencies), "distinct_heads_read": len(heads),
            "read_p50_ms": round(pct(latencies, 0.5), 2), "read_p95_ms": round(pct(latencies, 0.95), 2)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--out")
    args = parser.parse_args()
    q = args.quick
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        tmp = Path(directory)
        results = {
            "environment": {"python": sys.version.split()[0], "platform": sys.platform},
            "apply_full": bench_apply(tmp, 200 if q else 1000, "FULL"),
            "apply_normal": bench_apply(tmp, 500 if q else 3000, "NORMAL"),
            "reads": bench_reads(tmp, [100, 1000] if q else [100, 1000, 5000], 30 if q else 100),
            "invalidation": bench_invalidation(tmp, [10, 1000] if q else [10, 1000, 10000], 100 if q else 300),
            "concurrent": bench_concurrent(tmp, 2 if q else 5),
        }
    text = json.dumps(results, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
