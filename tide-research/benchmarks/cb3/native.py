from common import *
from services.attachment_worker import text_rows
from intelligence.knowledge import Item
from intelligence.entity_conversation import Record,lexical_order
from intelligence.knowledge_execution import execute
from tide.model import AuthorizationContext,Principal
import tempfile
auth=AuthorizationContext(Principal("local","review"),1)

def ingest(group,docs):
    items=[]
    with tempfile.TemporaryDirectory() as tmp:
        for i,d in enumerate(docs):
            key="SRC"+str(i)
            path=Path(tmp)/(key+".txt")
            path.write_text(d,encoding="utf8")
            body="\n".join(x[1] for x in text_rows(path,"txt",dict(rows=10000)))
            items.append(Item.capture(Record(key,key,"r1",group,"demo/local","document",key,body,{}),auth,"p1","g1"))
    return items
def run(lex=False):
    name="lexical" if lex else "native"
    data=dict(rows=[],writes=[])
    for group,docs,qs in groups():
        t=clock()
        items=ingest(group,docs)
        scope=frozenset(i.source.resource_id for i in items)
        policy=lambda a,s,f:a==auth and s==scope and not f
        data["writes"].append(clock()-t)
        for j,case in enumerate(qs):
            t=clock()
            if lex:
                assert policy(auth,scope,())
                records=lexical_order(case[1],tuple(x.restore() for x in items))
                ctx="\n".join(r.document_id+" "+r.text for r in records[:4])
                assert policy(auth,scope,())
                v,c,seen,extra=answer(case[1],ctx)
                assert policy(auth,scope,())
            else:
                r=execute(case[1],items,auth,policy)
                v=r.text if r.status=="answer" else "UNSUPPORTED"
                c=seen=ids(r.documents)
                extra=dict(status=str(r.status))
            data["rows"].append(score(case,group+"#"+str(j),v,c,seen,seconds=clock()-t,**extra))
        save(name,data)
        print(group,len(data["rows"]),flush=True)
if __name__=="__main__":run("--lex" in sys.argv)
