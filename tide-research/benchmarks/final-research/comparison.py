"""Only diagnostic cuts. They cannot certify closed-world answers."""
from common import *
from benchmarks.conversation import evaluate_v2 as v2
from services.review_language import wording, Identifier, Clarification
from dataclasses import replace
from intelligence.entity_conversation import Record
from collections import defaultdict

def ranking(q,docs,vec):
    texts=strings(docs)
    lex=[docs[i] for i in bm25(q,texts)]
    dense=sorted(docs,key=lambda d:-float(vec[q]@vec[texts[docs.index(d)]]))
    return dict(B1=lex,B2=dense,B3=graph_order(lex),
        B4=sorted(docs,key=lambda d:-(1/(60+lex.index(d))+1/(60+dense.index(d)))),
        B5=dense if q.lower().startswith(('describe','explain')) else lex)

def perturb():
    for scene in read('questions'):
        title=scene['records'][0]['title']
        if not re.fullmatch('[a-z ]+',title) or len(title)<5:continue
        v=scene['records'][0]
        for tag,text in dict(clean=title,insert=title[:2]+'z'+title[2:],delete=title[1:],
                substitution='z'+title[1:],transpose=title[1]+title[0]+title[2:],
                join=title.replace(' ',''),split=title[:2]+' '+title[2:],prefix=title[:4],
                abbreviation=title[:3],alias=v['aliases'][0],synonym=title,paraphrase=title,
                identifier=title+'-001',absent='invisible package',multi=title,follow='that').items():
            q={'synonym':'Who built ','paraphrase':'Who was the author of '}.get(tag,'Who authored ')+text
            if tag=='multi':q+=' and who committed '+title
            c=dict(id=scene['id']+'/'+tag,question=q+'?')
            if tag=='follow':c['previous']='Who committed '+title+'?'
            gold=[] if tag in ('identifier','absent','abbreviation') else [v['id']]
            values=[v['author']] if gold else []
            if tag=='multi':values.append(v['committer'])
            yield scene,c,dict(sources=gold,values=values,status='answer' if gold else 'withhold')

def paired(vec):
    v3=read('questions')
    probes=list(perturb())
    save('probes',[dict(scene=s['id'],case=c,label=l) for s,c,l in probes])
    rows=[]
    for i in range(3):
        for s,c in [(s,c) for s in v3 for c in s['cases']]:
            docs=eligible(s,c)
            modes=['P1','B6','ABL-CONT']
            for mode in modes[i:]+modes[:i]:
                rows.append(run_typed(s,c,mode,docs,i))
            ranked,cost=timed(lambda:ranking(c['question'],docs,vec))
            for mode,order in ranked.items():
                r=run_typed(s,c,mode,order[:3],i)
                r.update(corpus=len(docs),eligible=[d.document_id for d in docs],
                         candidates=[d.document_id for d in order[:3]],diagnostic=True)
                r['components']['shared_rank_bundle']=cost['ms']
                rows.append(r)
    labels=read('labels')
    save('comparison',[grade(r,labels[r['case']]) for r in rows])
    results=[]
    for s,c,l in probes:
        docs=eligible(s,c)
        ranks=ranking(c['question'],docs,vec)
        for mode in ['normalized','literal',*ranks]:
            subset=ranks[mode][:3] if mode in ranks else docs
            r=row('probe',c,mode,docs)
            def attempt():
                try:
                    if mode=='normalized':r['query']=wording(c['question'],subset)
                    typed(r,subset,c.get('previous'))
                except (Identifier,Clarification) as e:
                    r['status']=type(e).__name__
            _,cost=timed(attempt)
            r.update(cost,scene=s['id'],normalized=r['query'],query=c['question'])
            if mode in ranks:r['candidates']=[d.document_id for d in subset]
            grade(r,l)
            if not l['sources']:r['correct']=r['abstention']=not r['citations'] and r['status'] not in ('answer','extract')
            results.append(r)
    save('robust',results)

def external(path,model):
    raw=Path(path).read_bytes()
    assert hashlib.sha256(raw).hexdigest()=='8da095a819af6db3c14877c6df2d4d29960e41d1a63dd1fa853507bd2a616af5'
    sample=random.Random(SEED).sample(json.loads(raw),32)
    docs=[json.dumps([x['table']['table'],[p['text'] for p in x['paragraphs']]],ensure_ascii=False) for x in sample]
    questions=[(i,q) for i,x in enumerate(sample) for q in x['questions']]
    def encode(xs):
        return model.encode(xs,normalize_embeddings=True,batch_size=4)
    d,index=timed(lambda:encode(docs))
    qv,queries=timed(lambda:encode([q['question'] for _,q in questions]))
    rows=[]
    for v,(i,q) in zip(qv,questions):
        lex,cost=timed(lambda:bm25(q['question'],docs))
        dense,dcost=timed(lambda:(-d@v).argsort().tolist())
        hybrid=sorted(lex,key=lambda k:-(1/(60+lex.index(k))+1/(60+dense.index(k))))
        rows.append(dict(case=q['uid'],parent=sample[i]['table']['uid'],bm25_ms=cost['ms'],dot_ms=dcost['ms'],
                         ranks=[a.index(i)+1 for a in (lex,dense,hybrid)]))
    save('external',dict(index=index,queries=queries,parents=[x['table']['uid'] for x in sample],rows=rows))

if __name__=='__main__':
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(2)
    model_id='a5beb1e3e68b9ab74eb54cfd186867f64f240e1a'
    model,start=timed(lambda:SentenceTransformer(str(Path.home()/'.cache/huggingface/hub/models--BAAI--bge-base-en-v1.5/snapshots'/model_id),device='cpu',local_files_only=True))
    corpus=[(s,c) for s in read('questions') for c in s['cases']]+[(s,c) for s,c,_ in perturb()]
    texts=sorted({t for s,c in corpus for t in [c['question'],*strings(eligible(s,c))]})
    vectors,cost=timed(lambda:model.encode(texts,normalize_embeddings=True,batch_size=8))
    save('embedding',dict(snapshot=model_id,cold=start,batch=cost,n=len(texts),max_tokens=model.max_seq_length))
    paired(dict(zip(texts,vectors)))
    if len(sys.argv)>1:external(sys.argv[1],model)

