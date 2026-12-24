"""Controlled serving and negative paths. Failures never become evidence."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
from threading import Event
from uuid import uuid4

from benchmarks.task2.scale import timed, AUTH, scope, Item, resolve, Target
from benchmarks.task3.workflows import provider
from benchmarks.task3.workers import fixtures, Placement, pin, Receipt
from enterprise_workflows.knowledge import investigate
from intelligence.knowledge_plan import compile_question
from intelligence.knowledge_execution import execute
from intelligence.view_lifecycle import Partition, View


def serving(n):
    view=View(AUTH,"fixture","one","v1","gen")
    rows=tuple(replace(r,source_instance="fixture",metadata=dict(r.metadata,author="Sam")) for r in scope(n))
    def capture(r):
        return Item.capture(r,AUTH,"one","gen")
    items,snapshot=timed(lambda:tuple(map(capture,rows)))
    def current(v,t):
        return v==view and t is items
    cache=Partition(current)
    token=cache.publish(view,items)
    question="Who authored task 1?"
    def query(mode):
        prior=items
        target,=compile_question(question,AUTH).targets
        if mode=="scan":
            binding=resolve(target,rows)
        else:
            index=Partition(current) if mode=="rebuild" else cache
            generation=index.publish(view,items) if mode in ("rebuild","incremental") else token
            binding,_=index.lookup(generation,AUTH,target)
        selected=tuple(capture(r) for r in binding.records)
        keys={i.source.resource_id for i in selected}
        def allowed(ctx,required,facts):
            return ctx==AUTH and current(view,prior) and required<=keys and not facts
        result=execute(question,selected,AUTH,allowed)
        assert result.documents==("1",) and current(view,prior) and rows[1].metadata["author"] in result.text
        return result.text
    data={}
    for mode in ("scan","rebuild","reuse","incremental"):
        if mode=="incremental":
            rows=(rows[0],replace(rows[1],metadata=dict(rows[1].metadata,author="Jo")),*rows[2:])
            items=(items[0],capture(rows[1]),*items[2:])
        text,data[mode]=timed(lambda:query(mode))
        assert ("Jo" if mode=="incremental" else "Sam") in text
    return dict(n=n,snapshot=snapshot,**data)


def fail(fn,errors):
    try:
        fn()
    except errors as err:
        return type(err).__name__
    raise AssertionError("unexpected release")


def controls():
    results={}
    def check(label,fn,errors=(PermissionError,)):
        outcome,cost=timed(lambda:fail(fn,errors))
        results[label]=dict(outcome=outcome,**cost)
    item=Item.capture(scope(2)[0],AUTH,"p","g")
    view=View(AUTH,item.source.source_id,"p","v1","g")
    current=(item,)
    gate=Event()
    resume=Event()
    interrupt=False
    wait=False
    def fresh(v,t):
        if interrupt:
            raise OSError
        if wait:
            gate.set()
            assert resume.wait(5)
        return v==view and t is current
    index=Partition(fresh)
    tok=index.publish(view,current)
    target=Target("package bridge","commit","author")
    def lookup():
        return index.lookup(tok,AUTH,target)
    wait=True
    with ThreadPoolExecutor(2) as executor:
        read=executor.submit(lookup)
        assert gate.wait(5)
        current=(replace(item),)
        wait=False
        resume.set()
        check("rotation_during_lookup",read.result)
    interrupt=True
    check("issuer_outage",lambda:index.publish(view,current),(OSError,))
    interrupt=False
    check("stale_after_interruption",lookup)
    index=Partition(fresh)
    check("restart",lookup)
    tok,results["rebuild"]=timed(lambda:index.publish(view,current))
    assert lookup()[0].records
    view=replace(view,publication="replacement")
    check("replacement",lookup)
    p=provider(AUTH)
    bound=p.acquire(AUTH.principal)
    p.clock=lambda:1001
    check("withdrawn_turn",lambda:investigate(bound,"Impact: Relay"))
    workers,job=fixtures()
    clock=[0]
    router=Placement(pin(workers),lambda:clock[0])
    def reply(w,j):
        return Receipt(j.nonce,w.name,j.model,w.endpoint.runtime_version,j.schema,"verified")
    def late(w,j):
        clock[0]=j.deadline
        return reply(w,j)
    check("simulated_deadline",lambda:router.run(job,workers,late),(TimeoutError,))
    job=replace(job,nonce=uuid4(),deadline=10)
    def down(w,j):
        raise ConnectionError
    check("workers_unavailable",lambda:router.run(job,workers,down),(TimeoutError,))
    job=replace(job,nonce=uuid4())
    assert router.run(job,workers,reply).nonce==job.nonce
    job=replace(job,nonce=uuid4())
    def cancel(w,j):
        j.cancel.cancel()
        return reply(w,j)
    check("cancel_in_flight",lambda:router.run(job,workers,cancel),(TimeoutError,))
    assert not any(router.busy.values())
    return results


if __name__=="__main__":
    result=dict(controls=controls(),serving=[serving(n) for n in (100,1000,10000,100000)])
    with Path(__file__).with_name("recovery.json").open("x") as f:
        json.dump(result,f,indent=2)
