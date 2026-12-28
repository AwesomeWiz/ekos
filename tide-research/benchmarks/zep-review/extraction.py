"""Synthetic loopback-only Graphiti component trial."""
import asyncio, time, json, datetime as dt, httpx
from openai import AsyncOpenAI
from graphiti_core.llm_client import LLMRuntime, LLMTransport, LLMConfig
from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient
from graphiti_core.graphiti_types import GraphitiClients
from graphiti_core.nodes import EpisodicNode,EpisodeType
from graphiti_core.utils.maintenance.node_operations import extract_nodes
from graphiti_core.utils.maintenance.edge_operations import extract_edges

async def main():
    name='qwen3:1.7b'
    url='http://127.0.0.1:11434'
    calls=[]
    async def log(res):
        await res.aread()
        if res.request.url.path.endswith('completions'):
            obj=res.json()
            calls.append(dict(status=res.status_code,usage=obj.get('usage'),ms=res.elapsed.total_seconds()*1000))
    async with httpx.AsyncClient(trust_env=False,timeout=90,event_hooks={'response':[log]}) as http:
        assert any(m['name']==name and m['digest']=='8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7' for m in (await http.get(url+'/api/tags')).json()['models'])
        client=AsyncOpenAI(api_key='local',base_url=url+'/v1',http_client=http,max_retries=0)
        llm=OpenAIGenericClient(config=LLMConfig(model=name,temperature=0),client=client)
        runtime=LLMRuntime(model=LLMTransport(llm).model(name))
        # Only the prompt runtime is required by the two extraction functions.
        clients=GraphitiClients.model_construct(llm_runtime=runtime)
        trials=[]
        prior=[]
        for day,text in [(2,'Alice owns the Payments service effective January 1, 2026.'),(15,'Correction: Bob replaced Alice as owner of the Payments service effective January 10, 2026.')]:
            stamp=dt.datetime(2026,1,day,tzinfo=dt.UTC)
            ep=EpisodicNode(name='ownership',group_id='synthetic',source=EpisodeType.text,source_description='synthetic registry',content=text,valid_at=stamp)
            r={'episode':text}
            begin=time.perf_counter()
            first=len(calls)
            try:
                nodes,_=await extract_nodes(clients,ep,prior)
                r['nodes']=[n.name for n in nodes]
                edges,_=await extract_edges(clients,ep,nodes,prior,{},group_id='synthetic')
                r['facts']=[(e.name,e.fact,str(e.valid_at),str(e.invalid_at)) for e in edges]
            except Exception as err:
                r['error']=type(err).__name__
                print(str(err)[:170])
            r.update(ms=1000*(time.perf_counter()-begin),calls=calls[first:])
            prior.append(ep)
            trials.append(r)
            print(r)
        with open('extraction.json','x') as f:json.dump(trials,f,indent=2)
asyncio.run(main())
