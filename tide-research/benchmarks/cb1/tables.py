"""Render per-scale medians and between-run ranges without pooling trials."""
import csv
import statistics
import sys
from pathlib import Path

root=Path(__file__).resolve().parent
arms=dict(A="TIDE default",B="TIDE stats",C="Direct SQLite",D="XTDB",E="DuckDB",F="Neo4j")
rows=list(csv.DictReader((root/"trials.csv").open()))
components=list(csv.DictReader((root/"components.csv").open()))
body=["# CB-1 · Measured distributions","",
      "Median [minimum–maximum] of **three independent database estimates**. "
      "Each database has 72 eligible warm calls. Selective excludes the eight fanout calls. "
      "Times in milliseconds unless labeled. Warm QPS is serial service throughput. "
      "See [trials](trials.csv), [full ranges](ranges.csv), [per-query components](components.csv) and [methods](METHOD.md).",""]


def table(title,labels,keys,subset):
    body.extend(["### "+title,"","|Arm|"+"|".join(labels)+"|","|---|"+"---:|"*len(labels)])
    for arm,label in arms.items():
        entries=[r for r in subset if r["arm"]==arm]
        cells=[]
        for k in keys:
            v=[sum(float(r[x]) for x in k.split("+")) for r in entries]
            assert len(v)==3
            cells.append(f"{statistics.median(v):.2f} [{min(v):.2f}–{max(v):.2f}]")
        body.append("|"+arm+" "+label+"|"+"|".join(cells)+"|")
    body.append("")


for n in ("1000","10000","100000"):
    subset=[r for r in rows if r["n"]==n]
    body.extend(["## "+f"{int(n):,}"+" initial records",""])
    table("Reads",["First","Selective P50","Fanout P50","Warm P50","P95","P99","QPS"],
          "first_ms select_p50 fan_p50 warm_p50 warm_p95 warm_p99 warm_qps".split(),subset)
    table("Initialization and writes",["Startup + schema","Load","Correction","Same start","Two backdates","Sparse","Dense","Explicit stats"],
          "startup_ms+schema_ms load_ms correction_ms same_start_ms backdates_ms sparse_ms dense_ms stats_ms".split(),subset)
    table("Lifecycle",["Wall s","CPU s","Peak MiB","Closed MiB","Load rows/s"],
          "life_s cpu_s peak_MiB disk_MiB bulk_per_s".split(),subset)
body.extend(["## SQLite stage attribution at 100K","",
             "Microseconds. Median of three within-database warm medians. Evaluation includes policy time. "
             "A dash denotes a stage without separate instrumentation. Total includes connection, read view, fence, "
             "ordering, aggregation and other overhead.","",
             "|Request|Arm|Guard|Bind|SQL|Decode|Coverage|Policy|Evaluation|Proof output|Serialize|Total|",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"])
for key in ("same_start","fan","fan_count","two_hop","range","no_authority"):
    for arm in "ABC":
        group=[r for r in components if r["query"]==key and r["arm"]==arm and r["n"]=="100000"]
        row=[key,arm]
        for field in ("guard","bind","sql","decode","cert","policy","evaluate_inclusive","proof","serialize","p50"):
            vs=[float(x[field+"_us"]) for x in group if x[field+"_us"]]
            row.append(f"{statistics.median(vs):.2f}" if vs else "–")
        body.append("|"+"|".join(row)+"|")
output=("\n".join(body)+"\n").encode()
dest=root/"TABLES.md"
if "--create" in sys.argv:
    with dest.open("xb") as fp:
        fp.write(output)
if dest.read_bytes()!=output:
    raise ValueError("table mismatch")
