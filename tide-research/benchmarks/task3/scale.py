"""Synthetic prefiltered issuer. Cost includes capture separately from serving."""
import json
from dataclasses import replace
from pathlib import Path
import tracemalloc
from math import ceil
from benchmarks.task2.scale import AUTH, scope, timed, Item, Target, resolve, Proof
from intelligence.view_lifecycle import Partition, View
from intelligence.maintenance_policy import maintain, Demand
from intelligence.incremental import MaintenanceTurn


def sample(n):
    view = View(AUTH,"source","pub","v1","grant")
    rows = tuple(replace(r,source_instance=view.source) for r in scope(n))
    def capture(row):
        return Item.capture(row,AUTH,view.publication,view.grant)
    items, snapshot = timed(lambda:tuple(map(capture, rows)))
    def issuer(v,t):
        return v==view and t is items
    index = Partition(issuer)
    target = Target("task 1","commit","author")
    def read():
        return index.lookup(token,AUTH,target)[0]
    token, build = timed(lambda:index.publish(view,items))
    cold, first = timed(read)
    assert cold.records==(rows[1],)
    assert not index.lookup(token,AUTH,Target("package bridge","commit","author"))[0].records
    _, warm = timed(lambda:[read() for _ in range(100)])
    scan, cost = timed(lambda:resolve(target,rows))
    assert scan==cold
    warm_ms = warm["ms"]/100
    updates=[]
    for width in (1,10,n//4):
        items = tuple(capture(replace(rows[k],metadata={"aliases":[f"change {width} {k}"]}))
                      if k<width else i for k,i in enumerate(items))
        token, update = timed(lambda:index.publish(view,items))
        target = Target(f"change {width} 0","commit","author")
        hit, latency = timed(read)
        assert hit.records[0].resource=="0"
        updates.append(dict(width=width,update=update,lookup=latency,total_ms=update["ms"]+latency["ms"]))
    index.withdraw()
    token, recovery = timed(lambda:index.publish(view,items))
    assert read()==hit
    index.withdraw()
    tracemalloc.start()
    token=index.publish(view,items)
    peak=tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return dict(n=n,snapshot=snapshot,cold=first,build=build,recovery=recovery,lookup100=warm,
                scan=cost,incremental=updates,traced_index_peak=peak,
                rebuild_query_ms=build["ms"]+first["ms"],warm_ms=warm_ms,
                amortize_queries=ceil(build["ms"]/(cost["ms"]-warm_ms)) if cost["ms"]>warm_ms else None)


def trials():
    # Eight independent partitions keep the original per-proof safety cap.
    rows=scope(1024)
    batches=[]
    for start in range(0,1024,128):
        leaves={str(k):replace(Item.capture(r,AUTH,"p","g"),locator=str(k),payload=str(k))
                for k,r in enumerate(rows[start:start+128])}
        steps={}
        for k in range(0,128,4):
            steps[f"a{k}"]=Proof("sum",((str(k),str(k+1)),))
            steps[f"b{k}"]=Proof("sum",((f"a{k}",str(k+2)),(str(k+3),)))
            steps[f"c{k}"]=Proof("sum",((f"b{k}","1"),))
            leaves[str(k+3)]=replace(leaves[str(k+3)],payload=str(3*k+3))
        def create():
            return MaintenanceTurn(AUTH,steps,lambda _,vs:sum(int(x.payload) if isinstance(x,Item) else x for x in vs))
        turns=[create() for _ in range(3)]
        for t in turns:
            t.refresh(leaves,lambda _:True,lambda:True)
        batches.append((turns,leaves))
    for event,width in (("correction",1),("repeat",1),("burst",16),("dense",120),
                        ("withdraw",4),("restore",4),("publication",128)):
        for j,(turns,leaves) in enumerate(batches):
            if event not in ("withdraw","restore"):
                for k in list(leaves)[:width]:
                    i=leaves[k]
                    leaves[k]=replace(i,publication="next") if event=="publication" else replace(
                        i,payload=str(int(i.payload)+1),effective_time="2024")
            def eligible(i):
                return event!="withdraw" or int(i.locator)>=width
            args=leaves,eligible,lambda:True
            before=turns[0].live
            data={}
            for mode in ((0,1,2),(2,0,1),(1,2,0))[j%3]:
                def update():
                    if mode==2:
                        return maintain(turns[mode],*args,demand=Demand(arrivals=width,index_us=2))
                    return turns[mode].refresh(*args,full=mode==0),{}
                data[mode]=timed(update)
            ((full,_),_),a=data[0]
            ((selective,_),_),b=data[1]
            ((adaptive,dirty),prediction),c=data[2]
            changed={k for k in turns[0].steps if before.get(k)!=full.get(k)}
            assert full==adaptive==selective and not changed-dirty
            yield dict(event=event,partition=j,full=a,selective=b,adaptive=c,missed=len(changed-dirty),
                       unchanged_rechecked=len(dirty-changed),**prediction)


if __name__=="__main__":
    tracemalloc.start()
    list(trials())
    peak=tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    result=dict(maintenance=list(trials()),maintenance_peak=peak,acquisition=[])
    for n in (100,1000,10000,100000):
        result["acquisition"].append(sample(n))
        print(n,flush=True)
    with Path(__file__).with_name("scale.json").open("x") as stream:
        json.dump(result,stream,indent=2)
