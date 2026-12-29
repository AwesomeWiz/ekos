"""Validate replay consistency and reproduce the two small scorecards offline."""
from pathlib import Path
import json,statistics,hashlib
def read(name):return json.loads(Path(name+".json").read_bytes())
d=read("profile")
assert __debug__ and len(d)==12
for r in d:
    assert len(r["data"])==12
    for x,y in zip(r["data"],d[0]["data"]):
        assert all(x[k]==y[k] for k in ("size","held","svc","output","facts"))
        assert len(x["samples"])==9
m=statistics.median
lines=["# CB-2 paired profiles","","Median of three trial medians after one warm-up per case. Times in ms. Peak traced bytes and retained blocks apply to a separate decode. Held variants include one extra provenance-bearing fact on the hot path.","","|Arm|Base fanout|Held|Service|Decode|Fresh output|Peak bytes|Blocks|","|---|---:|---|---|---:|---:|---:|---:|"]
for v in ("original","identifier","empty","both"):
    for i in range(12):
        g=[r["data"][i] for r in d if r["variant"]==v]
        x=g[0]
        vals=[round(m(m(t[j] for t in r["samples"][1:]) for r in g),3) for j in (0,1)]
        lines.append("|"+"|".join(map(str,[v,x["size"],x["held"],x["svc"],*vals,m(r["memory"][1] for r in g),m(r["blocks"] for r in g)]))+"|")
table="\n".join(lines)+"\n"
if not Path("profiles.md").exists():Path("profiles.md").write_bytes(table.encode())
assert Path("profiles.md").read_bytes()==table.encode()
a=read("ai")
for arm in ("MS","LR"):
    g=[r for r in a["results"] if r["arm"]==arm]
    assert len(g)==9 and len({(r["group"],r["case"]) for r in g})==9
    print(arm,{k:sum(r[k] for r in g) for k in ("match","need","recalled","supported","cited","exact_citations","prompt","completion","seconds","index_s")})
    print("external",sum(r["match"] for r in g[:4]),"abstentions",sum(r["abstain"] for r in g[-2:]))
b=read("graph")
assert len(b["results"])==7 and b["model"]==a["model"] and len(b["calls"])==12
print("graph tokens",*[sum(row[i] for row in b["calls"]) for i in (1,2)])
if Path("manifest.sha256").exists():
    assert {l[66:]:l[:64] for l in Path("manifest.sha256").read_text().splitlines()}=={
        p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(".").iterdir() if p.is_file() and p.name!="manifest.sha256"}
    print("inventory verified")
