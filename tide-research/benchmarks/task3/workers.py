"""No remote client. Synthetic event-time replay and optional pinned loopback probe."""
from dataclasses import replace, asdict
import json
from pathlib import Path
from time import monotonic, perf_counter_ns
from uuid import uuid4

from model_runtime.contracts import (Budget,Control,Device,Failure,GenerationRequest,ModelConfig,
                                     ModelId,Operation,Cancellation)
from model_runtime.placement import Job,Placement,Worker,Receipt
from multimodal_intelligence.runtime import Endpoint,QualificationAdapter


def pin(workers):
    return {w.name:(w.endpoint,w.config,w.hardware,w.quantization,w.admitted) for w in workers}


def fixtures():
    model=ModelId("ollama","fixture","a"*64)
    ops=frozenset({Operation.TEXT,Operation.VISION})
    config=ModelConfig(model,ops,2048,frozenset({Device.CPU}),max_images=1,image_tokens=1024,
                       quantizations=frozenset({"Q4"}))
    cpu=Worker("cpu",Endpoint("http://127.0.0.1:1","fixture"),config,"cpu","Q4",2400,0,True,
               True,200,450,0,0,1000,frozenset({Operation.TEXT}))
    gpu=replace(cpu,name="gpu",endpoint=Endpoint("https://gpu.invalid:443","fixture"),
                hardware="gpu",network_ms=30,inference_ms=80,resident=False,admitted=ops)
    return (cpu,gpu),Job(uuid4(),model,Operation.TEXT,5,Cancellation(),1000,128)


def simulate(strategy):
    workers,example=fixtures()
    time=0
    router=Placement(pin(workers),lambda:time)
    available=[0,0]
    totals=[0,0]
    seen=[]
    start=perf_counter_ns()
    for i in range(120):
        time=i*.15
        pool=[replace(w,queue_ms=max(0,round((available[j]-time)*1000)),healthy=j==0 or i%9!=0,
                      resident=w.resident or totals[j]>0) for j,w in enumerate(workers)]
        job=replace(example,nonce=uuid4(),deadline=time+2)
        def double(w,j):
            k=int(w.name=="gpu")
            available[k]=time+w.cost/1000
            totals[k]+=w.cost-w.queue_ms
            seen.append(dict(worker=k,queue_ms=w.queue_ms,latency_ms=w.cost,load_ms=0 if w.resident else w.load_ms))
            return Receipt(j.nonce,w.name,j.model,w.endpoint.runtime_version,j.schema,"verified")
        try:
            router.run(job,pool,double,strategy=strategy)
        except TimeoutError:
            pass
    horizon=max(18,*available)
    return dict(strategy=strategy,harness_us=(perf_counter_ns()-start)/120000,accepted=len(seen),
                throughput=len(seen)/horizon,busy_fraction=[t/1000/horizon for t in totals],
                **{k:sum(r[k] for r in seen)/len(seen) for k in ("queue_ms","latency_ms","load_ms")})


def local():
    model=ModelId("ollama","qwen3:1.7b","8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7")
    ep=Endpoint("http://127.0.0.1:11441","0.40.25")
    ops=frozenset({Operation.TEXT})
    config=ModelConfig(model,ops,2048,frozenset({Device.CPU}),quantizations=frozenset({"Q4_K_M"}))
    result=[]
    with QualificationAdapter(config,ep,allowlist=frozenset({ep.url}),authorized_synthetic=True) as adapter:
        for i in range(2):
            start=monotonic()
            job=Job(uuid4(),model,Operation.TEXT,start+59,Cancellation(),1800,128)
            worker=Worker("local",ep,config,"cpu","Q4_K_M",2048,0,bool(i),True,start+60,
                          5000,0,0,12000,ops)
            def invoke(w,j):
                if w!=worker or not w.endpoint.loopback or j.operation!=Operation.TEXT:
                    raise PermissionError
                control=Control(Budget(timeout_ms=int((j.deadline-monotonic())*1000),idle_ms=30000),j.cancel)
                probe=adapter.probe(control)
                if (probe.failure or probe.identity!=j.model or probe.quantization!=w.quantization
                        or j.operation not in probe.advertised):
                    raise RuntimeError(probe.failure)
                response=adapter.generate(GenerationRequest.text("Return exactly the word TEST.",16),control)
                if isinstance(response,Failure):
                    raise RuntimeError(response.code)
                result.append(dict(ms=(monotonic()-start)*1000,metrics=asdict(response.metrics),
                                   usage=asdict(response.usage),correct=response.text.strip()=="TEST"))
                if not result[-1]["correct"]:
                    raise ValueError
                return Receipt(j.nonce,w.name,response.model,probe.runtime_version,j.schema,"verified")
            Placement(pin([worker])).run(job,[worker],invoke)
    return dict(model=asdict(model),runtime=ep.runtime_version,quantization="Q4_K_M",measurements=result)


if __name__=="__main__":
    import sys
    live="--loopback" in sys.argv
    data=local() if live else [simulate(k) for k in ("static","round","capability","load","cost")]
    with Path(__file__).with_name("local.json" if live else "simulation.json").open("x") as f:
        json.dump(data,f,indent=2)
