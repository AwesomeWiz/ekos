"""Per-process accounting plus charged allocations for the five shared arms."""
import csv,sys,json,io
from pathlib import Path
root=Path(__file__).resolve().parent
out=[]
for name in ("native","lexical","matched","episodes","hybrid"):
    data=json.loads((root/(name+".json")).read_bytes())
    rows=data["rows"]
    ops=data["writes"]
    calls=[]
    if name=="episodes":
        calls=[[x["ms"]/1000,*[(x.get("usage") or {}).get(k,0) for k in ("prompt_tokens","completion_tokens")]] for x in data["stats"]["calls"]]
        write=sum(x[1] for x in ops)
    elif name=="matched":
        write=sum(x["bm"]+x["bge"] for x in ops)
    elif name=="hybrid":
        calls=data["calls"]
        write=sum(x["seconds"] for x in ops)
    else:
        write=sum(ops)
    out.append(dict(process=name,wall_s=data["elapsed"],client_cpu_s=data["cpu"],peak_MiB=data["peak"]/1048576,
        all_writes_s=write,reader_s=sum(x.get("generate",0) for x in rows),
        reader_calls=sum("tokens" in x for x in rows),reader_in=sum(x.get("prompt",0) for x in rows),
        reader_out=sum(x.get("tokens",0) for x in rows),other_recorded_calls=len(calls),
        other_in=sum(x[1] for x in calls),other_out=sum(x[2] for x in calls)))
    if name=="matched":
        allocation=[]
        for arm in ("BM25","vector","fusion","LR","MS"):
            index=sum((x["bm"] if arm in ("BM25","fusion") else 0)+(x["bge"] if arm!="BM25" else 0) for x in ops)
            reads=sum(x["seconds"] for x in rows if x["arm"]==arm)
            allocation.append(dict(arm=arm,index_s=index,queries_s=reads,charged_s=index+reads))
for file,records in (("costs",out),("allocations",allocation)):
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=records[0],lineterminator="\n")
    writer.writeheader();writer.writerows(records)
    dest=root/(file+".csv")
    if "--create" in sys.argv:
        with dest.open("xb") as fp:fp.write(stream.getvalue().encode())
    assert dest.read_bytes()==stream.getvalue().encode()
