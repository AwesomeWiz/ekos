"""Reuse the published local observations, export identical six-memo payloads offline."""
from replay import spec,models,digest
from extract import root,groups,parse
import json,ast
from pathlib import Path
from score import proposals,sign
def main():
    tree=ast.parse((root/"extract.py").read_text())
    assert any(isinstance(n,ast.Constant) and n.value==spec["system"] for n in ast.walk(tree))
    original=json.loads((root/"proposals.json").read_bytes())
    _,docs,_=next(groups())
    batch=[]
    for d,obs in zip(docs,original["documents"],strict=True):
        assert digest(d.encode())==obs["sha"]
        assert parse(d)==obs["assertions"] and not obs["matched"]
        assert not any(sign(x) in proposals(obs["raw"]) for x in parse(d))
        p={k:spec[k] for k in ("options","think","stream","format")}
        p["messages"]=[dict(role="system",content=spec["system"]),dict(role="user",content=d)]
        batch.append(dict(id=obs["source"],request_hash=digest(json.dumps(p,sort_keys=True).encode()),body=p))
    for alias,name in models.items():
        Path("original-"+alias+".json").write_text(json.dumps([dict(r,body=dict(r["body"],model=name)) for r in batch],indent=2))
    print("Original six inputs verified and exported. No inference.")
if __name__=="__main__":main()
