"""Controlled graph filter comparison. Only complete, uniformly permitted synthetic scenes enter Neo4j."""
import datetime as dt, json,time,sys,subprocess,os
from at01_harness import checkpoints,run_checkpoint
from at01_policy_adapter import acquire
from at01_store_adapter import real_store
from graphiti_core.edges import EntityEdge
from graphiti_core.utils.maintenance.edge_operations import apply_temporal_invalidation
from graphiti_core.search.search_filters import SearchFilters,DateFilter,edge_search_filter_query_constructor
import jpype as j, tempfile
from pathlib import Path
root=Path.home()/'.Neo4jDesktop2/Cache'
libs=root/'dbmss/neo4j-enterprise-2026.11.0/lib'
j.startJVM(str(next(root.glob('runtime/zulu25*/bin/server/jvm.dll'))),'-Xmx768m','--add-opens=java.base/java.nio=ALL-UNNAMED','--enable-native-access=ALL-UNNAMED',classpath=[str(libs/'*')],convertStrings=True)
J=j.JClass
def start(path):
 return J('org.neo4j.dbms.api.DatabaseManagementServiceBuilder')(J('java.io.File')(str(path)).toPath()).setConfig(J('org.neo4j.configuration.GraphDatabaseSettings').pagecache_memory,j.JLong(64<<20)).build()
def date(s):return dt.datetime.fromisoformat(s) if s else None
def clock(i):return dt.datetime(2026,2,i,tzinfo=dt.UTC) if i else None
def timed(fn):
    begin=time.perf_counter()
    out=fn()
    return out,1000*(time.perf_counter()-begin)
def query(db,sql,bindings):
    tx=db.beginTx()
    try:
        params=J('java.util.HashMap')()
        for k,v in bindings.items():
            if isinstance(v,dt.datetime):v=J('java.time.ZonedDateTime').parse(v.isoformat())
            params.put(k,v)
        rs=tx.execute(sql,params)
        items=[]
        while rs.hasNext():items.append(rs.next().get('item'))
        rs.close()
        tx.commit()
        return items
    finally:tx.close()
def insert(db,f):
    attrs=dict(valid_at=date(f['valid_from']),invalid_at=date(f['valid_to']),created_at=clock(f['tx_from']),expired_at=clock(f['tx_to']),
        item=json.dumps([f['fields']['owner_id'],[f['tenant'],f['fact_id'],f['version'],f['source']['source_id'],f['source']['version']]]))
    query(db,'CREATE (:Entity)-[e:RELATES_TO]->(:Entity) SET '+','.join('e.'+k+'=$'+k for k in attrs),attrs)
def answer(db,p):
    def half(t):return [[DateFilter(date=t,comparison_operator='<=')]],[[DateFilter(date=t,comparison_operator='>')],[DateFilter(comparison_operator='IS NULL')]]
    a,b=half(date(p['valid_at']))
    c,d=half(clock(p['known_epoch']))
    clauses,args=edge_search_filter_query_constructor(SearchFilters(valid_at=a,invalid_at=b,created_at=c,expired_at=d))
    raw=query(db,'MATCH ()-[e:RELATES_TO]->() WHERE '+' AND '.join(clauses)+' RETURN e.item AS item',args)
    return sorted(map(json.loads,raw))
def tuples(o):return sorted([r['owner_id'],w] for r in o['rows'] for w in r['witnesses'])
def probe(i,k):
    def edge(name,day):
        return EntityEdge(created_at=clock(20 if name=='A' else 21),group_id='probe',name='OWNER',fact=name,source_node_uuid='service',target_node_uuid=name,valid_at=clock(day))
    old,new=edge('A',i),edge('B',k)
    changed,ms=timed(lambda:apply_temporal_invalidation(new,[old]))
    return dict(starts=[i,k],ends=[e.invalid_at.day if e.invalid_at else None for e in [old,new]],expired=[e.expired_at is not None for e in [old,new]],updated=len(changed),ms=ms)
def run(db):
    cases=[c for c in checkpoints() if c.id.startswith('ownership/')]
    script=Path(__file__).resolve().parents[3]/'tide-oracle/oracle_main.py'
    gold=json.loads(subprocess.check_output([sys.executable,'-I',str(script)],input=json.dumps([c.input() for c in cases]).encode()))
    origin=cases[0].input()
    assert all(c.input()['facts']==origin['facts'] and c.input()['policy']==origin['policy'] and c.input()['complete'] for c in cases[:5])
    assert all({f['resource_id'],f['source']['resource_id']} <= set(origin['policy']['read_grants']) for f in origin['facts'])
    assert not origin['policy']['read_denies']
    rows=[]
    for c in cases:
        o,ms=timed(lambda:run_checkpoint(c,store=real_store,policy=acquire))
        assert o==gold[c.id]
        rows.append(dict(case=c.id,tide=o['result'],adapter_ms=ms))
    assert len(cases)==11
    inserts=[timed(lambda:insert(db,f))[1] for f in origin['facts']]
    for c,row in zip(cases[:5],rows):
        p=c.input()
        row.update(known=p['known_epoch'],effective=p['valid_at'],filter_ms=[])
        for trial in range(3):
            observed,ms=timed(lambda:answer(db,p))
            row['filter_ms'].append(ms)
            assert observed==tuples(row['tide']),observed
        row['graph_filter']=observed
    return dict(rows=rows,insert_ms=inserts,explicit_contradiction=[probe(1,10),probe(10,1),probe(1,1)])
with tempfile.TemporaryDirectory(dir=os.environ['ZEP_CACHE']) as path:
    m,cold=timed(lambda:start(path))
    try:
        out=run(m.database('neo4j'))
        out['startup_ms']=cold
    finally:m.shutdown()
with open('temporal.json','x') as fp:json.dump(out,fp,indent=2)
