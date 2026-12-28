"""Cleaned oracle-file adaptation. All other sampled sessions become distractors."""
import json,hashlib,os,sys,time
from collections import Counter
from pathlib import Path
from graphiti_core.search.search_utils import rrf
from graphiti_core.embedder.client import EmbedderClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'final-research'))
from common import bm25
import torch,asyncio
from sentence_transformers import SentenceTransformer
torch.set_num_threads(2)
pin='a5beb1e3e68b9ab74eb54cfd186867f64f240e1a'
class Local(EmbedderClient):
    async def create(self,input_data):
        return (await self.create_batch([input_data]))[0]
    async def create_batch(self,input_data_list):
        return model.encode(input_data_list,batch_size=6,normalize_embeddings=True,show_progress_bar=False).tolist()
blob=(Path(os.environ['ZEP_CACHE'])/'lme.json').read_bytes()
assert hashlib.sha256(blob).hexdigest()=='821a2034d219ab45846873dd14c14f12cfe7776e73527a483f9dac095d38620c'
corpus=json.loads(blob)
counts=Counter(q['question_type'] for q in corpus)
sample=[]
for typ in sorted(counts):
    sample.extend([q for q in corpus if q['question_type']==typ and q['answer_session_ids'] and not q['question_id'].endswith('_abs')][:2])
docs={}
for q in sample:
    for key,session in zip(q['haystack_session_ids'],q['haystack_sessions'],strict=True):
        s='\n'.join(t['role']+' '+t['content'] for t in session)
        assert docs.setdefault(key,s)==s
ids=sorted(docs)
print(counts,len(sample),len(ids))
t=time.perf_counter()
model=SentenceTransformer(str(Path.home()/'.cache/huggingface/hub/models--BAAI--bge-base-en-v1.5/snapshots'/pin),device='cpu',local_files_only=True)
load_ms=(time.perf_counter()-t)*1000
texts=[docs[i] for i in ids]
t=time.perf_counter()
vec=asyncio.run(Local().create_batch(texts+[q['question'] for q in sample]))
batch_ms=(time.perf_counter()-t)*1000
out=[]
for q,v in zip(sample,vec[len(ids):],strict=True):
    a=[ids[j] for j in bm25(q['question'],texts)]
    b=[ids[j] for j in sorted(range(len(ids)),key=lambda i:-sum(x*y for x,y in zip(vec[i],v)))]
    rankings={'bm25':a,'bge':b,'graphiti_rrf_default':rrf([a,b])[0],
       'fr1_rrf':sorted(ids,key=lambda i:-(1/(60+a.index(i))+1/(60+b.index(i))))}
    required=set(q['answer_session_ids'])
    assert required<=set(ids)
    out.append(dict(id=q['question_id'],kind=q['question_type'],required=len(required),
        ranks={k:sorted(r.index(i)+1 for i in required) for k,r in rankings.items()}))
with open('lme-results.json','x') as f:json.dump(dict(counts=counts,ids=ids,load_ms=load_ms,batch_ms=batch_ms,rows=out),f,indent=2)
for m in rankings:print(m,[sum(max(r['ranks'][m])<=k for r in out) for k in (1,3,5,10)])
