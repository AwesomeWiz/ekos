"""Offline qualification. Only generated documents and frozen synthetic inputs."""
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
import json
import tracemalloc

from benchmarks.conversation import evaluate_v2, evaluate_v3
from benchmarks.task2.fixtures import issue,pdf_bytes
from benchmarks.task2.scale import timed
from benchmarks.task2.temporal import run as timeline
from document_extraction import DocumentStore, pdf
from document_corpus import measure,report,scanned
from intelligence.knowledge import Item,Kind,Proof
from intelligence.incremental import MaintenanceTurn
from intelligence.entity_conversation import Record
from intelligence.native_turn import native_turn
from intelligence.knowledge_execution import execute
from intelligence.physical_evidence import structure,calculate,compare
from tide.model import SourceReference,Principal,AuthorizationContext

AUTH=evaluate_v2.AUTH
ROOT=Path(__file__).parent


def frozen():
    manifest,scenarios,labels=evaluate_v2.load_inputs()
    rows=evaluate_v2.run(scenarios)
    evaluate_v2.score(rows,labels)
    baseline=evaluate_v2.summarize(rows)["adaptive"]
    replay=[]
    for scene in evaluate_v3.read("questions"):
        for case in scene["cases"]:
            records=evaluate_v3.eligible(scene,case)
            allowed={r.resource for r in records}
            items=tuple(Item.capture(r,AUTH,"pub","gen") for r in records)
            def policy(context,scope,facts):
                return context==AUTH and scope<=allowed and not facts
            answer=execute(case["question"],items,AUTH,policy,previous=case.get("previous"))
            replay.append(dict(case=case["id"],answer=answer.text,status=answer.status,
                               citations=answer.documents,reads=answer.documents))
    evaluate_v3.score(replay)
    return dict(v2=baseline,v3_correct=sum(r["correct"] for r in replay),v3_cases=len(replay),
                v3_releases=sum(bool(r["citations"]) for r in replay),v2_hashes=manifest["sha256"])


def diagrams(store):
    results=[]
    styles=("forward","segments","plain","both","crossing","repeat","curve","mixed",
            "overlap","touch","nested","rotated","crop","raster")
    for style in styles:
        data=pdf_bytes(style) if style!="raster" else scanned()
        provider=issue(store,AUTH,{style:data})
        page=1 if style=="raster" else 2
        snap=provider.acquire(AUTH.principal)
        g=provider.geometry[0]
        expected=[] if style not in styles[:5] else [
            ("Relay","Queue",{"plain":"undirected","both":"both"}.get(style,"forward"))]
        if style=="crossing":
            expected.append(("Audit","Cache","undirected"))
        text_only=[t.text for t in g.text if t.page==page and t.v1_path]
        def attempt():
            try:
                return structure(snap,g,page)
            except PermissionError:
                return None
        tracemalloc.start()
        diagram,cost=timed(attempt)
        peak=tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        actual=[(e.start,e.end,e.direction) for e in diagram.connections] if diagram else []
        labels=[s for _,s in diagram.labels] if diagram else []
        uncertain=diagram is None or diagram.uncertain
        correct=(sorted(expected)==sorted(actual) and uncertain==bool(not expected))
        if expected:
            correct &= sorted(labels)==sorted(s for edge in expected for s in edge[:2])
        results.append(dict(style=style,expected=expected,observed=actual,labels=labels,correct=correct,
                            text_only=text_only,uncertain=uncertain,peak_python_bytes=peak,
                            primitive_counts=[len(e.contributors) for e in diagram.connections] if diagram else [],
                            status="unmapped" if diagram is None else "uncertain" if uncertain else "candidate",
                            revision=g.revision_id,sha256=g.revision_sha256,**cost))
    return results


def composite(store):
    metadata=tuple(Item.capture(Record(k,k,"projection","repo","org/team","commit",k,"fixture",m),
                               AUTH,"publication","generation")
                   for k,m in (("Relay",dict(author="designer",depends_on=["Queue"])),("Queue",{})))
    provider=issue(store,AUTH,{"metrics":pdf_bytes(second=True),"archive":pdf_bytes()},metadata)
    snap=provider.acquire(AUTH.principal)
    catalog={i.locator:i for i in snap.items}
    args=("metrics",1,0,"cost")
    result=[]
    for op,expected in (("sum","31.5 USD"),("minimum","10.5 USD"),("maximum","21 USD"),
                        ("average","15.75 USD"),("difference","10.5 USD"),("percentage change","100 %"),
                        ("count","2"),("cell","21 USD")):
        value=calculate(snap,op,*args,**({"row":2} if op=="cell" else {}))
        positions=[json.loads(catalog[k].payload)["evidence"]["path"] for k in value.evidence]
        assert positions==[["page",1,"table",0,"cell",i,1] for i in ([0,2] if op=="cell" else [0,1,2])]
        result.append(dict(operation=op,expected=expected,value=value.display(),cells=positions))
    delta=compare(snap,("metrics",1,1,"cost"),("archive",1,0,"cost"))
    assert delta.display()=="26.5 USD"
    table="Sum cost in metrics page 1 table 1"
    read="Read metrics page 1"
    diagram="Connections in metrics page 2"
    prompts=[
        (table,["31.5 USD"],3),
        (diagram+" + "+read,["Relay → Queue","Relay manual","Café metrics"],5),
        ("Who authored Relay + "+table,["designer","31.5 USD"],4),
        ("What does Relay depend on + "+read,["Relay","Queue","Café metrics"],4),
        ("Who authored Relay + "+diagram+" + "+table,["designer","Relay → Queue","31.5 USD"],7),
        ("Sum cost in metrics page 1 table 3",[],0),
        ("Read metrics page 3",[],0),
        ("Who owned service Relay as of 2025 + "+table,[],0),
        ("Connections in metrics page 1",[],0)]
    answers=[]
    for question,expected,n in prompts:
        def attempt():
            try:
                return native_turn(snap,question,provider.geometry)
            except (ValueError,PermissionError):
                return None
        response,cost=timed(attempt)
        ids=response.locators if response else ()
        text=response.text if response else ""
        correct=all(s in text for s in expected) and len(ids)==n and bool(response)==bool(expected)
        answers.append(dict(question=question,expected=expected,answer=text,correct=correct,
                            routes=response.operations if response else (),citations=ids,
                            foreign=list(set(ids)-catalog.keys()),**cost))
    return dict(numbers=result,comparison=asdict(delta)|{"value":delta.display()},answers=answers)


def correction(history):
    # Compute only after delivery to the synthetic recipient in the benchmark.
    # No resulting data is returned through the application.
    first=history["timeline"][1]
    context=AuthorizationContext(Principal(*first["recipient"]),first["policy_epoch"])
    turn=MaintenanceTurn(context,{"routing":Proof("owner",(("owner",),))},
                         lambda op,items:json.loads(items[0].payload)["owner_id"])
    outputs=[]
    for idx in (1,3):
        row,=history["timeline"][idx]["rows"]
        source,=row["sources"]
        packet=__import__("at01_harness").checkpoints()[idx].input()
        src,=set(SourceReference(**r["source"]) for r in packet["facts"] if
                 (r["source"]["source_id"],r["source"]["version"])==(source["id"],source["version"]))
        # Independent recipient-side replay under an isolated test context.
        assert history["timeline"][idx]["recipient"]==first["recipient"]
        assert history["timeline"][idx]["policy_epoch"]==context.policy_epoch
        leaf=Item(src,"local","received",context,"turn","owner","ownership","C17 fixture",
                  Kind.TEMPORAL,json.dumps(row,sort_keys=True,separators=(",",":")),
                  effective_time=packet["valid_at"],observed=str(packet["known_epoch"]))
        live,dirty=turn.refresh({"owner":leaf},lambda i:i==leaf,lambda:leaf.observed==str(packet["known_epoch"]))
        outputs.append(dict(epoch=leaf.observed,effective=leaf.effective_time,owner=live["routing"].value,
                            changed=sorted(dirty)))
    return outputs


def main():
    history=timeline()
    results=dict(temporal=history,correction=correction(history),regression=frozen(),physical=measure(),
                 vision=dict(status="not run",live_calls=0))
    bad={"broken":b"broken","encrypted":report(encrypt=True),"oversize":report()}
    results["refusals"]={k:pdf.extract(data,"fixture",pdf.Limits(max_bytes=16) if k=="oversize"
                                      else pdf.Limits()).status.value for k,data in bad.items()}
    store=DocumentStore(":memory:")
    try:
        results["diagrams"]=diagrams(store)
        results["unified"]=composite(store)
    finally:
        store.close()
    with (ROOT/"qualification-results.json").open("x",encoding="utf8") as stream:
        json.dump(results,stream,indent=2,ensure_ascii=False)


if __name__=="__main__":
    main()
