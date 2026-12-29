"""Structured replay. Each arm runs in its own process with an empty database."""
import time, json, os, sys, tempfile, ctypes
from pathlib import Path
from contextlib import contextmanager
from workload import events,cases,labels,date,fingerprint

def peak():
    if sys.platform!='win32':
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    class Info(ctypes.Structure):
        _fields_=[('size',ctypes.c_uint32),('faults',ctypes.c_uint32),('peak',ctypes.c_size_t),('rest',ctypes.c_size_t*7)]
    info=Info()
    info.size=ctypes.sizeof(info)
    if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(info),info.size):
        return info.peak

@contextmanager
def measure(name,**kw):
    row=dict(stage=name,**kw)
    t,c=time.perf_counter_ns(),time.process_time_ns()
    yield row
    row.update(ms=(time.perf_counter_ns()-t)/1e6,cpu_ms=(time.process_time_ns()-c)/1e6,peak_bytes=peak())
    observations.append(row)

def finish(values,op):
    people=sorted({v[0] for v in values})
    return len(people) if op=='count' else len(people)>=2 if op=='threshold' else people

class Tide:
    def __init__(self,path):
        from tide.store import Ledger,SqliteSnapshotReader
        from tide.model import AuthorizationContext, Principal
        self.store=Ledger(path)
        self.reader=SqliteSnapshotReader(self.store)
        self.auth=AuthorizationContext(Principal('gb1','reader'),1)
    def update(self,epoch,close,rows):
        from tide.model import FactReference,FactVersion,TimeBasis,Ownership,SourceReference
        from tide.store import CoverageClaim
        def fact(v):
            return FactVersion(FactReference('gb1',v.fid,str(v.rev)),Ownership(v.service,v.owner),
                date(v.start),date(v.end) if v.end else None,epoch,None,v.resource,
                SourceReference(v.resource,str(v.rev),v.resource),TimeBasis.EFFECTIVE)
        self.store.commit('gb1',epoch,insert=map(fact,rows),
            close=[FactReference('gb1',*key.split(':')) for key in close],
            coverage=[CoverageClaim('ownership','*',True,'synthetic')] if epoch==1 else (),unit_id='event'+str(epoch))
    def read(self,q,service):
        from tide.model import ServiceOwnersQuery,SnapshotPoint
        from tide.evaluator import evaluate,ExactResult
        query=ServiceOwnersQuery(service)
        point=SnapshotPoint(date(q.day),q.epoch)
        snap=self.reader(tenant='gb1',query=query,point=point)
        out=evaluate(query,snap,self.auth,lambda a,r:a==self.auth and r!=q.deny,requested_point=point)
        if not isinstance(out,ExactResult):raise ValueError(out.status)
        rows=[[r.owner_id,w.fact.fact_id,w.fact.version,w.source.source_id,w.source.version]
              for r in out.rows for w in r.witnesses]
        return finish(rows,q.op),rows

class Graph:
    def __init__(self,db):
        from engine import query,J
        from graphiti_core.search.search_filters import SearchFilters,DateFilter,edge_search_filter_query_constructor
        self.filters=(SearchFilters,DateFilter,edge_search_filter_query_constructor)
        self.db=db
        self.query=lambda sql,**p:query(db,sql,**p)
        self.J=J
    def schema(self):
        self.query('CREATE CONSTRAINT entity_id FOR (n:Entity) REQUIRE n.uuid IS UNIQUE')
        self.query('CREATE CONSTRAINT edge_id FOR ()-[e:RELATES_TO]-() REQUIRE e.uuid IS UNIQUE')
        self.query('CALL db.awaitIndexes(120)')
    def update(self,epoch,close,rows):
        import jpype as j
        tx=self.db.beginTx()
        def write(stmt,lines):
            for i in range(0,len(lines),4096):
                args=self.J('java.util.HashMap')()
                args.put('lines',self.J('java.util.Arrays').asList(j.JArray(j.JString)(lines[i:i+4096])))
                args.put('stamp',self.J('java.time.ZonedDateTime').parse(date(epoch).isoformat()))
                rs=tx.execute(stmt,args)
                assert int(rs.next().get('n'))==min(4096,len(lines)-i)
                rs.close()
        try:
            write('''UNWIND $lines AS key MATCH ()-[e:RELATES_TO {uuid:key}]->()
                 WHERE e.expired_at IS NULL SET e.expired_at=$stamp RETURN count(e) AS n''',close)
            lines=['|'.join([v.fid,str(v.rev),v.service,v.owner,date(v.start).isoformat(),
                    date(v.end).isoformat() if v.end else '',v.resource]) for v in rows]
            write("""UNWIND $lines AS line WITH split(line,'|') AS x
                 MERGE (s:Entity {uuid:x[2]}) MERGE (o:Entity {uuid:x[3]})
                 CREATE (s)-[e:RELATES_TO {uuid:x[0]+':'+x[1], group_id:'gb1', name:'ownership',
                     fid:x[0], rev:x[1], resource:x[6], episodes:[x[6]], valid_at:datetime(x[4]),
                     created_at:$stamp}]->(o)
                 SET e.invalid_at=CASE WHEN x[5]<>'' THEN datetime(x[5]) END RETURN count(e) AS n""",lines)
            tx.commit()
        finally:tx.close()
    def read(self,q,service):
        Filters,F,build=self.filters
        def half(t):
            return [[F(date=t,comparison_operator='<=')]],[[F(date=t,comparison_operator='>')],[F(comparison_operator='IS NULL')]]
        a,b=half(date(q.day))
        c,d=half(date(q.epoch))
        terms,p=build(Filters(valid_at=a,invalid_at=b,created_at=c,expired_at=d))
        args={k:self.J('java.time.ZonedDateTime').parse(v.isoformat()) for k,v in p.items()}
        aggregate={'count':'count(DISTINCT m.uuid)','threshold':'count(DISTINCT m.uuid)>=2'}.get(q.op,'collect(DISTINCT m.uuid)')
        result=self.query("""MATCH (n:Entity {uuid:$key})-[e:RELATES_TO]->(m:Entity)
            WHERE e.group_id='gb1' AND e.name='ownership' AND e.resource<>$deny AND """+' AND '.join(terms)+
            ' RETURN '+aggregate+' AS value,collect([m.uuid,e.fid,e.rev,e.resource,e.rev]) AS proofs',
            key=service,deny=q.deny,**args)[0]
        value=result['value']
        value=int(value) if q.op=='count' else bool(value) if q.op=='threshold' else sorted(value)
        return value,[list(p) for p in result['proofs']]

def execute(db,q):
    if not q.complete or not q.available:return ['withhold',[]]
    value,rows=db.read(q,q.service)
    if q.op=='chain':
        targets=set()
        for key in value:
            links,proof=db.read(q,key)
            targets.update(links)
            rows.extend(proof)
        value=sorted(targets)
    return [value,sorted(rows)]

def plan(db):
    with db.store.read_view('gb1') as view:
        sql=[]
        view.conn.set_trace_callback(sql.append)
        view.versions(('ownership',),db.point,k1='payments')
        return [row[3] for row in view.conn.execute('EXPLAIN QUERY PLAN '+sql[0])]

def run(db,n,analyze=False):
    gold=labels(n)
    for epoch,(name,close,rows) in enumerate(events(n),1):
        digest=fingerprint((epoch,name,close,rows))
        with measure(name,added=len(rows),closed=len(close),sha256=digest):
            db.update(epoch,close,rows)
    if analyze:
        import sqlite3
        from tide.model import SnapshotPoint
        db.point=SnapshotPoint(date(12),4)
        with measure('statistics') as row:
            row['before']=plan(db)
            conn=sqlite3.connect(db.store.path)
            try:conn.execute('ANALYZE')
            finally:conn.close()
            row['after']=plan(db)
    queries=cases(n)
    for trial in range(6):
        for q in queries[trial:]+queries[:trial]:
            with measure('first' if trial==0 else 'warm',case=q.name,trial=trial) as row:
                answer=execute(db,q)
            with measure('verify'):
                row.update(result=answer,correct=json.dumps(answer[0])==json.dumps(gold[q.name][0]),
                           witnesses=answer[1]==sorted(gold[q.name][1]))
    print('verified',sum(r.get('correct',False) and r['witnesses'] for r in observations),flush=True)

def main(arm,n,out):
    global observations
    observations=[]
    assert __debug__ and not out.exists()
    with tempfile.TemporaryDirectory(dir=os.environ.get('GB_SCRATCH')) as tmp:
        path=Path(tmp)/'data'
        with measure('lifecycle'):
            if arm in ('tide','stats'):
                with measure('startup_with_schema'): db=Tide(path)
                try:run(db,n,arm=='stats')
                finally:
                    with measure('shutdown'): db.store.close()
            else:
                with measure('startup'):
                    from engine import database
                    cm=database(path)
                    graph=cm.__enter__()
                    db=Graph(graph)
                try:
                    with measure('schema'): db.schema()
                    run(db,n)
                finally:
                    with measure('shutdown'):cm.__exit__(None,None,None)
        size=sum(f.stat().st_size for f in Path(tmp).rglob('*') if f.is_file())
        with out.open('x') as fp:json.dump(dict(arm=arm,n=n,bytes_after_close=size,raw=observations),fp,indent=1)

if __name__=='__main__':
    arm,n,out=sys.argv[1:]
    assert arm in ('graph','tide','stats')
    main(arm,int(n),Path(out))
