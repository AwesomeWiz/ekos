"""Paired, offline experiment. No gateway or grant access. Score after execution."""
import argparse
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from time import perf_counter_ns, process_time_ns
import tracemalloc

from benchmarks.conversation.evaluate_v2 import AUTH, paired_bootstrap
from benchmarks.conversation.freeze_v3 import ROOT
from intelligence.entity_conversation import Record, lexical_order, answer_turn
from intelligence.knowledge import Item, Dependencies, Proof
from intelligence.knowledge_execution import Trace, execute
from intelligence.knowledge_plan import compile_question, Op


def read(name):
    data = (ROOT / (name+".json")).read_bytes()
    assert sha256(data).hexdigest() == json.loads((ROOT/"manifest.json").read_bytes())["sha256"][name]
    return json.loads(data)


def eligible(scene, case):
    if case.get("withdraw") or case.get("replaced"):
        return []
    rows = [Record(r["id"], r["id"], "snapshot", scene["id"], "fixture/repo",
                   r["kind"],r["title"],r["text"],r) for r in scene["records"]
            if r["id"] not in {"hidden",case.get("exclude")}]
    if case.get("duplicate") or case.get("conflict"):
        rows.append(replace(rows[0],document_id="g",resource="g" if case.get("duplicate") else "a",
                            metadata=dict(rows[0].metadata,author="different")))
    return rows


def graph_order(lex):
    order = []
    for r in lex:
        if r not in order:
            order.append(r)
        for edge in r.metadata.get("depends_on",[]):
            for target in lex:
                if target.resource == edge and target not in order:
                    order.append(target)
    return order


def run(scene, case, model):
    records = eligible(scene,case)
    keys = {r.resource for r in records}
    ids = {r.document_id for r in records}
    def policy(a, scope, facts):
        return a == AUTH and scope <= keys and not facts
    q, prior = case["question"], case.get("previous")
    embeddings = {}
    batch_ms = 0
    if records:
        start = perf_counter_ns()
        vectors = model.encode([q]+[r.title+" "+r.text for r in records],normalize_embeddings=True)
        batch_ms = (perf_counter_ns()-start)/1e6
        embeddings = {r.document_id:float(v@vectors[0]) for r,v in zip(records,vectors[1:])}

    def semantic(_, docs):
        return sorted(docs,key=lambda r:(-embeddings[r.document_id],r.document_id))

    items = [Item.capture(r,AUTH,"pub","generation") for r in records]
    for mode in ("B1","B2","B3","B4","B5","B6","B7","B8","no-metadata","no-alias",
                 "no-history","one-doc","no-arithmetic","fixed-lexical","no-expansion"):
        start, cpu = perf_counter_ns(), process_time_ns()
        trace = Trace()
        used = records
        if mode in ("B1","B2","B3","B4","B5"):
            lex = lexical_order(q,records)
            if mode=="B1":
                used = semantic(q,records)
            elif mode=="B3":
                used = graph_order(lex)
            elif mode=="B4":
                vec = semantic(q,records)
                used = sorted(lex,key=lambda r:-(1/(60+lex.index(r))+1/(60+vec.index(r))))
            elif mode=="B5":
                used = semantic(q,records) if q.lower().startswith(("explain","describe")) else lex
            else:
                used = lex
            used = used[:3]
        retrieval_ms = (perf_counter_ns()-start)/1e6
        if mode in ("B1","B2","B3","B4","B5","B6"):
            result = answer_turn(q,used,AUTH,policy,previous=prior)
            reads = [r.document_id for r in used]
        else:
            inputs = items
            if mode in ("no-alias","no-metadata","no-arithmetic"):
                remove = {"no-alias":{"aliases"},"no-metadata":{"author","committer","value","unit","depends_on"},
                          "no-arithmetic":{"value"}}[mode]
                inputs = [Item.capture(replace(r,metadata={k:v for k,v in r.metadata.items() if k not in remove}),
                                       AUTH,"pub","generation") for r in records]
            if mode=="no-expansion":
                inputs = [r for r in items if r.locator in {x.document_id for x in lexical_order(q,records)[:3]}]
            result = execute(q,inputs,AUTH,policy,previous=None if mode=="no-history" else prior,
                             eager=mode=="B7",size="concise" if mode=="one-doc" else "standard",
                             semantic=None if mode=="fixed-lexical" else semantic,trace=trace)
            reads = trace.reads
            retrieval_ms += trace.acquisition_ms
        yield dict(mode=mode,case=case["id"],split=scene["split"],status=result.status,
                   elapsed_ns=perf_counter_ns()-start,cpu_ns=process_time_ns()-cpu,
                   acquisition_ms=retrieval_ms,batch_ms=batch_ms,answer=result.text,
                   citations=list(result.documents),reads=reads,bindings=trace.bindings,
                   validated=trace.plan is not None,route=trace.route,predicted_ms=trace.predicted_ms,
                   bytes_selected=sum(len(r.text.encode()) for r in records if r.document_id in reads),
                   violation=not set(reads+list(result.documents))<=ids)


def score(rows):
    labels = read("labels")
    for row in rows:
        label = labels[row["case"]]
        goal = set(label["sources"])
        actual = set(row["citations"])
        selected = set(row["reads"])
        complete = [v in row["answer"] for v in label["values"]]
        row.update(correct=row["status"]==label["status"] and actual==goal and all(complete),
                   expected=label["status"],completeness=mean(complete) if complete else None,
                   exact_citations=actual==goal,unsupported=bool(actual-goal) or bool(actual and not all(complete)),
                   recall=len(goal & selected)/len(goal) if goal else None,
                   precision=len(goal & selected)/len(selected) if selected and goal else None)


def summary(rows):
    def count(f):
        return sum(bool(f(r)) for r in rows)
    def avg(field):
        vals = [r[field] for r in rows if r[field] is not None]
        return mean(vals) if vals else None
    return dict(n=len(rows),correct=count(lambda r:r["correct"]),unsupported=count(lambda r:r["unsupported"]),
                violations=count(lambda r:r["violation"]),validated=count(lambda r:r["validated"]),
                withheld=count(lambda r:not r["citations"] and r["expected"] not in ("answer","extract")),
                false_abstain=count(lambda r:not r["citations"] and r["expected"] in ("answer","extract")),
                citation_match=count(lambda r:r["exact_citations"] and r["citations"]),
                releases=count(lambda r:r["citations"]),precision=avg("precision"),recall=avg("recall"),
                completeness=avg("completeness"),bytes_selected=avg("bytes_selected"),
                ms=avg("elapsed_ns")/1e6,cpu_ms=avg("cpu_ns")/1e6,acquisition_ms=avg("acquisition_ms"),
                predicted_ms=avg("predicted_ms"),batch_ms=avg("batch_ms"))


def recomputation():
    items = [Item.capture(Record(str(i),str(i),"rev","source","org/repo","commit","row","text",{"value":i}),
                           AUTH,"pub","generation") for i in range(64)]
    leaves = {x.locator:x for x in items}
    graph = Dependencies(AUTH, leaves, {f"pair{i}":Proof("sum",((str(i),str(i+1)),)) for i in range(0,64,2)})
    changed = dict(leaves)
    changed["0"] = Item.capture(replace(items[0].restore(),metadata={"value":99}),AUTH,"pub","generation")
    def compute(keys):
        return {k:sum(changed[x].restore().metadata["value"] for x in graph.steps[k].alternatives[0]) for k in keys}
    results = {}
    for mode in ("all","affected"):
        start = perf_counter_ns()
        for _ in range(20):
            keys = graph.steps.keys() if mode=="all" else graph.affected(changed)&graph.steps.keys()
            values = compute(keys)
        results[mode] = dict(operations=len(values),mean_ms=(perf_counter_ns()-start)/2e7)
        assert values["pair0"] == 100
    return results


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(2)
    model = SentenceTransformer(str(args.snapshot.resolve()),local_files_only=True,device="cpu")
    questions = read("questions")
    tracemalloc.start()
    rows = [row for s in questions for c in s["cases"] for row in run(s,c,model)]
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    score(rows)
    modes = sorted(set(r["mode"] for r in rows))
    result = dict(snapshot=args.snapshot.name,peak_python_bytes=peak,model_calls_per_answer=0,
                  prompt_tokens=0,completion_tokens=0,selective=recomputation(),
                  paired=paired_bootstrap(rows,"B8","B6"),rows=rows)
    for split in ("all","heldout"):
        result[split] = {mode:summary([r for r in rows if r["mode"]==mode and split in ("all",r["split"])])
                         for mode in modes}
    with args.output.open("x",encoding="utf8") as stream:
        json.dump(result,stream,ensure_ascii=False,indent=1)
