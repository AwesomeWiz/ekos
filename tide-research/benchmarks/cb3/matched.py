"""Shared BGE indexing and deterministic ranking, separate Qwen request per arm."""
from common import *
import ai,asyncio,math,collections
import numpy as np
def tokens(t):return re.findall(r"\w+",t.casefold())
def bm25(docs):
    words=[tokens(t) for t in docs]
    df=collections.Counter(x for d in words for x in set(d))
    avg=sum(map(len,words))/len(words)
    tf=list(map(collections.Counter,words))
    def rank(q):
        return sorted(range(len(words)),key=lambda i:-sum(math.log(1+(len(words)-df[w]+.5)/(df[w]+.5))*tf[i][w]*2.5/(tf[i][w]+1.5*(.25+.75*len(words[i])/avg)) for w in set(tokens(q))))
    return rank
class Index(ai.Vectors):
    def rank(self,text,k):
        assert self.question==text
        return self.order[:k]
async def main():
    data=dict(rows=[],writes=[],model=ai.digest,startup=clock()-start)
    arms=["BM25","vector","fusion","MS","LR"]
    for group,source,qs in groups():
        docs=[f"SRC{i} "+d for i,d in enumerate(source)]
        t=clock();bm=bm25(docs);u=clock()
        index=Index(docs)
        data["writes"].append(dict(group=group,bm=u-t,bge=clock()-u))
        for j,case in enumerate(qs):
            q=case[1];key=group+"#"+str(j)
            t=clock();bo=bm(q);u=clock()
            index.question=q
            index.order=ai.Vectors.rank(index,q,len(docs))
            vo=list(index.order);end=clock()
            shift=(len(data["rows"])//5)%5
            for arm in arms[shift:]+arms[:shift]:
                a=clock()
                shared=(u-t if arm in ("BM25","fusion") else 0)+(end-u if arm!="BM25" else 0)
                if arm in ("MS","LR"):
                    ctx=await ai.ask(arm,docs,index,q)
                else:
                    order=bo if arm=="BM25" else vo if arm=="vector" else sorted(bo,key=lambda i:-1/(61+bo.index(i))-1/(61+vo.index(i)))
                    ctx="\n".join(docs[i] for i in order[:4])
                v,c,seen,extra=answer(q,ctx)
                data["rows"].append(score(case,key,v,c,seen,arm=arm,seconds=clock()-a+shared,shared=shared,**extra))
            save("matched",data)
            print(key,flush=True)
asyncio.run(main())
