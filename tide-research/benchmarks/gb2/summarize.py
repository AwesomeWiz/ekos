"""Recompute stage totals and verify results from frozen observations, offline."""
import csv
import hashlib
import io
import json
import math
import statistics
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/"gb1"))
from workload import labels, cases, events, fingerprint


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def summarize():
    stream = io.StringIO(newline="")
    writer = csv.writer(stream,lineterminator="\n")
    writer.writerow("load block arm startup_schema_ms bulk_ms updates_ms stats_with_plans_ms first_p50_ms warm_p50_ms warm_p95_ms diagnostic_ms shutdown_ms lifecycle_s process_cpu_s peak_MiB closed_MiB".split())
    for n in (1000,10000,100000):
        gold = labels(n)
        batches = {name:fingerprint((i,name,c,r)) for i,(name,c,r) in enumerate(events(n),1)}
        for i in range(2):
            for a in ("graph","tide","stats"):
                data = json.loads((root/f"{n}-{i}-{a}.json").read_bytes())
                assert (data["n"],data["arm"]) == (n,a)
                raw = data["raw"]
                stages = {r["stage"]:r for r in raw}
                assert {k:stages[k]["sha256"] for k in batches} == batches
                needle = {"graph":"NodeUniqueIndexSeek","tide":"ix_fact_versions_known","stats":"ix_fact_versions_k1"}[a]
                assert needle in str(stages["diagnostic"]["plan"])
                expected = {(t,q.name) for t in range(6) for q in cases(n)}
                warm,first = [],[]
                for r in raw:
                    if "case" not in r:
                        continue
                    expected.remove((r["trial"],r["case"]))
                    value,proof = gold[r["case"]]
                    assert json.dumps(r["result"]) == json.dumps([value,sorted(proof)])
                    assert r["correct"] and r["witnesses"]
                    if value != "withhold":
                        (first if r["trial"] == 0 else warm).append(r["ms"])
                assert not expected and len(warm)==65 and len(first)==13
                def ms(k):
                    return stages.get(k,{}).get("ms",0)
                life = stages["lifecycle"]
                values = [ms("startup")+ms("schema")+ms("startup_with_schema"),ms("load"),
                          sum(ms(k) for k in batches if k!="load"),ms("statistics"),
                          statistics.median(first),statistics.median(warm),sorted(warm)[math.ceil(.95*len(warm))-1],
                          ms("diagnostic"),ms("shutdown"),life["ms"]/1000,life["cpu_ms"]/1000,
                          life["peak_bytes"]/2**20,data["bytes_after_close"]/2**20]
                writer.writerow([n,i,a,*[round(v,3) for v in values]])
        m = json.loads((root/f"maintenance-{n}.json").read_bytes())
        assert m["n"]==n and m["hot_count"]==n+4+n//1000+n//10
        assert len(m["records"])==16
        for row in m["records"]:
            index = "ix_fact_versions_known" if row["stage"]=="load" else "ix_fact_versions_k1"
            assert index in row["plan"][0]
            value,proof = gold["initial" if "tx_from <= 1 " in row["statement"] else "same_start"]
            assert row["result"] == [value,sorted(proof)]
            assert len(row["ms"])==4 and row["plan"]
    drift = json.loads((root/"drift.json").read_bytes())
    assert [d["stage"] for d in drift]==["monoculture","stale","optimize","targeted"]
    for i,d in enumerate(drift):
        assert d["result"]==([[],[]] if not i else gold["initial"])
        assert len(d["ms"])==6 and d["plan"]
        assert ("ix_fact_versions_k1" if i==3 else "sqlite_autoindex_fact_versions") in d["plan"][0]
    return stream.getvalue().encode()


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    if sys.argv[1:]==["--emit"]:
        sys.stdout.buffer.write(summarize())
    else:
        manifest = root/"manifest.sha256"
        pins = {line[66:]:line[:64] for line in manifest.read_text().splitlines()}
        files = [p for p in root.iterdir() if p.is_file() and p!=manifest]
        files.append(root.parent/"gb1"/"manifest.sha256")
        assert pins=={(".."+"/gb1/" if p.parent!=root else "")+p.name:digest(p) for p in files}
        assert summarize()==(root/"summary.csv").read_bytes()
        print("Verified inventory, GB-1 manifest pin, 18 independent runs and 4 maintenance traces.")
