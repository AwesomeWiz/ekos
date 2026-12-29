"""Fixed before inference. Gold stays in the grader."""
from pathlib import Path
import hashlib,json,os
root=Path(__file__).resolve().parent
def source(name):
    spec=next(d for d in json.loads((root.parent/'final-research/gap/datasets.json').read_bytes()) if d['path']==name)
    data=(Path(os.environ['GB_SCRATCH']).resolve().parent/name).read_bytes()
    assert hashlib.sha256(data).hexdigest()==spec['sha256']
    return json.loads(data)

def groups():
    docs=[];qs=[]
    for i,(service,a,b,m,x,y) in enumerate([('Cobalt','Ada','Omar','Lena',12,7),('Jasper','Bea','Nico','Priya',31,14),('Orchid','Mila','Ivan','June',25,4)]):
        f,g=2*i,2*i+1
        docs.extend([f"January 1, 2026. {a} owns {service}. The {service} project has {x} open tickets. Its review committee includes Kay and Sam, with no chair designated.",
          f"January 15, 2026 correction. {b} replaced {a} as {service} owner effective January 10, 2026. {b} reports to {m}. {y} of the original {service} tickets were closed. No new tickets were added."])
        qs.extend([("history",f"According to the January 1 memo, who owned {service}?",a,[f]),
          ("history",f"After the correction who owned {service} on January 9, 2026?",a,[f,g]),
          ("history",f"After the correction who owned {service} on January 10, 2026?",b,[g]),
          ("history",f"Who was the owner of {service} on January 20, 2026?",b,[g]),
          ("relationship",f"Who manages the new owner of {service}?",m,[g]),
          ("relationship",f"Which service passed from {a} to {b}?",service,[g]),
          ("numeric",f"How many open tickets did {service} have on January 1?",str(x),[f]),
          ("numeric",f"How many {service} tickets remain open after the closures?",str(x-y),[f,g]),
          ("missing",f"What is the budget of {service}?","unknown",[]),
          ("ambiguous",f"Who is the sole designated review chair of {service}?","unknown",[])])
    yield "registry",docs,qs
    for i,z in enumerate(source("fr-gap-inputs/hotpot.json")["rows"][2:22],2):
        r=z["row"];c=r["context"]
        yield "hot"+str(i),[t+": "+" ".join(s) for t,s in zip(c["title"],c["sentences"])],[("hotpot",r["question"],r["answer"],sorted({c["title"].index(k) for k in r["supporting_facts"]["title"]}))]
    n=0
    for i,t in enumerate(source("fr-tatqa-dev.json")[1:],1):
        q=next((x for x in t["questions"] if x["answer_type"]=="arithmetic"),None)
        if not q:continue
        yield "tat"+str(i),["\n".join("|".join(row) for row in t["table"]["table"])]+[x["text"] for x in t["paragraphs"]],[("tat",q["question"],str(q["answer"]),list(map(int,q["rel_paragraphs"]))+([0] if "table" in q["answer_from"] else []))]
        n+=1
        if n==10:break
if __name__=="__main__":
    data=list(groups())
    assert len(set(q[1] for _,_,qs in data for q in qs))==60
    print(hashlib.sha256(json.dumps(data).encode()).hexdigest())
