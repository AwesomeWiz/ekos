"""Synthetic-only official Graphiti qualification. No production connection."""
import os, asyncio, datetime as dt, json, time, tempfile, logging, traceback
from pathlib import Path
os.environ.update(EMBEDDING_DIM='768',GRAPHITI_TELEMETRY_ENABLED='false',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',POSTHOG_DISABLED='true')
logging.disable(logging.CRITICAL)
from engine import database
import httpx
from openai import AsyncOpenAI
from graphiti_core import Graphiti
from graphiti_core.nodes import EpisodeType
from graphiti_core.driver.neo4j_driver import Neo4jDriver
from graphiti_core.embedder.client import EmbedderClient
from graphiti_core.cross_encoder.client import CrossEncoderClient
from graphiti_core.llm_client import LLMRuntime, LLMTransport, LLMConfig
from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient

model='qwen3:1.7b'
digest='8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7'
pin='a5beb1e3e68b9ab74eb54cfd186867f64f240e1a'
url='http://127.0.0.1:11434'
events=[(2,'Alice owns the Payments service effective January 1, 2026.'),
        (15,'Correction: Bob replaced Alice as owner of the Payments service effective January 10, 2026.')]
stats={'synthetic':True,'model':model,'digest':digest,'bge':pin,'calls':[],'embedding_batches':[],'steps':[]}
clock=time.perf_counter
import sys
direct='--direct' in sys.argv
output=Path('native-direct.json' if direct else 'official-local.json')
def save():
    output.write_text(json.dumps(stats,indent=2),encoding='utf8')

class Local(EmbedderClient):
    async def create(self,input_data):
        if isinstance(input_data,list) and len(input_data)==1: input_data=input_data[0]
        if type(input_data) is not str: raise TypeError('expected one text')
        return (await self.create_batch([input_data]))[0]
    async def create_batch(self,input_data_list):
        t=clock()
        out=self.encoder.encode(input_data_list,normalize_embeddings=True,show_progress_bar=False).tolist()
        stats['embedding_batches'].append([len(out),round(1000*(clock()-t),3)])
        return out

class Disabled(CrossEncoderClient):
    async def rank(self,query,passages):
        raise RuntimeError('Only RRF admitted')

async def guard(req):
    if req.url.host!='127.0.0.1' or req.url.port!=11434 or len(stats['calls'])>=40:
        raise RuntimeError('outside local budget')
async def log(res):
    await res.aread()
    if res.request.url.path.endswith('completions'):
        stats['calls'].append(dict(status=res.status_code,usage=res.json().get('usage'),ms=res.elapsed.total_seconds()*1000))

async def run(http,driver,embed):
    client=AsyncOpenAI(api_key='local',base_url=url+'/v1',http_client=http,max_retries=0)
    llm=OpenAIGenericClient(config=LLMConfig(model=model,temperature=0),client=client)
    g=Graphiti(driver,embedder=embed,cross_encoder=Disabled(),llm_runtime=LLMRuntime(model=LLMTransport(llm).model(model)))
    async def step(name,action):
        row=dict(name=name,first_call=len(stats['calls']))
        stats['steps'].append(row)
        start=clock()
        try:
            out=await asyncio.wait_for(action(),timeout=180)
            row['ok']=True
            return out
        except Exception as e:
            row.update(ok=False,error=type(e).__name__,frames=[f.name for f in traceback.extract_tb(e.__traceback__)[-6:]])
            if hasattr(e,'code'): row['code']=str(e.code)
            return None
        finally:
            row.update(ms=1000*(clock()-start),calls=len(stats['calls'])-row['first_call'])
            print(row,flush=True)
            save()
    try:
        await step('indexes',g.build_indices_and_constraints)
        if not stats['steps'][-1]['ok']:return
        await driver.execute_query("CALL db.awaitIndexes(120)")
        if direct:
            from direct import inspect_edges
            await driver.execute_query("CREATE INDEX gb1_scope IF NOT EXISTS FOR ()-[e:RELATES_TO]-() ON (e.group_id)")
            await driver.execute_query("CALL db.awaitIndexes(120)")
        for day,text in events:
            result=await step('add_episode',lambda:g.add_episode('record-'+str(day),text,'synthetic registry',
                dt.datetime(2026,1,day,tzinfo=dt.UTC),source=EpisodeType.text,group_id='gb1'))
            if result:
                stats['steps'][-1].update(episode=result.episode.uuid,nodes=len(result.nodes),edges=len(result.edges))
            if direct:
                stats.setdefault('prefixes',[]).append(await inspect_edges(driver,day))
                save()
        if direct:return
        question='Who owns the Payments service on January 16, 2026?'
        for i in range(3):
            found=await step('hybrid_rrf',lambda:g.search(question,group_ids=['gb1'],limit=8))
            if found is None:continue
            facts=[dict(fact=e.fact,episodes=e.episodes,start=str(e.valid_at),end=str(e.invalid_at)) for e in found.edges]
            stats['steps'][-1]['facts']=facts
            if i==0 and facts:
                prompt='Answer only from these facts. Cite episode UUIDs. If unsupported say unknown. '+question+' '+json.dumps(facts)
                answer=await step('application_reader',lambda:client.chat.completions.create(model=model,
                    messages=[dict(role='user',content=prompt)],temperature=0,max_tokens=256))
                if answer:stats['steps'][-1]['answer']=answer.choices[0].message.content
    finally:
        await g.close()
        save()

async def main():
    if output.exists(): raise FileExistsError(output)
    async with httpx.AsyncClient(trust_env=False,timeout=90,event_hooks={'request':[guard],'response':[log]}) as http:
        if not any(m['name']==model and m['digest']==digest for m in (await http.get(url+'/api/tags')).json()['models']):
            raise RuntimeError('Model mismatch')
        stats['ollama']=(await http.get(url+'/api/version')).json()['version']
        import torch
        from sentence_transformers import SentenceTransformer
        torch.set_num_threads(2)
        embed=Local()
        t=clock()
        embed.encoder=SentenceTransformer(str(Path(os.environ['BGE_HOME'])/pin),device='cpu',local_files_only=True)
        stats['embedding_load_ms']=1000*(clock()-t)
        t=clock()
        with tempfile.TemporaryDirectory(dir=os.environ['GB_SCRATCH']) as tmp, database(Path(tmp)/'gb',True) as (uri,pw):
            stats['startup_ms']=1000*(clock()-t)
            driver=await asyncio.to_thread(Neo4jDriver,uri,'neo4j',pw)
            await run(http,driver,embed)
        if direct:
            from structured import peak
            stats.update(cpu_ms=(time.process_time()-cpu)*1000,elapsed_ms=(clock()-start)*1000,peak_bytes=peak())
            save()

if __name__=='__main__':
    cpu,start=time.process_time(),clock()
    asyncio.run(main())
