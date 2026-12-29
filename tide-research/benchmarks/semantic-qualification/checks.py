import json,hashlib
from pathlib import Path
from extract import groups,root
import native
from intelligence import knowledge_plan
assert Path(knowledge_plan.__file__).resolve().is_relative_to(Path("app").resolve())
prior=json.loads((root/"audit.json").read_bytes())["rows"]
changes=[]
n=0
for g,docs,qs in groups():
    items=native.ingest(g,docs)
    scope=frozenset(i.source.resource_id for i in items)
    for j,(_,q,*_) in enumerate(qs):
        old=prior[n]
        assert old["key"]==f"{g}#{j}" and hashlib.sha256(q.encode()).hexdigest()==old["question_sha"]
        r=native.execute(q,items,native.auth,lambda a,s,f:a==native.auth and s==scope and not f)
        assert not r.documents and not r.text
        if r.status!=old["status"]:
            changes.append([old["key"],old["status"],r.status])
        n+=1
assert n==60 and changes==[[f"registry#{j}","temporal","missing"] for j in (7,17,27)]
print(n,changes)
