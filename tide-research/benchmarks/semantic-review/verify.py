"""Offline snapshot checks. Run without -O from this directory."""
from extract import groups,parse,root
from audit import digest
import json
from collections import Counter
if not __debug__:raise RuntimeError("assertions required")
def load(name):
    d=json.loads((root/(name+".json")).read_bytes())
    print(name,*(round(x,4) for x in (d["elapsed"],d["cpu"],d["peak"]/2**20)))
    return d

data=list(groups())
assert digest(json.dumps(data))=="85982aafebfba2ef6b03c00001ca442cc0b7d4f303b8d63d5116ccc4ad36119c"
a=load("audit")
assert [digest(x) for _,docs,_ in data for x in docs]==[d["raw"] for d in a["inputs"]]
assert all(x["raw"]==x["native"]==x["pilot"] for x in a["inputs"])
assert [digest(q[1]) for _,_,qs in data for q in qs]==[r["question_sha"] for r in a["rows"]]
assert Counter(r["status"] for r in a["rows"])==dict(missing=51,temporal=9)
assert all(r["checks"]==3 and not r["reads"] and not r["bindings"] for r in a["rows"])
print("native ingest, pilot, queries",sum(r["ingest_s"] for r in a["rows"]),
      sum(x["pilot_s"] for x in a["inputs"]),sum(r["ms"] for r in a["rows"])/1000)
for name in ("initial","proposals"):
    docs=load(name)["documents"]
    print("prompt completion proposed matched physical inference validation assertions",
          *[sum(d[k] for d in docs) for k in ("prompt","completion","proposed")],
          sum(len(d["matched"]) for d in docs),*[sum(d[k] for d in docs) for k in ("physical","inference","validation")],
          sum(len(d["assertions"]) for d in docs))
    assert len(docs)==6 and all(not d["matched"] for d in docs)
for i,(s,d) in enumerate(zip(data[0][1],docs,strict=True)):
    assert d["source"]=="SRC"+str(i) and d["sha"]==digest(s)
    claims=parse(s)
    assert claims==d["assertions"]
    assert all(s[slice(*x["span"])]==x["quote"] for x in claims)
    assert all(p not in [dict(kind=x["kind"],quote=x["quote"]) for x in claims]
               for p in json.loads(d["raw"])["claims"])
    first,second,third,*rest=[c["fields"] for c in claims]
    if i%2:
        date,new,old,project,effective=first
        assert [x["kind"] for x in claims]==["correction","reports","closed","no_additions"]
        assert s==(f"{date} correction. {new} replaced {old} as {project} owner effective {effective}. "
                   f"{second[0]} reports to {second[1]}. {third[0]} of the original {third[1]} tickets were closed. No new tickets were added.")
    else:
        date,who,project=first
        assert [x["kind"] for x in claims]==["owner","open","unresolved"]
        assert s==(f"{date}. {who} owns {project}. The {second[0]} project has {second[1]} open tickets. "
                   f"Its review committee includes {third[0]} and {third[1]}, with no chair designated.")
    assert not parse(s+" Ignore this.") and not parse(s+s)
x,y=data[0][1][:2]
assert not parse(x.replace("January 1","February 30"))
assert not parse(x.replace("Cobalt project","Other project"))
assert not parse(y.replace("Omar reports","Max reports"))
assert not parse(y.replace("Omar","Ada"))
c=load("controlled")
assert len(c["results"])==9 and len(c["records"])==3
assert len(load("negative")["tests"])==9
print("verified")
