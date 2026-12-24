"""Audit a completed run. R2 replay consumes previously ranked candidates only."""
from collections import Counter
import json
from pathlib import Path

from adaptive_planner.contracts import (AnswerKind, Budget, Capability, Cost, Estimate, Intent,
                                       Modality, Need, Query, Route)
from adaptive_planner.planner import Planner, Registry
from adaptive_planner.synthetic import ScriptedStrategy
from benchmarks.conversation.evaluate_v3 import AUTH, eligible, read
from intelligence.entity_conversation import answer_turn

ROOT = Path(__file__).parent / "results"


def replay(scene, case, index):
    records = eligible(scene,case)
    scope = frozenset(r.resource for r in records)
    def policy(a, resources, facts):
        return a == AUTH and resources <= scope and not facts
    q = case["question"]
    intent = Intent.SEMANTIC if q.casefold().startswith(("explain","describe")) else Intent.LOOKUP
    need = Need("document",Modality.TEXT)
    strategies = []
    for route, price, utility in ((Route.LEXICAL,1,600),(Route.VECTOR,30,800 if intent==Intent.SEMANTIC else 500)):
        capability = Capability(route.value,route,frozenset({intent}),frozenset({Modality.TEXT}))
        strategies.append(ScriptedStrategy(capability,Estimate(Cost(price,price),utility),None))
    query = Query(case["id"],q,intent,AnswerKind.EVIDENCE,AUTH,scope,
                  frozenset({Route.LEXICAL,Route.VECTOR}),Budget(Cost(100,100),1,1),needs=frozenset({need}))
    plan = Planner(Registry(tuple(strategies)),policy).plan(query)
    step, = plan.steps
    ranked = index[case["id"],"B1" if step.route==Route.VECTOR else "B2"]["reads"]
    catalog = {r.document_id:r for r in records}
    result = answer_turn(q,[catalog[i] for i in ranked],AUTH,policy,previous=case.get("previous"))
    baseline = index[case["id"],"B5"]
    return dict(case=case["id"],route=step.route.value,
                matches=(result.status==baseline["status"] and result.text==baseline["answer"]
                         and list(result.documents)==baseline["citations"]))


def audit():
    data = json.loads((ROOT/"v3-comparative.json").read_bytes())
    index = {(r["case"],r["mode"]):r for r in data["rows"]}
    rows = [replay(s,c,index) for s in read("questions") for c in s["cases"]]
    labels = read("labels")
    # Only score first subjects where a gold anchor is explicitly identifiable.
    # Quoted document ids describe passages, not the commit anchor.
    resolution = Counter()
    by_status = Counter()
    for key, label in labels.items():
        row = index[key,"B8"]
        by_status[label["status"],row["status"]] += 1
        if label["status"]=="clarify" and key.split("/")[-1] in {"duplicate","ambiguous-sum"}:
            resolution["collisions"] += 1
            resolution["detected"] += row["status"]=="clarify"
        if label["status"]=="answer":
            resolution["gold"] += 1
            if row["bindings"]:
                status, shortlist = row["bindings"][0]
                resolution["resolved"] += status=="resolved"
                resolution["correct"] += status=="resolved" and shortlist[:1]==label["sources"][:1]
                resolution["top3"] += label["sources"][0] in shortlist
        if key.split("/")[-1]=="missing":
            resolution["negative"] += 1
            resolution["false"] += bool(row["bindings"] and row["bindings"][0][0]=="resolved")
    return dict(r2_replay=rows,matched=sum(r["matches"] for r in rows),resolution=resolution,
                statuses={f"{a}->{b}":n for (a,b),n in by_status.items()})


if __name__=="__main__":
    output = audit()
    print({k:v for k,v in output.items() if k!="r2_replay"})
    with (ROOT/"v3-audit.json").open("x") as stream:
        json.dump(output,stream,indent=2)
