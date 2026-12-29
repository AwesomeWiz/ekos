"""Adverse initial distribution followed by high-cardinality expansion."""
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter_ns

from maintenance import Tide, SnapshotPoint, Version, date, command, inspect, plan, execute
from workload import Request


def run(path):
    db = Tide(path)
    records = []
    try:
        def record(stage, epoch, sql=None):
            elapsed = command(db,sql) if sql else 0
            db.point = SnapshotPoint(date(12),epoch)
            with db.store.read_view("gb1") as view:
                trace = []
                view.conn.set_trace_callback(trace.append)
                view.versions(("ownership",),db.point,k1="payments")
                view.conn.set_trace_callback(None)
                ticks = []
                view.conn.set_progress_handler(lambda: ticks.append(1),100)
                view.conn.execute(trace[0]).fetchall()
                view.conn.set_progress_handler(None,0)
            times = []
            for _ in range(6):
                start = perf_counter_ns()
                result = execute(db,Request("point",epoch=epoch))
                times.append((perf_counter_ns()-start)/1e6)
                assert result == ([[],[]] if epoch==1 else
                                  [["alice"],[["alice","a","1","registry:a","1"]]])
            records.append(dict(stage=stage,sql=sql,cost_ms=elapsed,stats=inspect(db),plan=plan(db),
                                vm_hundreds=len(ticks),result=result,ms=times))
        db.update(1,(),[Version(f"h{i}",1,"hot",f"o{i}",1) for i in range(10000)])
        record("monoculture",1,"ANALYZE fact_versions")
        db.update(2,(),[Version("a",1,"payments","alice",1),
                        *(Version(f"b{i}",1,f"other{i}","bob",1) for i in range(9999))])
        record("stale",2)
        record("optimize",2,"PRAGMA optimize=0x10002")
        record("targeted",2,"ANALYZE fact_versions")
        return records
    finally:
        db.store.close()


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    with tempfile.TemporaryDirectory(dir=os.environ.get("GB_SCRATCH")) as tmp:
        results = run(Path(tmp)/"ledger")
    with open("drift.json","x") as fp:
        json.dump(results,fp,indent=2)
