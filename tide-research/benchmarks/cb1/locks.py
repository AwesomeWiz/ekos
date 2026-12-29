"""Exercise the frozen GB-2 patch only in a temporary copy."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from time import perf_counter


def test(path):
    from run import s,stream
    import tide
    assert Path(tide.__file__).resolve().parent.parent==path.parent
    db=s.Tide(path)
    ledger=db.store
    history=[]
    def state():
        with ledger.read_view("gb1") as v:
            return (v.lineage_id,v.head,v.fence(),tuple(map(tuple,v.conn.execute(
                "SELECT fact_id,version,tx_to FROM fact_versions ORDER BY fact_id,version"))))
    try:
        epochs=iter(stream(1000))
        _,closed,rows=next(epochs)
        db.update(1,closed,rows)
        initial=state()
        original=ledger._connect
        with closing(original()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            t=perf_counter()
            try:
                ledger.refresh_fact_statistics()
            except sqlite3.OperationalError as e:
                assert e.sqlite_errorcode==sqlite3.SQLITE_BUSY
                history.append({"competing_writer":e.sqlite_errorname,"seconds":perf_counter()-t})
            else:
                raise AssertionError("unexpected success")
            assert conn.in_transaction
            conn.rollback()
        assert state()==initial
        def deny():
            c=original()
            c.set_authorizer(lambda op,*args: sqlite3.SQLITE_DENY if op==sqlite3.SQLITE_ANALYZE else sqlite3.SQLITE_OK)
            return c
        ledger._connect=deny
        try:
            ledger.refresh_fact_statistics()
        except sqlite3.DatabaseError as e:
            assert e.sqlite_errorcode==sqlite3.SQLITE_AUTH
            history.append({"denied_maintenance":e.sqlite_errorname})
        else:
            raise AssertionError("unexpected success")
        finally:
            ledger._connect=original
        assert state()==initial
        with ledger.read_view("gb1") as view, ThreadPoolExecutor(1) as pool:
            fence=view.fence()
            assert not view.conn.execute("SELECT 1 FROM sqlite_schema WHERE name='sqlite_stat1'").fetchone()
            pool.submit(ledger.refresh_fact_statistics).result(timeout=15)
            assert state()==initial
            assert not view.conn.execute("SELECT 1 FROM sqlite_schema WHERE name='sqlite_stat1'").fetchone()
            _,closed,rows=next(epochs)
            pool.submit(db.update,2,closed,rows).result(timeout=15)
            assert view.fence()==fence and view.conn.execute("SELECT max(epoch) FROM commits").fetchone()[0]==1
            history.append({"pinned_head":1,"concurrent_refresh_and_following_commit":"ok"})
        final=state()
        assert final[1]==2 and final[0]==initial[0]
    finally:
        ledger.close()
    with type(ledger)(path) as reopened:
        ledger=reopened
        assert state()==final
        with reopened.read_view("gb1") as v:
            stat=v.conn.execute("SELECT stat FROM sqlite_stat1 WHERE idx='ix_fact_versions_k1'").fetchone()[0]
            assert stat.split()[0]=="1000"
            history.append({"restart_head":2,"k1":stat,"versions":len(final[-1])})
    print(json.dumps(history))


if __name__=="__main__":
    assert_file=Path(__file__).resolve()
    if not __debug__:
        raise RuntimeError("enable assertions")
    if len(sys.argv)==1:
        import tide
        base=Path(tide.__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"tide-research"
            for folder in ("tide","migrations"):
                shutil.copytree(base/folder,root/folder,ignore=shutil.ignore_patterns("__pycache__"))
            (root/"tests").mkdir()
            shutil.copyfile(base/"tests/test_ledger_store.py",root/"tests/test_ledger_store.py")
            patch=assert_file.parent.parent/"gb2"/"ledger.patch"
            subprocess.run(["git","apply","--no-index",str(patch)],cwd=tmp,check=True)
            env=dict(os.environ,PYTHONPATH=str(root)+os.pathsep+os.environ["PYTHONPATH"])
            data=subprocess.check_output([sys.executable,"-B",str(assert_file),"test"],cwd=root,env=env)
            with open("locks.json","x") as fp:
                json.dump(json.loads(data),fp,indent=2)
    elif sys.argv[1:]==["test"]:
        assert Path.cwd().name=="tide-research" and not Path("ledger").exists()
        test(Path.cwd()/"ledger")
