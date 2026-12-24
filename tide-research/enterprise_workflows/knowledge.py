"""Read-only R7 v3 definitions. Every claim is replayed on the same bound snapshot."""
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4
import json
import re

from adaptive_planner.contracts import Evidence, Need, Modality
from agent_runtime import contracts as a
from agent_runtime.planning import Registered, Registry as Tools
from enterprise_workflows.registry import Definition, Prepared, Registry, Workflow, WorkflowId
from intelligence.knowledge import Kind
from intelligence.knowledge_execution import resolve, key
from intelligence.knowledge_plan import Target, compile_question, Op
from intelligence.native_turn import NativeAnswer, native_turn
from multimodal_reasoning import contracts as m


ROUTES = {"impact":Workflow.IMPACT,"incident":Workflow.INCIDENT,"progress":Workflow.PROJECT,
          "research":Workflow.RESEARCH,"document":Workflow.RESEARCH}
COMMAND = re.compile(r"(?:(concise|standard|detailed) )?(impact|incident|progress|research|document): (.+)",re.I)
MODES = frozenset({Modality.TEXT})
READ = frozenset({"fixture-read"})


def clean(text):
    if not isinstance(text,str) or not text.strip() or len(text)>400 or re.search(r"\[s\d+\]",text,re.I):
        raise ValueError("unsafe field")
    return " ".join(text.split())


def sections(kind, goal, bound, geometry, detail, *, document=False):
    """Compile explicit user goals only. Retrieved fields never become instructions."""
    if document:
        clauses=goal.split(" + ")
        if len(clauses)>3:
            raise ValueError
        for clause in clauses:
            plan=compile_question(clause,bound.observation.context)
            if plan.intent not in {Op.PAGE,Op.TABLE,Op.DIAGRAM}:
                raise ValueError
            yield plan.intent.name.lower(), lambda q=clause:native_turn(bound,q,geometry,detail=detail)
        return
    rows=tuple(i.restore() for i in bound.items if i.kind==Kind.METADATA)
    if len(rows)>256 or not re.fullmatch(r"[\w ./_-]{1,120}",goal):
        raise ValueError
    category={Workflow.INCIDENT:"incident",Workflow.PROJECT:"project"}.get(kind,"commit")
    anchor,=resolve(Target(goal,category,"title"),rows).records
    clean(anchor.title)
    def related():
        group=[r for r in rows if key(r)[:2]==key(anchor)[:2]]
        if len(set(map(key,group)))!=len(group):
            raise ValueError
        if kind in (Workflow.IMPACT,Workflow.RESEARCH):
            related=[r for r in group if r.kind=="commit" and isinstance(r.metadata.get("depends_on"),list)
                     and anchor.resource in r.metadata["depends_on"]]
            lines=[f"The recorded dependent of {clean(anchor.title)} is {clean(r.title)}." for r in related]
        else:
            ids=anchor.metadata["links"]
            if type(ids) is not list or not 1<=len(ids)<=12 or len(set(ids))!=len(ids):
                raise ValueError
            targets={r.resource:r for r in group if r.kind in ("issue","commit","milestone","document")}
            def date(row):
                d=datetime.fromisoformat(row.metadata["observed_at"])
                if d.tzinfo is None:
                    raise ValueError
                return d.astimezone(timezone.utc)
            related=sorted((targets[k] for k in ids),key=date)
            lines=[]
            for r in related:
                state=r.metadata.get("status","unknown")
                if state not in ("completed","reported","pending","blocked","unknown","resolved"):
                    raise ValueError
                if r.kind=="commit":
                    state="reported"
                lines.append(f"The recorded {r.kind} at {date(r).isoformat()} is {clean(r.title)} ({state}).")
        if not 1<=len(related)<=12:
            raise ValueError
        return NativeAnswer("\n\n".join(f"{line} [S1] [S{i+2}]" for i,line in enumerate(lines)),
                            (anchor.document_id,*(r.document_id for r in related)),("links",))
    def summary():
        return NativeAnswer(f"[S1] {clean(anchor.title)} — “{clean(anchor.text)}”",(anchor.document_id,),("summary",))
    yield "summary",summary
    yield "relationships",related
    if kind in (Workflow.IMPACT,Workflow.RESEARCH):
        yield "documentation",lambda:native_turn(bound,"Explain "+goal,detail=detail)


def investigate(bound, message, geometry=(), *, detail="standard", cancel=None, steps=5, trace=None):
    bound.check()
    start=perf_counter()
    match=COMMAND.fullmatch(message)
    if not match or len(message)>2000:
        raise ValueError
    size,command,goal=match.groups()
    kind=ROUTES[command.lower()]
    detail=(size or detail).lower()
    if detail not in {"standard","concise","detailed"}:
        raise ValueError
    auth=bound.observation.context
    catalog={i.locator:i for i in bound.items}
    scope=frozenset(s.resource_id for s in bound.observation.resources)
    uid=uuid4().hex
    if trace is None:
        trace={}
    trace.update(request=uid,plan=kind.value,strategy="deterministic",candidates=len(catalog),
                 calls=0,model_ms=0,worker="local",reuse=False,release="withheld",operators=[])
    document=command.lower()=="document"
    ops=list(sections(kind,goal,bound,geometry,detail,document=document))
    trace["planning_ms"]=(perf_counter()-start)*1000
    binding=WorkflowId(kind,4 if document else 3)
    trace["plan"]=f"{kind.value}-v{binding.version}"
    keys=tuple(f"read{i}" for i in range(len(ops)))
    caps=frozenset([name for name,_ in ops]+["verify"])
    task=a.Task(uid,"v3",auth,scope,READ,caps,MODES,
                a.Limits(a.Usage(cpu_ms=8000,retrievals=3,evidence_items=96,evidence_bytes=4000000),
                         2000,steps=steps,calls=4,retries=0),message)
    def policy(context,resources,facts):
        bound.check()
        return context==auth and resources<=scope and not facts
    results={}
    references=[]
    def run(i):
        bound.check()
        name,fn=ops[i]
        value=fn()
        if not value.locators or len(value.locators)>32 or len(value.text)>8000:
            raise ValueError
        if any(re.search(r"\[s\d+\]",json.dumps(json.loads(catalog[k].payload),ensure_ascii=False),re.I)
               for k in value.locators):
            raise ValueError
        for p in value.text.split("\n\n"):
            if p.startswith("## ") and p!="## Documentation excerpts (partial)":
                raise ValueError
        bound.check()
        return value
    def reader(i):
        def read(ctx,args):
            ctx.checkpoint()
            value=run(i)
            results[i]=value
            artifacts=[]
            for loc in value.locators:
                item=catalog[loc]
                page=1 if item.kind==Kind.METADATA else json.loads(item.payload)["evidence"]["page"]
                base=Evidence(loc,Need("reference",Modality.TEXT),loc,item.source,loc,"reference",auth)
                artifacts.append(m.Artifact(base,m.Kind.TEXT,m.Page(page),loc,item.source.source_id,
                                            m.Trust.NATIVE,"locator"))
            return a.ToolResult(a.EvidenceBatch(tuple(artifacts)))
        return read
    def verify(ctx,args):
        findings=[]
        lines=[]
        for i,k in enumerate(keys):
            ctx.checkpoint()
            value=run(i)
            if value!=results[i] or len(value.locators)!=len(args[k].artifacts):
                raise ValueError
            support=[]
            for loc,item in zip(value.locators,args[k].artifacts,strict=True):
                if item.base.source!=catalog[loc].source or item.payload!=loc:
                    raise ValueError
                support.append(m.Citation(item.key,item.base.source,item.locator))
            def cite(token):
                n=int(token[1])
                if not 1<=n<=len(value.locators):
                    raise ValueError
                loc=value.locators[n-1]
                if loc not in references:
                    references.append(loc)
                return f"[S{references.index(loc)+1}]"
            text=re.sub(r"\[S(\d+)\]",cite,value.text)
            if detail=="detailed":
                lines.append("## "+ops[i][0].capitalize())
            lines.append(text)
            findings.append(m.Finding(k,m.ClaimState.DERIVED,"replay",text,tuple(support)))
        if set(references)!={k for v in results.values() for k in v.locators} or len(references)>32:
            raise ValueError
        lines.append("Coverage is limited to this snapshot." if detail=="concise" else
                     "Coverage is limited to the cited snapshot. Links alone cannot establish causation, resolution or completion.")
        bound.check()
        return a.ToolResult(m.Response(m.Status.SUPPORTED,auth,None,tuple(findings),answer="\n\n".join(lines)))
    def prepare(task,inputs,policy):
        tools,plan=[],[]
        for i,k in enumerate((*keys,"verify")):
            final=k=="verify"
            name="verify" if final else ops[i][0]
            desc=a.Descriptor(a.ToolId(k),tuple(a.Argument(key,a.Kind.EVIDENCE) for key in keys) if final else (),
                              a.Kind.VERIFIED if final else a.Kind.EVIDENCE,
                              a.Capability.VERIFY if final else a.Capability.READ,
                              frozenset({name}),READ,scope,MODES,
                              a.Usage(cpu_ms=1500,retrievals=int(not final),evidence_items=0 if final else 32,
                                      evidence_bytes=0 if final else 1000000),1500)
            tools.append(Registered(desc,verify if final else reader(i)))
            plan.append(a.Step(k,desc.identity,tuple((s,a.Ref(s)) for s in keys) if final else (),
                               keys if final else ()))
        return Prepared(Tools(tuple(tools)),a.Plan(tuple(plan),"verify"))
    registry=Registry((Definition(binding,str,caps,READ,("complete",),False,"replay",prepare),))
    result,_=registry.run(binding,task,goal,policy,lambda c:auth.policy_epoch if c==auth else None,cancel=cancel)
    trace.update(outcome=result.state.value,operators=[e.elapsed_ms for e in result.trace if e.tool],
                 cancelled=bool(cancel and cancel.cancelled))
    if result.state!=a.State.COMPLETED or not result.value:
        raise ValueError(result.failure)
    ids=tuple(references)
    # Preserve citation order, including repeated references.
    bound.check()
    trace.update(release="internal",cited=len(ids))
    return NativeAnswer(result.value.answer,ids,tuple(name for name,_ in ops))
