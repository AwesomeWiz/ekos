"""Additional official LightRAG local graph smoke. Synthetic documents only."""
import tempfile
from ai import *
from lightrag import LightRAG
from lightrag.utils import EmbeddingFunc

calls=[]
async def embed(texts,**kw):
    return encoder.encode(texts,normalize_embeddings=True)

async def generate(prompt,system_prompt=None,history_messages=None,**kw):
    t=clock()
    messages=([dict(role="system",content=system_prompt)] if system_prompt else [])+(history_messages or [])+[dict(role="user",content=prompt)]
    r=api("chat",dict(model=model,stream=False,think=False,options=dict(num_ctx=4096,temperature=0,num_predict=512),messages=messages))
    calls.append([clock()-t,r.get("prompt_eval_count"),r.get("eval_count")])
    return r["message"]["content"]

async def pilot(tmp):
    rag=LightRAG(working_dir=tmp,llm_model_func=generate,llm_model_name=model,
        embedding_func=EmbeddingFunc(embedding_dim=768,max_token_size=512,func=embed),
        tokenizer=Tokenizer("cl100k_base",tok),entity_extract_max_gleaning=0,llm_model_max_async=1,
        max_parallel_insert=1,enable_llm_cache=False)
    await rag.initialize_storages()
    _,docs,questions=list(cases())[-1]
    try:
        for i,text in enumerate([docs[0]," ".join(docs[1:])]):
            t=clock()
            await rag.ainsert(text,file_paths=[f"history{i}"])
            out["results"].append(dict(stage="write",seconds=clock()-t,calls=len(calls),
                nodes=len(await rag.chunk_entity_relation_graph.get_all_labels())))
        for q,ans,support in questions:
            t=clock()
            response=await rag.aquery(q,param=QueryParam(mode="hybrid",top_k=5,chunk_top_k=4,enable_rerank=False,
                response_type="One short answer with source references. Say unknown if unsupported."))
            out["results"].append(dict(stage="query",seconds=clock()-t,calls=len(calls),response=str(response)))
    finally:
        await rag.finalize_storages()

with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(pilot(tmp))
out.update(seconds=clock()-start,cpu=time.process_time()-cpu,peak=peak(),calls=calls)
with open("graph.json","x") as fp:json.dump(out,fp,indent=1)
