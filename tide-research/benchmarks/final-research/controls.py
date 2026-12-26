from common import *
from dataclasses import replace
from benchmarks.task3 import workflows,geometry,workers,compare
from benchmarks.task2 import qualification as q, temporal, controls
from benchmarks.conversation import evaluate_v2 as v2
from benchmarks.evidence_support.__main__ import evaluate_case,cases_v1,Mode
from intelligence.eligible_snapshot import require_chain
from services.local_review import graph,search
from tide.model import Principal
import tracemalloc

def isolation():
    rows=[]
    def reject(label,f):
        try:f()
        except PermissionError:rows.append(dict(probe=label,denied=True))
        else:raise AssertionError(label)
    for p in [Principal('other',AUTH.principal.principal_id),Principal(AUTH.principal.tenant,'outsider')]:
        reject('foreign '+('tenant' if p.tenant=='other' else 'principal'),lambda:workflows.provider(AUTH).acquire(p))
    for key in ('publication','generation','complete','resources','lineage'):
        source=workflows.catalog(AUTH)
        base=source[0].restore()
        extra=tuple(Item.capture(replace(base,document_id=k,resource=k,kind='pull_request',title=k),
                                 AUTH,'publication','generation') for k in ('p17','p21'))
        provider=workflows.provider(AUTH,source+extra)
        obs=provider.issued
        snap=provider.acquire(AUTH.principal)
        replacement=replace(obs,**{key:dict(complete=False,resources=frozenset(),lineage=()).get(key,'other')})
        provider.authority=lambda _:replacement
        reject(key+' during graph',lambda:graph(snap))
        reject(key+' during search',lambda:search(snap,'Relay',3))
    nodes=list(obs.resources)
    parents=list(obs.lineage)
    broken=replace(obs,lineage=((nodes[0],(nodes[1],)),(nodes[1],(nodes[2],))),
                   resources=frozenset(nodes[:2]))
    reject('missing grandparent',lambda:require_chain(broken,[nodes[0]]))
    save('denial',rows)
    pairs=[]
    for scene in read('questions'):
        hidden=[d for d in scene['records'] if d['id']=='hidden']
        assert hidden
        for c in scene['cases']:
            def run(records):
                docs=eligible(dict(scene,records=records),c)
                r=run_typed(scene,c,'P1',docs)
                return [r[k] for k in ('answer','citations','candidates','status','entity','eligible')]
            a=run(scene['records'])
            b=run([dict(d,title=scene['records'][0]['title'],author='secret-sentinel',value=99999,
                    depends_on=['a']) if d['id']=='hidden' else d for d in scene['records']])
            pairs.append(dict(case=c['id'],influence=a!=b,disclosure='secret-sentinel' in str(b)))
    assert not any(x['influence'] or x['disclosure'] for x in pairs)
    save('pairs',pairs)

def documents():
    from io import BytesIO
    import pdfplumber
    with pdfplumber.open(BytesIO(q.pdf_bytes())) as pdf:
        page=pdf.pages[0]
        text,lex=timed(page.extract_text)
        table=page.extract_tables()[0]
    reference=[['Team','Cost','Costs'],['east','10.50 USD','1'],['west','21 USD','3']]
    store=q.DocumentStore(':memory:')
    try:
        result,cost=timed(lambda:q.composite(store))
        peak=tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        shapes,draw=timed(lambda:q.diagrams(store))
    finally:store.close()
    cuts=[dict(op=x['operation'],present=x['expected'] in text,exact=x['expected']==x['value']) for x in result['numbers']]
    transfer,t=timed(geometry.run)
    assert transfer==json.loads((ROOT.parent/'task2/transfer-results.json').read_bytes())
    return dict(physical_python_peak=peak,transfer=transfer,transfer_time=t,development=geometry.measure(),physical=result,operators=cuts,
                text_time=lex,typed_batch=cost,diagrams=shapes,shape_batch=draw,heading='Relay manual' in text,
                cells=sum(a==b for ra,rb in zip(reference,table) for a,b in zip(ra,rb)),expected_cells=9)

if __name__=='__main__':
    isolation()
    _,scenarios,labels=v2.load_inputs()
    rows=v2.run(scenarios)
    v2.score(rows,labels)
    save('v2',rows)
    save('durable',temporal.run())
    save('withdrawal',controls.cases())
    save('workflow',compare.workflow())
    save('evidence',[evaluate_case(case,m) for m in Mode for case in cases_v1()])
    tracemalloc.start()
    data=documents()
    assert data['physical_python_peak']>0
    save('documents',data)
    save('simulation',[workers.simulate(m) for m in ('static','round','capability','load','cost')])

