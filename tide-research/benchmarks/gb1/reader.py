"""Post-hoc local reader sensitivity only, same retrieved facts and token cap."""
from pathlib import Path
import json,time,httpx
from official import digest,model,url
d=json.loads(Path('official-local.json').read_bytes())
assert d['synthetic'] is True and d['digest']==digest
facts=d['steps'][3]['facts']
prompt='Answer only from these facts. Cite episode UUIDs. If unsupported say unknown. Who owns the Payments service on January 16, 2026? '+json.dumps(facts)
assert len(prompt)<4096
out=[]
with httpx.Client(base_url=url,trust_env=False,timeout=90) as client:
    if not any(m['name']==model and m['digest']==digest for m in client.get('/api/tags').json()['models']):
        raise RuntimeError('Model mismatch')
    for i in range(3):
        t=time.perf_counter()
        r=client.post('/api/chat',json={'model':model,'stream':False,'think':False,
            'messages':[{'role':'user','content':prompt}],'options':{'temperature':0,'num_predict':256}}).raise_for_status().json()
        out.append(dict(ms=(time.perf_counter()-t)*1000,text=r['message']['content'],
            prompt=r.get('prompt_eval_count'),generated=r.get('eval_count'),reason=r.get('done_reason')))
print(out)
with open('reader.json','x') as f:json.dump(out,f,indent=2)
