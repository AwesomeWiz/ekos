"""Additional within-file controls at 10K. Fresh throwaway store, read-only C API."""
import ctypes as ct
import _sqlite3
import sqlite3
import tempfile
import os
import json
from pathlib import Path
from contextlib import closing
from time import perf_counter_ns as clock

import run
from run import stream,s,SQL,suite,encoded
from tide.model import SnapshotPoint
from workload import date


def native(path,sql):
    # Same bundled library as CPython. No Python connection internals.
    lib=ct.CDLL(str(Path(_sqlite3.__file__).with_name("sqlite3.dll")))
    ptr=ct.c_void_p
    def api(name,*types):
        f=getattr(lib,"sqlite3_"+name)
        f.argtypes=types
        f.restype=ct.c_int
        return f
    open_db=api("open_v2",ct.c_char_p,ct.POINTER(ptr),ct.c_int,ct.c_char_p)
    prepare=api("prepare_v2",ptr,ct.c_char_p,ct.c_int,ct.POINTER(ptr),ct.POINTER(ct.c_char_p))
    step=api("step",ptr)
    finalize=api("finalize",ptr)
    close=api("close",ptr)
    db=ptr()
    assert open_db(str(path).encode(),ct.byref(db),1,None)==0
    sample=[]
    try:
        text=sql.encode()
        for _ in range(21):
            stmt=ptr()
            t=clock()
            assert prepare(db,text,-1,ct.byref(stmt),None)==0
            start=clock()
            n=0
            try:
                while (rc:=step(stmt))==100:
                    n+=1
                assert rc==101
                sample.append([start-t,clock()-start,n])
            finally:
                assert finalize(stmt)==0
    finally:
        assert close(db)==0
    return sample


def diagnostics(path):
    db=SQL(path)
    out={}
    try:
        for i,(_,closed,rows) in enumerate(stream(10000),1):
            db.update(i,closed,rows)
        queries,gold=suite(10000)
        direct=SQL.read
        typed=run.instrument().read
        with closing(db.store._connect()) as con:
            out["sqlite"]=sqlite3.sqlite_version
            out["indexes"]=dict(con.execute("SELECT name,sql FROM sqlite_schema WHERE tbl_name='fact_versions' AND type='index'"))
            for setting in ("fresh","stats","without_service_index"):
                t=clock()
                if setting=="stats":
                    con.execute("ANALYZE fact_versions")
                if setting=="without_service_index":
                    con.execute("DROP INDEX ix_fact_versions_k1")
                row=out[setting]={"maintenance_ns":clock()-t}
                for q in [x for x in queries if x.name in ("same_start","fan")]:
                    by=row[q.name]={}
                    saved=db.store._connect
                    for kind,method in (("direct",direct),("typed",typed)):
                        trace=[]
                        def traced():
                            c=saved()
                            c.set_trace_callback(trace.append)
                            return c
                        db.store._connect=traced
                        db.read=method.__get__(db)
                        try:
                            assert run.ask(db,q)[0]==encoded(gold[q.name])
                        finally:
                            db.store._connect=saved
                        sql=next(x for x in trace if "FROM fact_versions" in x)
                        with closing(saved()) as diagnostic:
                            plan=[r[3] for r in diagnostic.execute("EXPLAIN QUERY PLAN "+sql)]
                        if setting=="without_service_index":
                            assert "ix_fact_versions_k1" not in str(plan)
                        samples=native(path,sql)
                        assert all(v[2]==len(gold[q.name][1]) for v in samples)
                        by[kind]=dict(sql=sql,plan=plan,prepare_step_rows=samples,paired=[])
                    for k in range(12):
                        order=[("typed",typed),("direct",direct)]
                        for key,fn in order[::1 if k%2==0 else -1]:
                            db.read=fn.__get__(db)
                            payload,ns,parts=run.ask(db,q)
                            assert payload==encoded(gold[q.name])
                            by[key]["paired"].append(dict(ns=ns,parts=parts))
    finally:
        db.store.close()
    return out


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("enable assertions")
    with tempfile.TemporaryDirectory(dir=os.environ["GB_SCRATCH"]) as tmp:
        result=diagnostics(Path(tmp)/"db")
    with open("isolate-fresh.json","x") as fp:
        json.dump(result,fp,indent=1)
