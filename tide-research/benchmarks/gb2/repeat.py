"""Run serially with the offline GB-1 environment. Fresh interpreter per cell."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "gb1"))
import structured as s


def capture(db, n, analyze=False):
    if isinstance(db, s.Graph):
        query = db.query
        def record(stmt, **params):
            if stmt.startswith("MATCH (n:Entity"):
                db.last = stmt, params
            return query(stmt, **params)
        db.query = record
    original(db, n, analyze)
    with s.measure("diagnostic") as row:
        if isinstance(db, s.Graph):
            from engine import J
            stmt, params = db.last
            tx = db.db.beginTx()
            try:
                result = tx.execute("EXPLAIN " + stmt, J("java.util.HashMap")(params))
                row["plan"] = str(result.getExecutionPlanDescription())
                result.close()
            finally:
                tx.close()
        else:
            from tide.model import SnapshotPoint
            db.point = SnapshotPoint(s.date(12), 4)
            row["plan"] = s.plan(db)
            with db.store.read_view("gb1") as view:
                row["settings"] = [view.conn.execute("PRAGMA "+p).fetchone()[0]
                                   for p in ("journal_mode","synchronous")]
                if analyze:
                    row["stats"] = [list(x) for x in view.conn.execute(
                        "SELECT idx,stat FROM sqlite_stat1 WHERE tbl='fact_versions'")]


original = s.run
if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    if len(sys.argv) > 1:
        _, arm, n, out = sys.argv
        s.run = capture
        s.main(arm, int(n), Path(out))
    else:
        for n in (1000,10000,100000):
            for i, order in enumerate(("graph tide stats","stats tide graph")):
                for arm in order.split():
                    path = Path(f"{n}-{i}-{arm}.json")
                    if path.exists():
                        raise FileExistsError(path)
                    print(path, flush=True)
                    subprocess.run([sys.executable,"-B",__file__,arm,str(n),str(path)],check=True)
