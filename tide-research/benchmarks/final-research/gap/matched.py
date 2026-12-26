"""Factor ranking, packing and reader. No scoring labels used in this file."""
from base import *
from intelligence.entity_conversation import answer_turn, Record
from statistics import median
import random
KS=(1,3,5,10,20,'all')
LIMITS=(512,1024,'all')
READERS=['v2','eager','progressive']
RANKS=['B1','B2','B3','B4','B5','input']

def batch():
    for s in read('questions'):
        for c in s['cases']:
            yield s['id'],c,eligible(s,c)

def blind(scenes):
    seen=set()
    for s in scenes:
        if s['scope']!='synthetic-eligible-only':raise ValueError('synthetic only')
        records=s['records']
        if len({r['id'] for r in records})!=len(records):raise ValueError('duplicate IDs')
        docs=[Record(r['id'],r['id'],'snapshot',s['id'],'fixture/repo',r['kind'],r['title'],r['text'],r) for r in records]
        for c in s['cases']:
            if c['id'] in seen:raise ValueError('repeated case')
            seen.add(c['id'])
            yield s['id'],c,docs

def pack(order,texts,k,limit):
    count=0
    out=[]
    for j in order[:None if k=='all' else k]:
        size=len(texts[j].encode())+int(bool(out))
        if limit!='all' and count+size>limit:break
        out.append(j)
        count+=size
    return tuple(out),count

def encode(cases):
    if not any(docs for _,_,docs in cases):return {},{}
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(2)
    pin=load('embedding')['snapshot']
    path=Path.home()/'.cache/huggingface/hub/models--BAAI--bge-base-en-v1.5/snapshots'/pin
    model,setup=timed(lambda:SentenceTransformer(str(path),device='cpu',local_files_only=True))
    texts=sorted(set(t for _,_,docs in cases for t in strings(docs)))
    queries=sorted(set(c['question'] for _,c,docs in cases if docs))
    outputs={}
    costs=dict(model=pin,setup=setup)
    for name,b in [('docs',texts),('queries',queries)]:
        vec,cost=timed(lambda:model.encode(b,normalize_embeddings=True,batch_size=8))
        outputs.update(zip(b,vec))
        costs[name]=dict(n=len(b),**cost)
    return outputs,costs

def ranks(method,q,docs,texts,vec):
    if method=='input':return list(range(len(docs)))
    if method=='B5':method='B2' if q.lower().startswith(('describe','explain')) else 'B1'
    if method!='B1' and method!='B3':
        dense=sorted(range(len(docs)),key=lambda j:-float(vec[q]@vec[texts[j]]))
        if method=='B2':return dense
    lex=bm25(q,texts)
    if method=='B1':return lex
    if method=='B3':
        byid={r.document_id:i for i,r in enumerate(docs)}
        return [byid[r.document_id] for r in graph_order([docs[i] for i in lex])]
    return sorted(range(len(docs)),key=lambda j:-(1/(60+lex.index(j))+1/(60+dense.index(j))))

def run_reader(method,c,docs):
    prior=c.get('previous')
    if method=='v2':
        keys={d.resource for d in docs}
        res=answer_turn(c['question'],docs,AUTH,lambda a,s,f:a==AUTH and s<=keys and not f,previous=prior)
        return dict(answer=res.text,status=res.status,citations=list(res.documents))
    r=dict(query=c['question'],components={})
    typed(r,docs,prior,method=='eager')
    return r

def measure(fn,n=3):
    samples=[]
    for i in range(n):
        v,cost=timed(fn)
        if i:assert v==first
        else:first=v
        samples.append(cost)
    return first,samples

def evaluate(cases,vec):
    for scene,c,docs in cases:
        ids=[d.document_id for d in docs]
        texts,serialize=measure(lambda:strings(docs))
        rank_data={}
        plans={}
        reads={}
        counter=0
        for mode in RANKS:
            order,cost=measure(lambda:ranks(mode,c['question'],docs,texts,vec))
            assert sorted(order)==list(range(len(docs)))
            rank_data[mode]=dict(order=order,cost=cost)
            for k in KS:
                for limit in LIMITS:
                    (indexes,size),packing=measure(lambda:pack(order,texts,k,limit))
                    key=','.join(map(str,indexes))
                    plans[f'{mode}/{k}/{limit}']=[key,size,packing]
                    if key in reads:continue
                    subset=[docs[j] for j in indexes]
                    group=reads[key]={}
                    for repeat in range(3):
                        offset=(repeat+counter)%3
                        for m in READERS[offset:]+READERS[:offset]:
                            result,ms=timed(lambda:run_reader(m,c,subset))
                            assert set(result['citations'])<={r.document_id for r in subset}
                            if not repeat:group[m]=dict(output=result,cost=[])
                            else:assert all(group[m]['output'][k]==result[k] for k in ('status','answer','citations'))
                            group[m]['cost'].append(ms)
                    counter+=1
        yield dict(scene=scene,case=c,ids=ids,serialize=serialize,ranks=rank_data,plans=plans,reads=reads)

if __name__=='__main__':
    if sys.argv[1:]:
        import jsonschema
        inputs=json.loads(Path(sys.argv[1]).read_bytes())
        jsonschema.validate(inputs,json.loads((HERE/'input.schema.json').read_bytes()))
        cases=list(blind(inputs))
        name='blind'
    else:
        assert preserve()==87
        cases=list(batch())
        name='matched'
    vec,costs=encode(cases)
    store(name,dict(encoding=costs,observations=list(evaluate(cases,vec))))

