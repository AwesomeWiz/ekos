from common import *
import official as o
import asyncio
data=dict(rows=[],stats=o.stats)
async def execute(http,driver,embed):
    client=o.AsyncOpenAI(api_key='local',base_url=o.url+'/v1',http_client=http,max_retries=0)
    llm=o.OpenAIGenericClient(config=o.LLMConfig(model=model,temperature=0),client=client)
    graph=o.Graphiti(driver,embedder=embed,cross_encoder=o.Disabled(),llm_runtime=o.LLMRuntime(model=o.LLMTransport(llm).model(model)))
    t=clock()
    await graph.build_indices_and_constraints()
    await driver.execute_query("CALL db.awaitIndexes(120)")
    data["schema"]=clock()-t
    group,docs,qs=next(groups())
    mapping={}
    for i,doc in enumerate(docs):
        t=clock()
        try:
            r=await asyncio.wait_for(graph.add_episode("SRC"+str(i),doc,"controlled memo",o.dt.datetime(2026,1,1 if i%2==0 else 15,tzinfo=o.dt.UTC),source=o.EpisodeType.text,group_id='cb3'),180)
            mapping[r.episode.uuid]="SRC"+str(i)
            info=[len(r.nodes),len(r.edges)]
        except Exception as e:info=type(e).__name__
        data.setdefault("writes",[]).append([i,clock()-t,info])
        print(i,info,flush=True)
        save("episodes",data)
    for j,case in enumerate(qs):
        t=clock()
        try:
            result=await graph.search(case[1],group_ids=["cb3"],limit=4)
            ctx="\n".join(" ".join(mapping.get(x,"") for x in e.episodes)+" "+e.fact+" "+str(e.valid_at)+" "+str(e.invalid_at) for e in result.edges)
            v,c,seen,extra=answer(case[1],ctx)
        except Exception as e:v,c,seen,extra="ERROR",[],[],dict(error=type(e).__name__)
        data["rows"].append(score(case,group+str(j),v,c,seen,seconds=clock()-t,**extra))
        save("episodes",data)
    await graph.close()
o.run=execute
asyncio.run(o.main())
save("episodes",data)
