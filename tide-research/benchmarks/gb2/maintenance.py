"""Statistics diagnostics on new temporary GB-1 ledgers only."""
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "gb1"))
from structured import Tide, execute, cases, events, labels, plan, date
from workload import Version
from tide.model import SnapshotPoint


def inspect(db):
    with db.store.read_view("gb1") as view:
        con = view.conn
        if not con.execute("SELECT 1 FROM sqlite_schema WHERE name='sqlite_stat1'").fetchone():
            return {}
        return dict(con.execute("SELECT idx,stat FROM sqlite_stat1 WHERE tbl='fact_versions'"))


def command(db, sql):
    with closing(db.store._connect()) as con:
        start = perf_counter_ns()
        con.execute(sql).fetchall()
        return (perf_counter_ns()-start)/1e6


def trial(n, tmp):
    path = tmp/"ledger"
    db = Tide(path)
    db.point = SnapshotPoint(date(12), 4)
    records = []
    with db.store.read_view("gb1") as view:
        schema = dict(view.conn.execute("SELECT name,sql FROM sqlite_schema WHERE type='index' "
                                        "AND tbl_name='fact_versions'"))
    gold = labels(n)

    def probe(tag, epoch, sql=None):
        cost = command(db, sql) if sql else 0
        q = cases(n)[0 if epoch < 4 else 4]
        expected, proofs = gold[q.name]
        db.point = SnapshotPoint(date(12),q.epoch)
        with db.store.read_view("gb1") as view:
            trace = []
            view.conn.set_trace_callback(trace.append)
            view.versions(("ownership",), db.point, k1="payments")
            view.conn.set_trace_callback(None)
            statement = trace[0]
            distribution = list(view.conn.execute(
                "SELECT count(*),count(DISTINCT k1),sum(k1='payments'),sum(tx_from<=?) "
                "FROM fact_versions",(q.epoch,)).fetchone())
            ticks = []
            view.conn.set_progress_handler(lambda: ticks.append(None), 1000)
            view.conn.execute(statement).fetchall()
            view.conn.set_progress_handler(None, 0)
        times = []
        for _ in range(4):
            start = perf_counter_ns()
            result = execute(db,q)
            times.append((perf_counter_ns()-start)/1e6)
            assert result == [expected,sorted(proofs)]
        records.append(dict(stage=tag,sql=sql,cost_ms=cost,stats=inspect(db),statement=statement,
                            plan=plan(db),distribution=distribution,vm_thousands=len(ticks),ms=times,result=result))

    empty = {}
    targeted = "ANALYZE fact_versions"
    wide = "PRAGMA optimize=0x10002"
    try:
        for sql in ("PRAGMA optimize",wide,targeted):
            empty[sql] = [command(db,sql),inspect(db)]
        for epoch,(name,close,rows) in enumerate(events(n),1):
            db.update(epoch,close,rows)
            probe(name,epoch)
            if epoch == 1:
                # Same starting image for all maintenance alternatives.
                for i,sql in enumerate(("PRAGMA optimize",wide,"ANALYZE")):
                    copy = tmp/f"variant{i}"
                    with closing(db.store._connect()) as source, closing(sqlite3.connect(copy)) as dest:
                        source.backup(dest)
                    primary = db
                    db = Tide(copy)
                    try:
                        probe(sql,epoch,sql)
                    finally:
                        db.store.close()
                        db = primary
                probe("initialize",epoch,targeted)
        probe("after_dense_optimize",6,wide)
        db.store.close()
        db = Tide(path)
        probe("restart",6)
        probe("refresh",6,targeted)
        # Double total volume with one hot service. Preserve the original payments proofs.
        size = sum(len(r) for _,_,r in events(n))
        db.update(7,(),[Version(f"h{i}",1,"hot",f"team{i}",1) for i in range(size)])
        probe("skew",7)
        probe("skew_optimize",7,wide)
        probe("skew_refresh",7,targeted)
        with db.store.read_view("gb1") as view:
            trace = []
            view.conn.set_trace_callback(trace.append)
            hot = view.versions(("ownership",),SnapshotPoint(date(12),7),k1="hot")
            assert len(hot)==size
            hot_plan = [r[3] for r in view.conn.execute("EXPLAIN QUERY PLAN "+trace[0])]
        return dict(n=n,sqlite=sqlite3.sqlite_version,schema=schema,empty=empty,records=records,
                    hot_count=len(hot),hot_plan=hot_plan)
    finally:
        db.store.close()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for n in (1000,10000,100000):
        with tempfile.TemporaryDirectory(dir=os.environ.get("GB_SCRATCH")) as tmp:
            result = trial(n,Path(tmp))
        with open(f"maintenance-{n}.json","x") as fp:
            json.dump(result,fp,indent=2)
        print(n,flush=True)
