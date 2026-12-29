"""Paired wins/losses, Wilson intervals and unpooled task results."""
from common import *
import statistics,math,csv
from collections import defaultdict,Counter
runs=defaultdict(dict)
cases={g+"#"+str(i):q for g,d,qs in groups() for i,q in enumerate(qs)}
assert len(cases)==60
for name in ("native","lexical","episodes","matched","hybrid"):
    d=json.loads((root/(name+".json")).read_bytes())
    print(name,"wall cpu peak",round(d["elapsed"],1),round(d["cpu"],1),round(d["peak"]/1048576,1))
    for x in d["rows"]:
        k=x["key"].replace("registry","registry#") if name=="episodes" else x["key"]
        assert cases[k][0]==x["cat"]
        rows=runs[x.get("arm",name)]
        assert k not in rows
        rows[k]=x

def row(a,k,items):
    n=len(items)
    def total(field):return sum(x.get(field,0) or 0 for x in items)
    m=total("ok");z=1.96;p=m/n
    center=(p+z*z/(2*n))/(1+z*z/n)
    radius=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    lat=sorted(x["seconds"] for x in items)
    return dict(arm=a,group=k,n=n,correct=m,low=round(center-radius,3),high=round(center+radius,3),
        p50=round(statistics.median(lat),4),p95=round(lat[math.ceil(n*.95)-1],4),
        relevant=total("need"),retrieved=total("hit"),cited=sum(len(x["cited"]) for x in items),
        supported=total("valid"),exact_sets=total("exact") if a!="native" else "",
        abstain=total("abstain"),errors=sum("error" in x for x in items),
        wrong_commit=sum(not x["ok"] and not x["abstain"] and "error" not in x and a!="native"
            and x["prediction"]!=hashlib.sha256(b"INVALID").hexdigest() for x in items),
        reader_calls=sum("tokens" in x for x in items),prompt=total("prompt"),completion=total("tokens"))
result=[]
for a,rows in runs.items():
    assert len(rows)==(30 if a in ("episodes","hybrid") else 60)
    for k in ("all","controlled","external",*sorted({x["cat"] for x in rows.values()})):
        selected=[x for key,x in rows.items() if k in ("all",x["cat"],"controlled" if key.startswith("registry") else "external")]
        if selected:result.append(row(a,k,selected))
pairs=[]
for a,b in runs.items():
    for c,d in runs.items():
        if a>=c:continue
        for group in ("controlled","external"):
            keys=[k for k in b.keys()&d.keys() if k.startswith("registry")== (group=="controlled")]
            if not keys:continue
            pairs.append(dict(a=a,b=c,group=group,n=len(keys),a_only=sum(b[k]["ok"] and not d[k]["ok"] for k in keys),
                b_only=sum(d[k]["ok"] and not b[k]["ok"] for k in keys),
                both=sum(d[k]["ok"] and b[k]["ok"] for k in keys)))
for name,records in [("scores",result),("pairs",pairs)]:
    import io
    buf=io.StringIO(newline="")
    w=csv.DictWriter(buf,fieldnames=records[0],lineterminator="\n")
    w.writeheader();w.writerows(records)
    path=root/(name+".csv")
    if "--create" in sys.argv:
        with path.open("xb") as f:f.write(buf.getvalue().encode())
    assert path.read_bytes()==buf.getvalue().encode()
if (root/"manifest.sha256").exists():
    assert {l[66:]:l[:64] for l in (root/"manifest.sha256").read_text().splitlines()}=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir() if p.is_file() and p.name!="manifest.sha256"}
