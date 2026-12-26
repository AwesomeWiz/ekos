"""Loopback only. Frozen synthetic scenes, no application data or user prompts."""
from common import *
import urllib.request
http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def call(route,body=None):
    with http.open('http://127.0.0.1:11434/api/'+route,json.dumps(body).encode() if body else None,timeout=90) as f:
        return json.load(f)
dense='--dense' in sys.argv
ranked={x['case']:x['candidates'] for x in load('comparison') if x['architecture']=='B2' and not x['repeat']} if dense else {}
full='--full' in sys.argv
strict='--schema' in sys.argv or full or dense
model='qwen3:1.7b'
digest=next(x['digest'] for x in call('tags')['models'] if x['name']==model)
assert digest=='8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7'
if not strict: save('ollama',dict(version=call('version'),model=model,digest=digest))
rows=[]
for scene in read('questions')[:10]:
    cases=[c for c in scene['cases'] if c['id'].split('/')[-1] in ('synonym','combined')]
    for c in (cases if len(cases)==2 else scene['cases'][:2]):
        docs=eligible(scene,c)
        r=row('v3',c,'BGE-schema' if dense else 'Full-schema' if full else 'BM25-schema' if strict else 'BM25-Qwen',docs)
        r.update(scene=scene['id'],split=scene['split'],track='B')
        def generate():
            texts=strings(docs)
            ids,cost=timed(lambda:[next(i for i,d in enumerate(docs) if d.document_id==key) for key in ranked[c['id']]] if dense else bm25(c['question'],texts)[:len(texts) if full else 3])
            r['components']['rank']=cost['ms']
            r['candidates']=[docs[i].document_id for i in ids]
            prompt='Use records only. Return JSON {"answer":"exact requested values only","citations":["supporting id"]}. If unknown return empty answer and citations. Records:\n'+'\n'.join(texts[i] for i in ids)+'\nQuestion: '+c['question']
            r.update(calls=1,input_tokens=None,output_tokens=None)
            try:
                result=call('generate',dict(model=model,prompt=prompt,stream=False,think=False,format=(
                    dict(type='object',properties=dict(answer=dict(type='string'),citations=dict(type='array',
                    items=dict(type='string',enum=r['candidates']))),required=['answer','citations']) if strict else 'json'),
                    options=dict(temperature=0,num_ctx=2048,num_predict=96,seed=SEED)))
                r.update(input_tokens=result.get('prompt_eval_count'),output_tokens=result.get('eval_count'))
                for k in ('total_duration','load_duration','prompt_eval_duration','eval_duration'):
                    r['components'][k]=result.get(k,0)/1e6
                obj=json.loads(result['response'])
                ids=obj['citations']
                if not isinstance(ids,list) or not set(ids)<=set(r['candidates']) or not isinstance(obj['answer'],str):
                    raise ValueError()
                r.update(answer=obj['answer'],citations=ids,status='answer' if ids else 'missing')
                if bool(ids)!=bool(obj['answer']):r['failure']='inconsistent'
            except Exception as e:
                r['failure']=type(e).__name__
        _,cost=timed(generate)
        r.update(cost)
        rows.append(r)
        print(c['id'],r['ms'],r['failure'],flush=True)
labels=read('labels')
save('dense-arm' if dense else 'full-arm' if full else 'schema-arm' if strict else 'generation',[grade(r,labels[r['case']]) for r in rows])
