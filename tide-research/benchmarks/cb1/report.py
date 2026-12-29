"""Deterministic summaries from raw files. Run with -B and assertions enabled."""
from datetime import datetime
from io import StringIO
from pathlib import Path
import csv
import hashlib
import math
import statistics
import sys
import json

from run import suite,stream,fingerprint,digest,ROOT

med=statistics.median
sizes=(1000,10000,100000)
orders=("EBACFD","DFACBE","CDEBFA")
guards={"missing_coverage","no_authority"}
fans={"fan","fan_count"}


def percent(xs,p):
    return sorted(xs)[math.ceil(len(xs)*p)-1]


def trial(path,arm,n,i,events,identity):
    raw=json.loads(path.read_bytes())
    assert (raw["arm"],raw["n"],raw["block"])==(arm,n,i)
    st={row["stage"]:row for row in raw["stages"]}
    assert {k:st[k]["digest"] for k in events}==events
    if arm=="D":
        mapping=raw["mapping"]
        ts=[datetime.fromisoformat(mapping[str(j)]) for j in range(1,9)]
        assert all(a<b for a,b in zip(ts,ts[1:]))
    def ms(*keys):
        return sum(st.get(k,{}).get("ms",0) for k in keys)
    life=st["life"]
    items=raw["queries"]
    assert [(x["rep"],x["key"]) for x in items]==[
        (j,q) for j in range(5) for q in list(identity)[j:]+list(identity)[:j]]
    for x in items:
        assert (x["answer"] and x["proof"])==(identity[x["key"]]==x["sha"])
    def stats(group):
        eligible=[x for x in group if x["key"] not in guards]
        return dict(samples=len(eligible),answer=sum(x["answer"] for x in eligible),
                    proof=sum(x["proof"] for x in eligible))
    record=dict(n=n,arm=arm,block=i,position=orders[i].index(arm)+1,**stats(items),
        withheld=sum(x["answer"] and x["proof"] for x in items if x["key"] in guards),
        first_ms=items[0]["ns"]/1e6,
        startup_ms=ms("startup"),schema_ms=ms("schema"),load_ms=ms("load"),
        correction_ms=ms("correction"),alternative_ms=ms("alternative"),same_start_ms=ms("same_start"),
        sparse_ms=ms("sparse"),dense_ms=ms("dense"),backdates_ms=ms("retro3","retro4"),
        stats_ms=ms("stats"),mapping_ms=ms("mapping"),diagnostic_ms=ms("plan"),close_ms=ms("close"),
        life_s=life["ms"]/1000,cpu_s=life["cpu_ms"]/1000,peak_MiB=life["peak_bytes"]/2**20,
        disk_MiB=raw["bytes"]/2**20,bulk_per_s=n*1000/ms("load"))
    for label,group in (("warm",[x for x in items if x["rep"] and x["key"] not in guards]),
                        ("select",[x for x in items if x["rep"] and x["key"] not in guards|fans]),
                        ("fan",[x for x in items if x["rep"] and x["key"] in fans])):
        xs=[x["ns"]/1e6 for x in group]
        record.update({label+"_n":len(xs),label+"_p50":med(xs),label+"_p95":percent(xs,.95),
                       label+"_p99":percent(xs,.99),label+"_qps":1000/statistics.mean(xs)})
    parts=[]
    for q in identity:
        group=[x for x in items if x["key"]==q and x["rep"]]
        row=dict(n=n,arm=arm,block=i,query=q,samples=len(group),proofs=group[0]["count"],
                 p50_us=med(x["ns"] for x in group)/1000)
        for name in ("guard","bind","sql","decode","cert","policy","evaluate_inclusive","proof","serialize"):
            vals=[x["parts"].get(name,0) for x in group]
            row[name+"_us"]=med(vals)/1000 if any(name in x["parts"] for x in group) else ""
        parts.append(row)
    return record,parts


def build():
    trials=[]
    components=[]
    summary=[]
    for n in sizes:
        qs,gold=suite(n)
        identity={q.name:digest(gold[q.name]) for q in qs}
        events={name:fingerprint((i,name,close,rows)) for i,(name,close,rows) in enumerate(stream(n),1)}
        for arm in "ABCDEF":
            sub=[]
            for i in range(3):
                path=ROOT/f"{arm}-{n}-{i}.json"
                r,p=trial(path,arm,n,i,events,identity)
                trials.append(r)
                components.extend(p)
                sub.append(r)
            for k in list(r)[7:]:
                vals=[row[k] for row in sub]
                summary.append(dict(n=n,arm=arm,metric=k,trials=len(vals),minimum=min(vals),
                                    median=med(vals),maximum=max(vals)))
    for name,rows in (("trials",trials),("components",components),("ranges",summary)):
        s=StringIO(newline="")
        w=csv.DictWriter(s,fieldnames=rows[0],lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow({k:round(v,6) if isinstance(v,float) else v for k,v in row.items()})
        p=ROOT/(name+".csv")
        if "--create" in sys.argv:
            with p.open("xb") as fp:
                fp.write(s.getvalue().encode())
        assert p.read_bytes()==s.getvalue().encode()
    history={"initial","before_boundary","at_boundary","alternative","same_start",
             "sparse_update","dense_update","revision7","revision8"}
    historical=[q for t in trials for q in json.loads(
        (ROOT/f"{t['arm']}-{t['n']}-{t['block']}.json").read_bytes())["queries"] if q["key"] in history]
    print("Historical cuts",sum(q["answer"] and q["proof"] for q in historical),"/",len(historical))
    print({k:sum(t[k] for t in trials) for k in ("samples","answer","proof","withheld")})
    for n in sizes:
        for arm in "ABCDEF":
            sub=[t for t in trials if t["n"]==n and t["arm"]==arm]
            print(n,arm,*[round(med(t[k] for t in sub),3) for k in (
                "first_ms","select_p50","fan_p50","warm_p50","warm_p95","warm_p99",
                "warm_qps","life_s","cpu_s","peak_MiB","disk_MiB")])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("enable assertions")
    build()
    if "--create" not in sys.argv:
        pins=(ROOT/"manifest.sha256").read_text().splitlines()
        assert {line[66:]:line[:64] for line in pins}=={
            p.name:hashlib.sha256(p.read_bytes()).hexdigest()
            for p in ROOT.iterdir() if p.is_file() and p.name!="manifest.sha256"}
        print("Verified raw and derived files.")
