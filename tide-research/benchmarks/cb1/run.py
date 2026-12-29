"""Synthetic, offline CB-1 runs. Only writes new results and new temporary stores."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/"gb1"))
from workload import events, labels, cases, Version, Request, date, fingerprint
import structured as s

clock = time.perf_counter_ns


def stream(n):
    for name,close,rows in events(n):
        if name=="load":
            for i in range(n//4,n//4+n//100):
                rows[i+2]=replace(rows[i+2],service="hot")
        yield name,close,rows
    for rev,person in [(3,"eve"),(4,"frank")]:
        yield "retro"+str(rev),("c:"+str(rev-1),),[Version("c",rev,"payments",person,8)]


def suite(n):
    qs=cases(n)
    gold=labels(n)
    def add(q,v,w):
        qs.append(q)
        gold[q.name]=[v,w]
    hot=[[f"team{i%89}-1",f"d{i}","1",f"registry:d{i}","1"] for i in range(n//4,n//4+n//100)]
    add(Request("fan",epoch=8,service="hot"),sorted({x[0] for x in hot}),hot)
    add(Request("fan_count",epoch=8,service="hot",op="count"),min(n//100,89),hot)
    for epoch,person in [(7,"eve"),(8,"frank")]:
        add(Request("revision"+str(epoch),8,epoch),["alice",person],
            gold["before_boundary"][1]+[[person,"c",str(epoch-4),"registry:c",str(epoch-4)]])
    add(Request("range",9,2,op="range"),[["alice"],["bob"],["bob"]],
        [[day,*w] for day,key in [(9,"before_boundary"),(10,"at_boundary"),(11,"at_boundary")]
         for w in gold[key][1]])
    return qs,{k:[v,sorted(w)] for k,(v,w) in gold.items()}


def encoded(value):
    return json.dumps(value,separators=(",",":")).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def mark(k,start):
    metrics[k]=metrics.get(k,0)+clock()-start


def ask(db,q):
    global metrics
    metrics={}
    start=clock()
    eligible=q.complete and q.available
    mark("guard",start)
    if not eligible:
        answer=["withhold",[]]
    elif q.op=="range":
        data=[s.execute(db,replace(q,day=i,op="owners")) for i in range(9,12)]
        answer=[[r[0] for r in data],sorted([i,*w] for i,r in enumerate(data,9) for w in r[1])]
    else:
        answer=s.execute(db,q)
    t=clock()
    payload=encoded(answer)
    mark("serialize",t)
    return payload,clock()-start,metrics


def check(rows,q):
    t=clock()
    ok=[w for w in rows if w[3]!=q.deny]
    mark("policy",t)
    return s.finish(ok,q.op),ok


class SQL(s.Tide):
    def read(self,q,service):
        from tide.store_codec import to_us
        from tide.model import SnapshotPoint
        t=clock()
        point=SnapshotPoint(date(q.day),q.epoch)
        stamp=to_us(point.valid_at)
        stmt="""SELECT k2,fact_id,version,source_id,source_version FROM fact_versions
                 WHERE tenant=? AND relation='ownership' AND k1=? AND tx_from<=?
                 AND (tx_to IS NULL OR tx_to>?) AND time_basis='effective'
                 AND valid_from<=? AND (valid_to IS NULL OR valid_to>?)"""
        args=("gb1",service,q.epoch,q.epoch,stamp,stamp)
        mark("bind",t)
        with self.store.read_view("gb1") as v:
            t=clock()
            assert point.known_epoch<=v.head and v.certify("ownership",service,point)
            mark("cert",t)
            t=clock()
            result=v.conn.execute(stmt,args).fetchall()
            mark("sql",t)
            t=clock()
            rows=[list(r) for r in result]
            mark("proof",t)
            v.fence()
        return check(rows,q)


def instrument():
    from tide.store import ReadView
    from tide.model import SnapshotPoint, ServiceOwnersQuery
    from tide.evaluator import evaluate,ExactResult
    import tide.store as store
    certify=ReadView.certify
    versions=ReadView.versions
    def cert(*args):
        t=clock()
        ans=certify(*args)
        mark("cert",t)
        return ans
    class Conn:
        def __init__(self,c):
            self.c=c
        def execute(self,*args):
            self.t=clock()
            self.cursor=self.c.execute(*args)
            return self
        def fetchall(self):
            result=self.cursor.fetchall()
            mark("sql",self.t)
            self.after=clock()
            return result
    def timed(view,*args,**kw):
        proxy=Conn(view.conn)
        result=versions(replace(view,conn=proxy),*args,**kw)
        mark("decode",proxy.after)
        return result
    ReadView.versions=timed
    ReadView.certify=cert
    class Typed(s.Tide):
        def read(self,q,service):
            t=clock()
            query=ServiceOwnersQuery(service)
            point=SnapshotPoint(date(q.day),q.epoch)
            mark("bind",t)
            snap=self.reader(tenant="gb1",query=query,point=point)
            def allowed(a,r):
                t=clock()
                ok=a==self.auth and r!=q.deny
                mark("policy",t)
                return ok
            t=clock()
            out=evaluate(query,snap,self.auth,allowed,requested_point=point)
            mark("evaluate_inclusive",t)
            assert isinstance(out,ExactResult)
            t=clock()
            rows=[[r.owner_id,w.fact.fact_id,w.fact.version,w.source.source_id,w.source.version]
                  for r in out.rows for w in r.witnesses]
            mark("proof",t)
            return s.finish(rows,q.op),rows
    return Typed


class Duck:
    def __init__(self,path):
        import duckdb
        self.c=duckdb.connect(str(path),config={"threads":2,"memory_limit":"384MB","enable_external_access":False})
    def schema(self):
        self.c.execute("""CREATE TABLE facts(fid VARCHAR, rev VARCHAR, svc VARCHAR, person VARCHAR,
          lo INTEGER, hi INTEGER, born INTEGER, gone INTEGER, res VARCHAR, PRIMARY KEY(fid,rev))""")
        self.c.execute("CREATE INDEX svc_idx ON facts(svc)")
    def update(self,epoch,close,rows):
        self.c.begin()
        if close:
            self.c.execute("UPDATE facts SET gone=? WHERE (fid||':'||rev) IN (SELECT unnest(?))",[epoch,list(close)])
        for i in range(0,len(rows),4096):
            batch=rows[i:i+4096]
            self.c.execute("""INSERT INTO facts SELECT unnest(?),unnest(?),unnest(?),unnest(?),
                           unnest(?),nullif(unnest(?),0),?,NULL,unnest(?)""",
                           [[getattr(v,k) for v in batch] for k in ("fid","rev","service","owner","start","end")]
                           +[epoch,[v.resource for v in batch]])
        self.c.commit()
    def read(self,q,service):
        t=clock()
        rows=self.c.execute("""SELECT person,fid,rev,res,rev FROM facts WHERE svc=? AND born<=?
         AND (gone IS NULL OR gone>?) AND lo<=? AND (hi IS NULL OR hi>?)""",
         [service,q.epoch,q.epoch,q.day,q.day]).fetchall()
        mark("sql",t)
        return check([list(r) for r in rows],q)
    def close(self):
        self.c.close()


def trial(arm,n,i,path):
    qs,gold=suite(n)
    s.observations=[]
    out=dict(arm=arm,n=n,block=i,stages=s.observations,queries=[])
    with s.measure("life"):
        with s.measure("startup"):
            if arm in "ABC":
                db=(SQL if arm=="C" else instrument())(path)
                close=db.store.close
            elif arm=="D":
                from xt import XT
                db=XT(path)
                close=db.close
            elif arm=="E":
                db=Duck(path)
                close=db.close
            else:
                from engine import database
                cm=database(path)
                db=s.Graph(cm.__enter__())
                close=lambda:cm.__exit__(None,None,None)
        try:
            if arm in "EF":
                with s.measure("schema"):
                    db.schema()
            for epoch,(name,closed,batch) in enumerate(stream(n),1):
                h=fingerprint((epoch,name,closed,batch))
                with s.measure(name,added=len(batch),closed=len(closed),digest=h):
                    db.update(epoch,closed,batch)
            if arm in "BCE":
                with s.measure("stats"):
                    if arm=="E":
                        db.c.execute("ANALYZE")
                    else:
                        db.store._anchor.execute("ANALYZE fact_versions")
            if arm=="D":
                with s.measure("mapping"):
                    out["mapping"]=db.verify()
            for rep in range(5):
                for q in qs[rep:]+qs[:rep]:
                    payload,ns,parts=ask(db,q)
                    v,w=json.loads(payload)
                    expected,proof=gold[q.name]
                    out["queries"].append(dict(rep=rep,key=q.name,ns=ns,parts=parts,
                        answer=encoded(v)==encoded(expected),proof=w==proof,count=len(w),sha=digest([v,w])))
            if arm in "ABC":
                with s.measure("plan"):
                    from tide.model import SnapshotPoint
                    db.point=SnapshotPoint(date(12),4)
                    out["plan"]=s.plan(db)
        finally:
            with s.measure("close"):
                close()
    out["bytes"]=sum(f.stat().st_size for f in path.parent.rglob("*") if f.is_file())
    return out


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    if len(sys.argv)==4:
        arm,n,i=sys.argv[1:]
        assert arm in list("ABCDEF")
        dest=Path(f"{arm}-{n}-{i}.json")
        assert not dest.exists()
        with tempfile.TemporaryDirectory(dir=os.environ["GB_SCRATCH"]) as tmp:
            result=trial(arm,int(n),int(i),Path(tmp)/"db")
        with dest.open("x",newline="\n") as fp:
            json.dump(result,fp)
        print(dest,sum(q["answer"] and q["proof"] for q in result["queries"]),flush=True)
    else:
        for n in (1000,10000,100000):
            for i,order in enumerate(("EBACFD","DFACBE","CDEBFA")):
                for arm in order:
                    if not Path(f"{arm}-{n}-{i}.json").exists():
                        print("starting",arm,n,i,flush=True)
                        rc=subprocess.call([sys.executable,"-B",__file__,arm,str(n),str(i)])
                        if rc:
                            print("FAILED",arm,n,i,rc,flush=True)
                            sys.exit(rc)
