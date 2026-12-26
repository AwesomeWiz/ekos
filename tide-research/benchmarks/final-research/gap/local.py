"""Local-only generation on synthetic or approved public benchmark records."""
from base import *
import urllib.request
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
http=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect)
def api(route,payload=None):
    with http.open('http://127.0.0.1:11434/api/'+route,json.dumps(payload).encode() if payload else None,timeout=90) as f:
        return json.load(f)

def verify_model():
    pin=load('ollama')
    assert api('version')==pin['version']
    assert any(x['name']==pin['model'] and x['digest']==pin['digest'] for x in api('tags')['models'])
    return pin['model']

def generate(model,prompt,schema,ctx=2048):
    def query():
        return api('generate',dict(model=model,prompt=prompt,stream=False,think=False,format=schema,
            options=dict(temperature=0,num_ctx=ctx,num_predict=96,seed=SEED)))
    result,cost=timed(query)
    raw=result.get('response','')
    try:parsed=json.loads(raw)
    except ValueError:parsed=None
    return dict(cost,raw=raw,parsed=parsed,reason=result.get('done_reason'),
                tokens=[result.get('prompt_eval_count'),result.get('eval_count')],
                server_ns={k:result.get(k) for k in ('load_duration','total_duration','prompt_eval_duration','eval_duration')})

if __name__=='__main__':
    model=verify_model()
    index={r['case']['id']:r for r in data('matched')['observations']}
    inputs={c['id']:(c,eligible(s,c)) for s in read('questions') for c in s['cases']}
    results=[]
    for i,r in enumerate(load('schema-arm')):
        c,docs=inputs[r['case']]
        texts=strings(docs)
        order=index[c['id']]['ranks']['B1']['order']
        assert [docs[j].document_id for j in order[:3]]==r['candidates']
        for k in ((1,5) if i%2 else (5,1)):
            ids=[docs[j].document_id for j in order[:k]]
            prompt='Use records only. Return JSON {"answer":"exact requested values only","citations":["supporting id"]}. If unknown return empty answer and citations. Records:\n'+'\n'.join(texts[j] for j in order[:k])+'\nQuestion: '+c['question']
            schema=dict(type='object',properties=dict(answer=dict(type='string'),citations=dict(type='array',
                items=dict(type='string',enum=ids))),required=['answer','citations'])
            results.append(dict(case=c['id'],ids=ids,k=k,**generate(model,prompt,schema)))
    store('qwen',results)

