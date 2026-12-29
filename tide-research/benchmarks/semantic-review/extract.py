"""Local controlled proposal extraction. No authority, ledger writes or release."""
import json,os,sys,time,re,hashlib,datetime
from pathlib import Path
from pilot import pilot
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/"cb3"))
from common import groups,api,model,clock,save
from tide.model import Ownership

# Limited assertion grammar. Each match must cover a complete sentence.
name=r"[A-Z][a-z]{1,30}"
day=r"[A-Z][a-z]+ \d{1,2}, \d{4}"
patterns=[
 ("owner",rf"({day})\. ({name}) owns ({name})\."),
 ("correction",rf"({day}) correction\. ({name}) replaced ({name}) as ({name}) owner effective ({day})\."),
 ("reports",rf"({name}) reports to ({name})\."),
 ("open",rf"The ({name}) project has (\d{{1,9}}) open tickets\."),
 ("closed",rf"(\d{{1,9}}) of the original ({name}) tickets were closed\."),
 ("no_additions",r"No new tickets were added\."),
 ("unresolved",rf"Its review committee includes ({name}) and ({name}), with no chair designated\.")]
def parse(text):
    # Require full structure, no trailing unsupported clauses.
    cursor=0
    claims=[]
    while cursor<len(text):
        for kind,expr in patterns:
            m=re.compile(expr).match(text,cursor)
            if m:break
        else:return []
        fields=list(m.groups())
        if kind in ("owner","correction"):
            for val in ([fields[0]] if kind=="owner" else [fields[0],fields[-1]]):
                try:datetime.datetime.strptime(val,"%B %d, %Y")
                except ValueError:return []
            Ownership(fields[2 if kind=="owner" else 3],fields[1])
        if kind=="open":fields[1]=int(fields[1])
        if kind=="closed":fields[0]=int(fields[0])
        claims.append(dict(kind=kind,fields=fields,span=list(m.span()),quote=m.group()))
        cursor=m.end()
        if cursor<len(text):
            if text[cursor]!=" ":return []
            cursor+=1
    if [c["kind"] for c in claims] not in (["owner","open","unresolved"],["correction","reports","closed","no_additions"]):return []
    a,b,c=[x["fields"] for x in claims[:3]]
    if claims[0]["kind"]=="owner":
        if a[2]!=b[0]:return []
    elif a[1]!=b[0] or a[3]!=c[1] or a[1]==a[2]:return []
    return claims

def main():
    data=dict(documents=[],runtime=api("version"),model=next(x["digest"] for x in api("tags")["models"] if x["name"]==model))
    assert data["model"]=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
    with pilot() as physical:
        _,docs,_=next(groups())
        for i,text in enumerate(docs):
            t=clock()
            page=physical(text.encode()).result.pages[0]
            assert page.text==text
            u=clock()
            r=api("chat",dict(model=model,stream=False,think=False,format="json",
                options=dict(temperature=0,num_ctx=4096,num_predict=320,seed=17),
                messages=[dict(role="system",content='Extract explicit statements only. Return JSON {"claims":[{"kind":"owner","quote":"exact complete sentence including dates and punctuation"}]}. Allowed kinds: owner, correction, reports, open, closed, no_additions, unresolved. Include the leading memo date and period with the first statement. Never resolve ambiguity.'),
                dict(role="user",content=page.text)]))
            v=clock()
            try:
                claims=json.loads(r["message"]["content"])["claims"]
                if not isinstance(claims,list):raise ValueError
            except (KeyError,ValueError,TypeError):claims=[{}]
            candidates=parse(text)
            accepted=[]
            for c in claims:
                for j,f in enumerate(candidates):
                    if isinstance(c,dict) and c==dict(kind=f["kind"],quote=f["quote"]) and j not in accepted:
                        accepted.append(j)
            data["documents"].append(dict(source="SRC"+str(i),sha=hashlib.sha256(text.encode()).hexdigest(),
                page=page.page_index,physical=u-t,inference=v-u,validation=clock()-v,prompt=r["prompt_eval_count"],
                completion=r["eval_count"],raw=r["message"]["content"],proposed=len(claims),matched=accepted,assertions=candidates))
            save("proposals",data)
            print(i,len(claims),len(accepted),flush=True)
if __name__=="__main__":main()
