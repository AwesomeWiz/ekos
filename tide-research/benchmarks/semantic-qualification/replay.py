"""Prepare matched Ollama requests. All remote models are offline export only."""
import json, hashlib, sys, time
from pathlib import Path
from extract import api, model
pin="e57cc78e6e91b6e03b99058966e3452bbe48813df5673d7fec01809327d9d19b"
models={"local":model,"mlx":"qwen3.5:4b-mlx","coder":"qwen2.5-coder:7b"}
def digest(b):return hashlib.sha256(b).hexdigest()
def read(path,p):
    raw=Path(path).read_bytes()
    if digest(raw)!=p:raise ValueError("changed frozen input")
    return json.loads(raw)
spec=read("inputs.json",pin)
def requests(which):
    for doc in spec["inputs"]:
        payload={k:spec[k] for k in ("options","think","stream","format")}
        payload["messages"]=[dict(role="system",content=spec["system"]),dict(role="user",content=doc["text"])]
        yield dict(id=doc["source"],request_hash=digest(json.dumps(payload,sort_keys=True).encode()),
                   body=dict(payload,model=models[which]))
if __name__=="__main__":
    which=sys.argv[1]
    batch=list(requests(which))
    if sys.argv[2:]==["--local-run"]:
        if which!="local" or model!="qwen3:1.7b":raise SystemExit("remote dispatch unavailable")
        expected="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
        if not any(m["name"]==model and m["digest"]==expected for m in api("tags")["models"]):
            raise SystemExit("unapproved local model")
        with open("local.jsonl","x") as out:
            for row in batch:
                start=time.perf_counter()
                answer=api("chat",row["body"])
                if answer["model"]!=model or not answer["done"]:raise ValueError("incomplete result")
                print(json.dumps(dict(id=row["id"],request_hash=row["request_hash"],model=model,
                    digest=expected,raw=answer["message"]["content"],prompt=answer["prompt_eval_count"],
                    tokens=answer["eval_count"],seconds=time.perf_counter()-start)),file=out,flush=True)
    elif len(sys.argv)==2:
        Path(which+"-requests.json").write_text(json.dumps(batch,indent=2))
    else:raise SystemExit("use model alias only to export")
