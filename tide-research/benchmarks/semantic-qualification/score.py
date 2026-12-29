"""Offline scoring. No model call, catalog write or credential access."""
from replay import spec,requests,models,read,digest
from extract import parse
from pathlib import Path
import json,sys
from collections import Counter
if not __debug__:raise ValueError("assertions required")
def proposals(s):
    def unique(pairs):
        if len(dict(pairs))!=len(pairs):raise ValueError
        return dict(pairs)
    try:
        msg=json.loads(s,object_pairs_hook=unique)
        if type(msg)!=dict or set(msg)!={"claims"} or type(msg["claims"])!=list:raise ValueError
        return msg["claims"]
    except (TypeError,ValueError):return [None]

def sign(x):return dict(kind=x["kind"],quote=x["quote"])
def run(which):
    gold=read("gold.json","a38858ad21cc85592479a80a3394fb922acb28d1c101130b0f7d55c6b1039c94")
    answers=[json.loads(line) for line in Path(which+".jsonl").read_text().splitlines()]
    hashes=[r["request_hash"] for r in requests(which)]
    for alias in models:
        rows=list(requests(alias))
        assert [r["request_hash"] for r in rows]==hashes
        assert json.loads(Path(alias+"-requests.json").read_bytes())==rows
    results=[]
    for d,expected,reply,h in zip(spec["inputs"],gold,answers,hashes,strict=True):
        assert (d["source"],h,models[which])==(reply["id"],reply["request_hash"],reply["model"])
        text=d["text"]
        candidates=parse(text)
        ps=proposals(reply["raw"])
        for x in candidates:
            assert text[slice(*x["span"])]==x["quote"]
        valid=[x for x in candidates if sign(x) in ps]
        raw=sum(sign(x) in ps for x in expected)
        loc=dict(source=d["source"],page=d["page"],sha256=digest(text.encode()))
        results.append(dict(**loc,candidates=candidates,validated=valid,raw_matches=raw,
                            proposals=len(ps),gold=len(expected),matches=sum(x in expected for x in candidates),
                            validated_matches=sum(x in expected for x in valid)))
    totals={k:sum(r[k] for r in results) for k in ("raw_matches","gold","matches","validated_matches","proposals")}
    for k in ("candidates","validated"):
        totals[k]=sum(len(r[k]) for r in results)
        totals[k+"_negative_rejections"]=sum(not r["gold"] and not r[k] for r in results)
    totals["raw_negative_silence"]=sum(not r["gold"] and not r["proposals"] for r in results)
    for k in ("prompt","tokens","seconds"):totals[k]=sum(r[k] for r in answers)
    print(totals)
    Path(which+"-metrics.json").write_text(json.dumps(dict(summary=totals,results=results),indent=2))
if __name__=="__main__":run(sys.argv[1])
