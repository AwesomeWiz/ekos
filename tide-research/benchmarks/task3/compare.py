"""Replay retrieval cuts from the offline V3 runner. Never answer from a truncated partition."""
from pathlib import Path
import json
from statistics import mean
import sys
from benchmarks.conversation.evaluate_v3 import read,eligible,score,paired_bootstrap
from benchmarks.task2.scale import timed,AUTH,Item,resolve
from benchmarks.task3.workflows import provider,CASES
from enterprise_workflows.knowledge import sections,COMMAND,ROUTES,investigate
from intelligence.knowledge_execution import execute,Trace
from intelligence.knowledge_plan import compile_question,Op
from intelligence.eligible_snapshot import EligibleIndex


def paired(data):
    cache={(r["case"],r["mode"]):r for r in data["rows"]}
    rows=[]
    for scene in read("questions"):
        for case in scene["cases"]:
            records=eligible(scene,case)
            ids={r.document_id for r in records}
            allowed={r.resource for r in records}
            items=tuple(Item.capture(r,AUTH,"pub","gen") for r in records)
            q,prior=case["question"],case.get("previous")
            def policy(a,s,f):
                return a==AUTH and s<=allowed and not f
            for mode in ("B1","B2","B3","B4","B5","eager","progressive","indexed"):
                trace=Trace()
                cached=cache.get((case["id"],mode))
                def evaluate():
                    selected=items
                    if mode=="indexed":
                        plan=compile_question(q,AUTH,prior)
                        if plan.intent==Op.LOOKUP:
                            index=EligibleIndex(records,lambda:True,len(records))
                            keys=set()
                            for target in plan.targets:
                                found,_=index.lookup(target)
                                if not found.records:
                                    break
                                keys.update(r.document_id for r in found.records)
                            else:
                                selected=tuple(i for i in items if i.locator in keys)
                    return execute(q,selected,AUTH,policy,previous=prior,eager=mode=="eager",trace=trace)
                answer,cost=timed(evaluate)
                hits=cached["reads"] if cached else trace.reads
                assert set(hits)<=ids and set(answer.documents)<=ids
                rows.append(dict(mode=mode,case=case["id"],reads=hits,status=answer.status,answer=answer.text,
                                 citations=answer.documents,**cost))
    score(rows)
    summary={}
    for mode in sorted({r["mode"] for r in rows}):
        group=[r for r in rows if r["mode"]==mode]
        released=[r for r in group if r["citations"]]
        summary[mode]=dict(released=len(released),correct_release=sum(r["correct"] for r in released),
                           correct=sum(r["correct"] for r in group),
                           unsupported=sum(r["unsupported"] for r in group),
                           citation_match=sum(r["exact_citations"] for r in released),
                           false_abstain=sum(not r["citations"] and r["expected"] in ("answer","extract") for r in group),
                           recall=mean(r["recall"] for r in group if r["recall"] is not None),
                           reasoning_ms=mean(r["ms"] for r in group),cpu_ms=mean(r["cpu_ms"] for r in group))
    return dict(summary=summary,paired=paired_bootstrap(rows,"indexed","eager"),
                retrieval={m:{k:data["all"][m][k] for k in ("acquisition_ms","batch_ms","recall")} for m in
                           ("B1","B2","B3","B4","B5")})


def workflow():
    p=provider(AUTH)
    rows=[]
    for question,words,n in CASES:
        for mode in ("fixed","workflow"):
            trace={}
            def run():
                snap=p.acquire(AUTH.principal)
                try:
                    if mode=="workflow":
                        result=investigate(snap,question,trace=trace)
                        return result.text,result.locators
                    size,cmd,goal=COMMAND.fullmatch(question).groups()
                    parts=[op() for _,op in sections(ROUTES[cmd.lower()],goal,snap,(),(size or "standard").lower())]
                    snap.check()
                    return " ".join(r.text for r in parts),tuple(dict.fromkeys(k for r in parts for k in r.locators))
                except ValueError:
                    return "",()
            (text,refs),cost=timed(run)
            expect={"impact":"abc","detailed":"abc","incident":"deg","progress":"fhe"}
            expected=tuple(expect[question.split()[0].lower().rstrip(":")]) if n else ()
            assert refs==expected and all(w in text for w in words)
            rows.append(dict(mode=mode,question=question,citations=refs,complete=True,
                             operators_ms=trace.get("operators"),planning_ms=trace.get("planning_ms"),**cost))
    return rows


if __name__=="__main__":
    result=paired(json.loads(Path(sys.argv[1]).read_bytes()))
    result["workflows"]=workflow()
    with Path(__file__).with_name("comparison.json").open("x") as f:
        json.dump(result,f,indent=2)
