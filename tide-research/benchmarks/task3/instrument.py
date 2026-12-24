"""Disposable, single-user browser harness only. No headers or source contents."""
from time import perf_counter
from contextvars import ContextVar


def measure_requests(app):
    from enterprise_workflows import knowledge
    from services import knowledge_chat
    active=ContextVar("fixture_spans",default=None)
    spans=[]
    respond=knowledge_chat.respond
    investigate=knowledge.investigate
    resolve=knowledge.resolve

    @app.middleware("http")
    async def timer(request,call_next):
        if request.method!="POST" or request.url.path!="/api/chat":
            return await call_next(request)
        start=perf_counter()
        row={"start":start}
        token=active.set(row)
        try:
            result=await call_next(request)
            row["server_ms"]=(perf_counter()-start)*1000
            row.pop("start")
            spans.append(row)
            return result
        finally:
            active.reset(token)

    def timed_resolve(*args,**kwargs):
        start=perf_counter()
        try:
            return resolve(*args,**kwargs)
        finally:
            active.get()["binding_ms"]=(perf_counter()-start)*1000

    def timed_workflow(*args,**kwargs):
        start=perf_counter()
        trace={}
        try:
            return investigate(*args,**kwargs,trace=trace)
        finally:
            ops=trace.get("operators",[])
            active.get().update(workflow_ms=(perf_counter()-start)*1000,
                                planning_ms=trace.get("planning_ms"),read_ms=ops[:-1],verify_ms=ops[-1:],
                                invocations=trace.get("calls"),workflow_end=perf_counter())

    def timed_response(*args,**kwargs):
        start=perf_counter()
        row=active.get()
        row["ingress_auth_ms"]=(start-row["start"])*1000
        try:
            return respond(*args,**kwargs)
        finally:
            end=perf_counter()
            row["adapter_ms"]=(end-start)*1000
            if "workflow_end" in row:
                row["references_and_recheck_ms"]=(end-row.pop("workflow_end"))*1000

    knowledge.resolve=timed_resolve
    knowledge.investigate=timed_workflow
    knowledge_chat.respond=timed_response
    return spans
