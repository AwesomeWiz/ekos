"""Offline trace of the published native path. No question labels enter execution."""
import json, hashlib
from collections import Counter
from extract import pilot, groups, root, clock, save, parse
import native
from intelligence.knowledge_execution import Trace

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def main():
    original=json.loads((root.parent/"cb3/native.json").read_bytes())["rows"]
    rows=[]
    inputs=[]
    seen={}
    with pilot() as physical:
        for group,docs,questions in groups():
            start=clock()
            items=native.ingest(group,docs)
            elapsed=clock()-start
            scope=frozenset(i.source.resource_id for i in items)
            calls=[]
            def policy(a,s,f):
                calls.append(1)
                return a==native.auth and s==scope and not f
            for i,(doc,item) in enumerate(zip(docs,items,strict=True)):
                rec=item.restore()
                assert rec.kind=="document" and rec.metadata=={}
                begin=clock()
                page=physical(doc.encode()).result.pages[0]
                inputs.append(dict(group=group,id=rec.document_id,raw=digest(doc),native=digest(rec.text),
                                   pilot=digest(page.text),pilot_s=clock()-begin))
                if group=="registry":
                    for claim in parse(page.text):
                        seen.setdefault(claim["kind"],[]).append((i,claim["span"]))
            for j,(_,q,*_) in enumerate(questions):
                calls.clear()
                trace=Trace()
                result=native.execute(q,items,native.auth,policy,trace=trace)
                old=original[len(rows)]
                assert (group+"#"+str(j),result.status)==(old["key"],old["status"])
                assert not result.documents and not old["seen"] and old["prediction"]==digest("UNSUPPORTED")
                rows.append(dict(key=old["key"],question_sha=digest(q),intent=trace.plan.intent.value,
                    category=old["cat"],status=result.status,checks=len(calls),bindings=trace.bindings,
                    reads=trace.reads,route=trace.route,ms=trace.elapsed_ms,ingest_s=elapsed if j==0 else 0))
    assert len(rows)==len(original)==60
    print(len(inputs),Counter((r["intent"],r["status"],r["checks"],r["category"]) for r in rows))
    print(sum(d["raw"]!=d["native"] for d in inputs),sum(d["raw"]!=d["pilot"] for d in inputs))
    save("audit",dict(rows=rows,inputs=inputs,spans=seen))
if __name__=="__main__":main()
