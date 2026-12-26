"""Offline label-free typed replay for separately authored public synthetic cases.
A file contains only prefiltered synthetic scenes, never a live ACL.
"""
from common import *
from intelligence.entity_conversation import Record

def predict(scenes):
    predictions=[]
    seen=set()
    for s in scenes:
        assert s['scope']=='synthetic-eligible-only' and set(s)=={'scope','id','records','cases'}
        ids=[d['id'] for d in s['records']]
        assert 0<len(set(ids))==len(ids)<=256
        docs=[Record(d['id'],d['id'],'snapshot',s['id'],'fixture/repo',d['kind'],d['title'],d['text'],d) for d in s['records']]
        for c in s['cases']:
            assert c['id'] not in seen and set(c)<={'id','question','previous'}
            seen.add(c['id'])
            for mode in ('B1','B6','P1','ABL-CONT'):
                cut=docs
                if mode=='B1':
                    cut=[docs[i] for i in bm25(c['question'],strings(docs))[:3]]
                r=run_typed(dict(s,split='independent'),c,mode,cut)
                r.update(dataset='blind',eligible=ids,corpus=len(ids))
                if mode=='B1':r.update(candidates=[d.document_id for d in cut],diagnostic=True)
                for k in ('correct','expected','unsupported','completeness','abstention'):del r[k]
                predictions.append(r)
    return predictions

if __name__=='__main__':
    from argparse import ArgumentParser
    p=ArgumentParser()
    p.add_argument('operation',choices=['predict','grade'])
    p.add_argument('input',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--labels',type=Path)
    a=p.parse_args()
    raw=json.loads(a.input.read_bytes())
    if a.operation=='predict':
        assert a.labels is None
        rows=predict(raw)
    else:
        gold=json.loads(a.labels.read_bytes())
        assert set(gold)=={r['case'] for r in raw}
        rows=[grade(r,gold[r['case']]) for r in raw]
    with a.output.open('x',encoding='utf8') as f:json.dump(rows,f,ensure_ascii=False)

