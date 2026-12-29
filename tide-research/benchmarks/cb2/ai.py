"""Matched raw-document context pilots. Run from cb2, no external inference."""
import asyncio,os,sys,json,time,re,hashlib,urllib.request
from types import SimpleNamespace as NS
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/'gb1'))
from structured import peak
clock=time.perf_counter
start=clock()
cpu=time.process_time()
import tiktoken
tok=tiktoken.get_encoding("cl100k_base")
tiktoken.get_encoding("o200k_base")
from lightrag.operate import naive_query
from lightrag.utils import Tokenizer
from lightrag.base import QueryParam
from graphrag.query.structured_search.basic_search.basic_context import BasicSearchContext,TextUnit
import torch
from sentence_transformers import SentenceTransformer
torch.set_num_threads(2)
pin='a5beb1e3e68b9ab74eb54cfd186867f64f240e1a'
encoder=SentenceTransformer(str(Path(os.environ["BGE_HOME"])/pin),device="cpu",local_files_only=True)
cache=Path(os.environ["GB_SCRATCH"]).resolve().parent
def api(path,body=None):
    req=urllib.request.Request("http://127.0.0.1:11434/api/"+path,
        None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    return json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=150))
model="qwen3:1.7b"
digest=next(m['digest'] for m in api("tags")["models"] if m["name"]==model)
assert digest.startswith("8f68893c685c")
out=dict(bge=pin,model=digest,runtime=api("version"),startup=clock()-start,results=[])
def dataset(path):
    blob=(cache/path).read_bytes()
    assert hashlib.sha256(blob).hexdigest()==next(d["sha256"] for d in json.loads(
        (root.parent/"final-research/gap/datasets.json").read_bytes()) if d["path"]==path)
    return json.loads(blob)

def cases():
    for j,x in enumerate(dataset("fr-gap-inputs/hotpot.json")["rows"][:2]):
        r=x["row"]
        c=r["context"]
        docs=[title+": "+" ".join(s) for title,s in zip(c["title"],c["sentences"])]
        support={c["title"].index(k) for k in r["supporting_facts"]["title"]}
        yield "hot"+str(j),docs,[(r["question"],r["answer"],support)]
    t=dataset("fr-tatqa-dev.json")[0]
    docs=["\n".join("|".join(row) for row in t["table"]["table"])]+[r["text"] for r in t["paragraphs"]]
    yield "tat",docs,[(q["question"],str(q["answer"][0] if isinstance(q["answer"],list) else q["answer"]),
        {int(p) for p in q["rel_paragraphs"]}|({0} if "table" in q["answer_from"] else set())) for q in [t["questions"][0],t["questions"][4]]]
    yield "history",["January 1 memo: Inez owns the Delta service.","February 8 correction: effective January 16, Ravi replaced Inez as owner of Delta.","Ravi reports to Marta.","Delta ticket 19 has reviewers Max and Li. No primary reviewer has been chosen."],[
        ("According to the correction who owned Delta on January 20?","Ravi",{1}),
        ("Who manages the corrected January 20 owner of Delta?","Marta",{1,2}),
        ("Who owned Delta according to the January 1 memo?","Inez",{0}),
        ("What was Delta's budget?","unknown",set()),
        ("Who was the sole primary reviewer of ticket 19?","unknown",set())]

class Vectors:
    cosine_better_than_threshold=-1
    def __init__(self,docs):
        self.docs=docs
        self.matrix=encoder.encode(docs,normalize_embeddings=True)
    def rank(self,text,k):
        return (self.matrix@encoder.encode(text,normalize_embeddings=True)).argsort()[::-1][:k]
    def similarity_search_by_text(self,text,text_embedder,k):
        return [NS(document=NS(id=str(i))) for i in self.rank(text,k)]
    async def query(self,text,top_k,**kw):
        return [dict(content=self.docs[i],file_path=str(i),id=str(i)) for i in self.rank(text,top_k)]

async def ask(arm,docs,v,q):
    if arm=="MS":
        builder=BasicSearchContext(None,v,[TextUnit(id=str(i),short_id=str(i),text=d) for i,d in enumerate(docs)],tok)
        return builder.build_context(q,k=4,max_context_tokens=3000).context_chunks
    result=await naive_query(q,v,QueryParam(mode="naive",only_need_context=True,chunk_top_k=4,
        max_total_tokens=4000,enable_rerank=False),dict(tokenizer=Tokenizer('cl100k_base',tok),role_llm_funcs={"query":api}))
    return result.content

def norm(s):
    return " ".join(re.sub(r"\b(a|an|the)\b"," ",re.sub(r"[^\w\s.-]","",s.lower())).split())

async def main():
    for group,source,qs in cases():
        docs=[f"SRC{i} "+d for i,d in enumerate(source)]
        for a,arm in enumerate(("MS","LR")):
            t=clock()
            if group=="history":
                old=Vectors(docs[:1])
                u=clock()
                old.matrix=__import__('numpy').vstack([old.matrix,encoder.encode(docs[1:],normalize_embeddings=True)])
                old.docs=docs
                v=old
                out.setdefault("append_s",{})[arm]=clock()-u
            else:
                v=Vectors(docs)
            index=clock()-t
            for j,(q,answer,support) in enumerate(qs):
                t=clock()
                context=await ask(arm,docs,v,q)
                assert isinstance(context,str)
                retrieval=clock()-t
                result=api("chat",dict(model=model,stream=False,think=False,format="json",
                    options=dict(temperature=0,num_ctx=4096,num_predict=112,seed=17),
                    messages=[dict(role="system",content='Use only supplied evidence. Give JSON {"answer":"short exact answer only","sources":["SRC0"]}. Cite only relevant SRC labels. If ambiguous or absent answer unknown and give no sources.'),
                    dict(role="user",content=context+"\nQuestion: "+q)]))
                total=clock()-t
                try:
                    obj=json.loads(result["message"]["content"])
                    pred=str(obj["answer"])
                    cited=set(map(int,re.findall(r"SRC(\d+)",str(obj.get("sources",[])))))
                except Exception:
                    pred="INVALID"; cited=set()
                seen=set(map(int,re.findall(r"SRC(\d+)",context)))
                row=dict(group=group,arm=arm,case=j,index_s=index if not j else 0,context_s=retrieval,seconds=total,
                    prompt=result.get("prompt_eval_count"),completion=result.get("eval_count"),
                    match=norm(answer)==norm(pred),abstain=norm(pred)=="unknown",seen=sorted(seen),
                    need=len(support),recalled=len(support&seen),cited=len(cited),supported=len(cited&support&seen),
                    exact_citations=cited==support and cited<=seen,output_hash=hashlib.sha256(pred.encode()).hexdigest())
                out["results"].append(row)
                print(group,arm,j,row['match'],flush=True)
    out.update(seconds=clock()-start,cpu=time.process_time()-cpu,peak=peak())
    with open("ai.json","x") as fp:json.dump(out,fp,indent=2)
if __name__=="__main__":asyncio.run(main())
