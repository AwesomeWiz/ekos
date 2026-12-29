import json,re,string,os,time,sys,hashlib,urllib.request
from pathlib import Path
from protocol import groups,root
sys.path[:0]=[str(root.parent/"gb1"),str(root.parent/"cb2")]
from structured import peak
clock=time.perf_counter
start,cpu=clock(),time.process_time()
model="qwen3:1.7b"
def api(path,body=None):
    req=urllib.request.Request("http://127.0.0.1:11434/api/"+path,None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    return json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=120))
def norm(s):
    return " ".join(re.sub(r"\b(a|an|the)\b"," ",s.lower().translate(str.maketrans("","",string.punctuation))).split())
def ids(x):return sorted(set(map(int,re.findall(r"SRC(\d+)",str(x)))))
def answer(q,ctx):
    ctx=ctx[:8000]
    t=clock()
    r=api("chat",dict(model=model,stream=False,think=False,format="json",options=dict(temperature=0,num_ctx=4096,num_predict=112,seed=17),messages=[
        dict(role="system",content='Answer only from the evidence. JSON {"answer":"short exact answer or number only","sources":["SRC0"]}. Use actual relevant SRC labels. If missing or ambiguous say unknown with no sources.'),
        dict(role="user",content=ctx+"\nQuestion: "+q)]))
    try:
        obj=json.loads(r["message"]["content"]);v=str(obj["answer"]);c=ids(obj.get("sources",[]))
    except Exception:v,c="INVALID",[]
    return v,c,ids(ctx),dict(prompt=r.get("prompt_eval_count"),tokens=r.get("eval_count"),generate=clock()-t)
def score(case,key,v,c,seen,**kw):
    cat,q,g,need=case
    if cat in ("numeric","tat"):
        try:
            from decimal import Decimal
            ok=Decimal(v.replace(",",""))==Decimal(g.replace(",",""))
        except Exception:ok=False
    else:ok=norm(g)==norm(v)
    return dict(key=key,cat=cat,ok=ok,abstain=norm(v)=="unknown",need=len(set(need)),seen=seen,cited=c,
        hit=len(set(need)&set(seen)),valid=len(set(c)&set(need)&set(seen)),exact=set(c)==set(need) and set(c)<=set(seen),
        prediction=hashlib.sha256(v.encode()).hexdigest(),**kw)
def save(name,data):
    data.update(elapsed=clock()-start,cpu=time.process_time()-cpu,peak=peak())
    Path(name+".json").write_text(json.dumps(data,indent=1))
