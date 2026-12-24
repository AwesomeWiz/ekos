"""CPU-only synthetic acquisition and maintenance experiments."""
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter_ns, process_time_ns
import tracemalloc
from statistics import mean

from benchmarks.conversation.evaluate_v2 import AUTH
from intelligence.eligible_snapshot import EligibleIndex
from intelligence.entity_conversation import Record, lexical_order
from intelligence.knowledge import Kind, Proof, Item
from intelligence.knowledge_execution import resolve
from intelligence.knowledge_plan import Target
from intelligence.incremental import MaintenanceTurn

ROOT = Path(__file__).parent


def timed(f):
    start,cpu = perf_counter_ns(),process_time_ns()
    value = f()
    return value,dict(ms=(perf_counter_ns()-start)/1e6,cpu_ms=(process_time_ns()-cpu)/1e6)


def scope(n):
    # Filter before any tokenization, indexing or ranking.
    return tuple(Record(str(i),str(i),"v1",f"source{i%7}",f"org/team{i%7}","commit",
                        f"Relay job {i}","Relay scheduler operations",
                        {"aliases":["package bridge"] if i in (0,n-1) else [f"task {i}"],
                         "depends_on":[str(i-7)] if i>=7 else []})
                 for i in range(n+1) if i<n)


def queries(n):
    return [("package bridge","ambiguous"),("task 1","resolved"),("Relay job 2","resolved"),
            ("absent queue","missing"),("package bridge in org/team0",
             "ambiguous" if (n-1)%7==0 else "resolved")]


def state(binding):
    return binding.state.value if binding.state.value in ("resolved","ambiguous") else "missing"


def scale(n):
    rows=scope(n)
    revision=[1]
    current=lambda:revision[0]==1
    tracemalloc.start()
    index,build=timed(lambda:EligibleIndex(rows,current,n))
    peak=tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    results=[]
    for name,expected in queries(n):
        target=Target(name,"commit","author")
        def progressive():
            try:
                return index.lookup(target,1)
            except OverflowError:
                return index.lookup(target,3)
        for label,run in (
            ("full",lambda:(resolve(target,rows),len(rows))),
            ("lexical3",lambda:(resolve(target,lexical_order(name,rows)[:3]),3)),
            ("indexed3",lambda:index.lookup(target,3)),
            ("progressive1to3",progressive)):
            (binding,reads),cost=timed(run)
            results.append(dict(mode=label,query=name,expected=expected,actual=state(binding),
                                examined=reads,correct=state(binding)==expected,**cost))
    revision[0]=2
    try:
        index.lookup(target)
        raise AssertionError("stale")
    except PermissionError:
        pass
    del index
    changed=(*rows[:-1],replace(rows[-1],metadata={"aliases":["new service"]}))
    updated,cost=timed(lambda:EligibleIndex(changed,lambda:revision[0]==2,n))
    assert state(updated.lookup(Target("package bridge","commit","author"))[0])=="resolved"
    return dict(n=n,build=build,peak_bytes=peak,update_rebuild=cost,results=results)


def maintenance(n,rate):
    def item(i):
        loc=str(i)
        base=Item.capture(Record(loc,loc,"v1","fixture","org/repo","sample",loc,"",{}),AUTH,"p","g")
        return replace(base,kind=(Kind.TEMPORAL,Kind.METADATA,Kind.CELL,Kind.EDGE)[i%4],payload=str(i))
    leaves={str(i):item(i) for i in range(n)}
    steps={}
    for i in range(0,n,4):
        steps[f"s{i}"]=Proof("sum",((str(i),str(i+1)),))
        steps[f"b{i}"]=Proof("total",((f"s{i}",str(i+2)),(str(i+3),)))
        steps[f"c{i}"]=Proof("adjust",((f"b{i}","1"),))
        leaves[str(i+3)]=replace(leaves[str(i+3)],payload=str(i*3+3))
    def operator(op,args):
        return sum(json.loads(v.payload) if isinstance(v,Item) else v for v in args)
    def create():
        return MaintenanceTurn(AUTH,steps,operator)
    turn=create()
    denied=set()
    eligible=lambda v:v.locator not in denied
    current=lambda:leaves["0"].authority==AUTH
    tracemalloc.start()
    prior,_=turn.refresh(leaves,eligible,current)
    peak=tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    updates=[]
    for event in ("correction","withdraw","restore","publication","operator","revision"):
        keys=list(leaves)[:rate]
        changed=()
        if event=="withdraw":
            denied.update(keys)
        elif event=="restore":
            denied.clear()
        elif event=="operator":
            changed=("s0",)
        else:
            for k in keys:
                v=leaves[k]
                leaves[k]=replace(v,**{"publication":dict(publication="p2"),
                                       "correction":dict(payload=str(int(v.payload)+1),effective_time="2025"),
                                       "revision":dict(source=replace(v.source,version="v2"))}[event])
        (live,dirty),selective=timed(lambda:turn.refresh(leaves,eligible,current,changed_operators=changed))
        (reference,_),full=timed(lambda:create().refresh(leaves,eligible,current,full=True))
        differences={k for k in steps if prior.get(k)!=reference.get(k)}
        assert live==reference and not differences-dirty
        updates.append(dict(event=event,dirty=len(dirty),output_changes=len(differences),
                            unchanged_rechecked=len(dirty-differences),missed=len(differences-dirty),
                            amplification=len(dirty)/(1 if changed else rate),full=full,selective=selective))
        prior=live
    return dict(leaves=n,changes=rate,steps=len(steps),peak_bytes=peak,
                reverse_links=sum(map(len,turn.previous[0].reverse.values())),updates=updates)


def embeddings(snapshot):
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(2)
    model=SentenceTransformer(str(snapshot),device="cpu",local_files_only=True)
    rows=scope(100)
    texts=[r.title+" "+r.text+" "+" ".join(r.metadata["aliases"]) for r in rows]
    query=queries(100)
    vectors,cost=timed(lambda:model.encode(texts+[q for q,_ in query],normalize_embeddings=True,batch_size=16))
    results=[]
    for (name,expected),vector in zip(query,vectors[100:],strict=True):
        scores=vectors[:100]@vector
        semantic=sorted(rows,key=lambda r:(-scores[int(r.document_id)],r.document_id))
        lexical=lexical_order(name,rows)
        hybrid=sorted(rows,key=lambda r:-(1/(60+semantic.index(r))+1/(60+lexical.index(r))))
        for mode,order in (("semantic3",semantic),("hybrid3",hybrid)):
            found=resolve(Target(name,"commit","author"),order[:3])
            results.append(dict(query=name,mode=mode,expected=expected,actual=state(found),correct=state(found)==expected))
    return dict(snapshot=snapshot.name,n=100,batch=cost,results=results)


if __name__=="__main__":
    import sys
    out=dict(maintenance=[maintenance(n,r) for n in (16,64,160) for r in (1,8)],
             acquisition=[scale(n) for n in (100,1000,10000,100000)])
    with (ROOT/"scale-results.json").open("x") as stream:
        json.dump(out,stream,indent=2)
    if len(sys.argv)>1:
        data=embeddings(Path(sys.argv[1]))
        with (ROOT/"embedding-results.json").open("x") as stream:
            json.dump(data,stream,indent=2)
