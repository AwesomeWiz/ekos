"""Controlled, single-source eligible metadata comparison. Never an issuer."""
import json, time, tempfile, os, re, sys
from pathlib import Path
from intelligence.entity_conversation import Record
from intelligence.knowledge import Item
from intelligence.knowledge_execution import execute
from intelligence.knowledge_plan import compile_question
from tide.model import Principal,AuthorizationContext
from structured import measure
import structured
from workload import fingerprint

AUTH=AuthorizationContext(Principal('gb1','reader'),1)
FIELDS=('author','committer','authored_at','committed_at','sha')
def scene(n):
    rows=[]
    for i in range(n):
        name=['Relay','Parser','Gateway'][i] if i<3 else 'Distractor '+str(i)
        rows.append(dict(id='commit'+str(i),title=name,author='Ada' if not i else 'Maya',
            committer='Kai',authored_at='2026-01-01T10:00:00Z',committed_at='2026-01-02T10:00:00Z',
            sha=f'{i+1:040x}',depends_on=['commit'+str(i+1)] if i<2 else []))
    return rows

def adapt(rows):
    # No policy or labels are accepted from the records.
    if len(rows)!=len({r['id'] for r in rows}) or len(rows)!=len({r['title'].casefold() for r in rows}):
        raise ValueError('ambiguous input')
    return [Record(r['id'],r['id'],'projection','registry','gb1/demo','commit',r['title'],r['title'],r) for r in rows]

def cases():
    for f,q,v in zip(FIELDS,['Who authored Relay?','Who committed Relay?','When was Relay authored?',
            'When was Relay committed?','What is the full SHA of Relay?'],
            ['Ada','Kai','2026-01-01T10:00:00Z','2026-01-02T10:00:00Z','0'*39+'1']):
        yield f,q,v,['commit0']
    yield 'count','Count distinct commits Relay and Parser','2',['commit0','commit1']
    yield 'trace','Trace dependencies of Relay','Relay → Parser → Gateway',['commit0','commit1','commit2']
    yield 'missing','Who authored Unknown?','withhold',[]

class V3:
    def __init__(self,records):
        self.items=tuple(Item.capture(r,AUTH,'pub','grant') for r in records)
        self.resources=frozenset(r.resource for r in records)
    def ask(self,q):
        out=execute(q,self.items,AUTH,lambda a,s,f:a==AUTH and s<=self.resources and not f)
        return out.text if out.status=='answer' else 'withhold',list(out.documents),out.status

class Cypher:
    def __init__(self,db,records):
        from engine import query
        self.query=lambda sql,**args:query(db,sql,**args)
        self.query('CREATE CONSTRAINT lookup FOR (n:Entity) REQUIRE (n.group_id,n.name) IS UNIQUE')
        self.query('CREATE CONSTRAINT identity FOR (n:Entity) REQUIRE n.uuid IS UNIQUE')
        self.query('CALL db.awaitIndexes(120)')
        import jpype as j
        from engine import J
        data=J('java.util.ArrayList')()
        for r in records:
            data.add(J('java.util.HashMap')({**{k:r.metadata[k] for k in FIELDS},'name':r.title.lower(),
                'title':r.title,'uuid':r.document_id,'group_id':'registry','revision':r.projection,
                'parent':next(iter(r.metadata['depends_on']),None)}))
        self.query("UNWIND $data AS row CREATE (n:Entity) SET n=row",data=data)
        self.query("""MATCH (x:Entity {group_id:'registry'}),(y:Entity {group_id:'registry'})
                      WHERE x.parent=y.uuid CREATE (x)-[:RELATES_TO {name:'depends_on',group_id:'registry'}]->(y)""")
    def ask(self,q):
        plan=compile_question(q,AUTH)
        plan.validate(AUTH)
        op=plan.intent.value
        head="MATCH (x:Entity {group_id:'registry',name:$name}) "
        args=dict(name=plan.targets[0].name.lower())
        if op=='metadata':
            attr=plan.targets[0].attribute
            if attr not in FIELDS:raise ValueError
            out=self.query(head+'RETURN x[$attr] AS value,[x.uuid] AS ids',attr=attr,**args)
        elif op=='count':
            out=self.query(head+"""MATCH (y:Entity {group_id:'registry',name:$second})
                    UNWIND [x,y] AS v RETURN count(DISTINCT v.uuid) AS value, collect(DISTINCT v.uuid) AS ids""",
                    second=plan.targets[1].name.lower(),**args)
        elif op=='two-hop':
            out=self.query("""MATCH p=(x:Entity {group_id:'registry',name:$name})-[:RELATES_TO*2]->(y)
                    WHERE all(r IN relationships(p) WHERE r.name='depends_on' AND r.group_id='registry')
                    AND all(n IN nodes(p) WHERE n.group_id='registry')
                    RETURN [n IN nodes(p)|n.title] AS value,[n IN nodes(p)|n.uuid] AS ids""",**args)
        else:raise ValueError(op)
        if len(out)!=1:return 'withhold',[],'missing'
        v=out[0]['value']
        return (' → '.join(v) if op=='two-hop' else str(v)),list(out[0]['ids']),'answer'

def run(reader):
    for i in range(6):
        for field,q,value,ids in cases():
            with measure('first' if i==0 else 'warm',case=field,trial=i) as row:
                text,cited,status=reader.ask(q)
            with measure('verify'):
                clean=re.sub(r'\[S\d+\]','',text).strip()
                row.update(answer=text,status=status,citations=cited,correct=(
                    status=='missing' if value=='withhold' else
                    status=='answer' and (clean==value or clean.endswith(' '+value+'.') or clean.startswith(value+' '))),
                    witnesses=sorted(cited)==sorted(ids))

def main(arm,n):
    structured.observations=[]
    raw=scene(n)
    records=adapt(raw)
    with tempfile.TemporaryDirectory(dir=os.environ['GB_SCRATCH']) as tmp:
        with measure('lifecycle'):
            if arm=='v3':
                with measure('capture'):reader=V3(records)
                run(reader)
            else:
                with measure('startup'):
                    from engine import database
                    cm=database(Path(tmp)/'data')
                    db=cm.__enter__()
                try:
                    with measure('capture'):reader=Cypher(db,records)
                    run(reader)
                finally:cm.__exit__(None,None,None)
        print([(r['case'],r['answer'],r['correct'],r['witnesses']) for r in structured.observations if r.get('trial')==0])
        with open(f'meta-{arm}-{n}.json','x') as f:
            json.dump(dict(n=n,arm=arm,source=fingerprint(raw),raw=structured.observations),f,indent=1)

if __name__=='__main__':main(sys.argv[1],int(sys.argv[2]))
