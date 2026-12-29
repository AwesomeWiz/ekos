from common import *
import ai,asyncio,tempfile
from lightrag import LightRAG
from lightrag.utils import EmbeddingFunc
calls=[]
async def embed(texts,**kw):return ai.encoder.encode(texts,normalize_embeddings=True)
async def generate(prompt,system_prompt=None,history_messages=None,**kw):
    t=clock()
    messages=([dict(role="system",content=system_prompt)] if system_prompt else [])+(history_messages or [])+[dict(role="user",content=prompt)]
    r=api("chat",dict(model=model,stream=False,think=False,options=dict(num_ctx=4096,temperature=0,num_predict=512),messages=messages))
    calls.append([clock()-t,r.get("prompt_eval_count"),r.get("eval_count")])
    return r["message"]["content"]
async def main(tmp):
    data=dict(rows=[],writes=[],calls=calls,startup=clock()-start)
    rag=LightRAG(working_dir=tmp,llm_model_func=generate,llm_model_name=model,
        embedding_func=EmbeddingFunc(embedding_dim=768,max_token_size=512,func=embed),
        tokenizer=ai.Tokenizer("cl100k_base",ai.tok),entity_extract_max_gleaning=0,llm_model_max_async=1,
        max_parallel_insert=1,enable_llm_cache=False)
    await rag.initialize_storages()
    group,docs,qs=next(groups())
    try:
        for i,d in enumerate(docs):
            t=clock()
            await rag.ainsert(f"SRC{i} "+d,file_paths=[f"SRC{i}"])
            data["writes"].append(dict(seconds=clock()-t,calls=len(calls),nodes=len(await rag.chunk_entity_relation_graph.get_all_labels())))
            save("hybrid",data)
        for j,case in enumerate(qs):
            t=clock()
            try:
                ctx=await rag.aquery(case[1],param=ai.QueryParam(mode="hybrid",top_k=4,chunk_top_k=4,only_need_context=True,enable_rerank=False))
                v,c,seen,extra=answer(case[1],ctx or "")
            except Exception as e:v,c,seen,extra="ERROR",[],[],dict(error=type(e).__name__)
            data["rows"].append(score(case,group+"#"+str(j),v,c,seen,seconds=clock()-t,calls=len(calls),**extra))
            save("hybrid",data)
    finally:await rag.finalize_storages()
    save("hybrid",data)
with tempfile.TemporaryDirectory() as tmp:asyncio.run(main(tmp))
