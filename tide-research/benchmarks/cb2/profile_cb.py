"""Run variants in separate processes on temporary application copies."""
import os,sys,tempfile,shutil,json,subprocess,hashlib,difflib,cProfile,pstats,tracemalloc
from pathlib import Path
from time import perf_counter_ns as tick
from dataclasses import replace
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/"cb1"))
import run
from workload import Request
import tide

def modify(root,variant):
    changes=[]
    for name in ("model.py","store_codec.py"):
        path=root/"tide"/name
        src=text=path.read_text()
        if name=="model.py" and variant in ("identifier","both"):
            text=text.replace("from dataclasses import","import re\nfrom dataclasses import",1)
            text=text.replace("def validate_identifier",r'_CONTROL = re.compile(r"[\x00-\x1f\x7f]")'+"\n\n\ndef validate_identifier")
            text=text.replace("    if any(ord(character)", "    if type(value) is str:\n        if _CONTROL.search(value) is None:\n            return\n    if any(ord(character)")
        if name=="store_codec.py" and variant in ("empty","both"):
            text=text.replace('additional_resources=tuple(json.loads(row["additional_resources"]))',
                'additional_resources=() if row["additional_resources"] == "[]" else tuple(json.loads(row["additional_resources"]))')
            text=text.replace('additional_sources=tuple(SourceReference','additional_sources=() if row["additional_sources"] == "[]" else tuple(SourceReference')
        if src!=text:
            path.write_text(text)
            changes.extend(difflib.unified_diff(src.splitlines(True),text.splitlines(True),
                "a/tide-research/tide/"+name,"b/tide-research/tide/"+name))
    return ''.join(changes)

def bench(root):
    from tide.store_codec import decode_version,encode_version
    from tide.model import validate_identifier,SourceReference
    assert Path(tide.__file__).resolve().parents[1]==root
    for i in [*range(256),0x2028,0x200d,0x1f600]:
        try:validate_identifier("p"+chr(i)+"q")
        except ValueError:assert i<32 or i==127
        else:assert i>=32 and i!=127
    result=[]
    for n in [1000,10000,100000]:
        hot=n//100
        for held in (False,True):
            db=run.s.Tide(root/f"case{n}-{held}")
            try:
                from workload import Version
                rows=[Version(str(i),1,"hot",("owner-δ-"+str(i) if held else "o"+str(i%89)),1) for i in range(hot)]
                rows.extend(Version(f"s{i}",1,"sel"+str(i),"one",1) for i in range(200))
                db.update(1,(),rows)
                if held:
                    with db.store.read_view("gb1") as v:
                        base=decode_version(v.conn.execute("SELECT * FROM fact_versions LIMIT 1").fetchone())
                    f=replace(base,key=replace(base.key,fact_id="extra"),tx_from=2,
                        additional_resources=("other",),additional_sources=(SourceReference("doc","2","other"),))
                    db.store.commit("gb1",2,insert=[f],unit_id="support")
                db.store._anchor.execute("ANALYZE fact_versions")
                for svc in ("hot","sel0"):
                    q=Request("read",epoch=2 if held else 1,service=svc,deny="registry:0" if held else "")
                    with db.store.read_view("gb1") as v:
                        raw=v.conn.execute("SELECT * FROM fact_versions WHERE k1=?",(svc,)).fetchall()
                    def decode():return [decode_version(x) for x in raw]
                    facts=decode()
                    assert all(encode_version(f)==dict(r) for f,r in zip(facts,raw))
                    value=run.encoded(run.s.execute(db,q))
                    samples=[]
                    for _ in range(9):
                        t=tick(); copy=decode(); a=tick()
                        payload=run.encoded(run.s.execute(db,q)); b=tick()
                        assert payload==value and copy==facts
                        samples.append([(a-t)/1e6,(b-a)/1e6])
                    tracemalloc.start()
                    live=decode()
                    mem=tracemalloc.get_traced_memory()
                    blocks=sum(x.count for x in tracemalloc.take_snapshot().statistics("filename"))
                    tracemalloc.stop()
                    profile=[]
                    if hot==1000 and svc=="hot":
                        pr=cProfile.Profile()
                        pr.runcall(decode)
                        for (file,line,fn),(cc,nc,tt,ct,_) in sorted(pstats.Stats(pr).stats.items(),key=lambda x:-x[1][3])[:25]:
                            profile.append([Path(file).name,line,fn,nc,tt,ct])
                    result.append(dict(size=hot,held=held,svc=svc,samples=samples,blocks=blocks,memory=mem,
                        output=hashlib.sha256(value).hexdigest(),facts=hashlib.sha256(run.encoded([encode_version(f) for f in facts])).hexdigest(),profile=profile))
            finally:db.store.close()
    return result

if __name__=="__main__":
    if not __debug__:raise RuntimeError
    if len(sys.argv)>1:
        print(json.dumps(bench(Path.cwd())))
    else:
        base=Path(tide.__file__).resolve().parents[1]
        results=[]
        for trial,order in enumerate(["original identifier empty both","both empty identifier original","empty original both identifier"]):
            for variant in order.split():
                with tempfile.TemporaryDirectory() as tmp:
                    root=Path(tmp)
                    for folder in ("tide","migrations"):shutil.copytree(base/folder,root/folder)
                    patch=modify(root,variant)
                    if trial==0 and variant=="both":Path("decode.patch").write_text(patch,newline="\n")
                    data=json.loads(subprocess.check_output([sys.executable,"-B",__file__,"child"],cwd=root,
                        env=dict(os.environ,PYTHONPATH=str(root)+os.pathsep+os.environ["PYTHONPATH"])))
                    keys=[(x["facts"],x["output"]) for x in data]
                    if results:assert keys==gold
                    else:gold=keys
                    results.append(dict(variant=variant,trial=trial,data=data))
                    print(variant,trial,flush=True)
        Path("profile.json").write_text(json.dumps(results,indent=1))
