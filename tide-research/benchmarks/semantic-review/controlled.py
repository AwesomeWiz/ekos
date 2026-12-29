"""Single-source synthetic connector smoke test. No online sync, grants or release."""
from dataclasses import replace
import re,json,hashlib
from extract import pilot,clock,save
import native
from connectors.github.connector import GitHubConnector
from knowledge.source_identity import SourceIdentity,projection_id,storage_id
from knowledge.normalizers import normalize_github_data
from intelligence.knowledge_execution import Trace

def fixture():
    commits=[]
    for n,title in enumerate(("Router","Worker","Queue"),1):
        msg=f"{title}\nLatency: {5*n} ms"
        if n<3:
            msg+=f"\nDepends-on: {n+1:040x}"
        commits.append(dict(sha=f"{n:040x}",author=dict(login="writer",id=1),
            committer=dict(login="builder",id=2),commit=dict(message=msg,
            author=dict(date=f"2026-01-0{n}T01:00:00Z"),committer=dict(date=f"2026-01-0{n}T02:00:00Z"))))
    return dict(repository=dict(id=17,name="sample",full_name="demo/sample",owner=dict(login="demo"),
                                default_branch="main"),commits=commits)

def catalog(raw,physical):
    t=clock()
    data=GitHubConnector.transform_data(None,raw)
    source=SourceIdentity.from_repository("local","fixture",data["repository"])
    proj=projection_id(source,data)
    graph=normalize_github_data(data,source,proj)
    u=clock()
    pages=[physical(c["message"].encode()).result.pages[0] for c in data["commits"]]
    v=clock()
    records=[]
    keys={c["sha"] for c in data["commits"]}
    if len(keys)!=len(pages) or not all(re.fullmatch("[0-9a-f]{40}",k) for k in keys):
        raise ValueError("invalid fixture identities")
    for i,(c,page) in enumerate(zip(data["commits"],pages,strict=True)):
        m=re.fullmatch(r"([A-Z][a-z]{1,30})\nLatency: ([0-9]{1,9}) (ms)(?:\nDepends-on: ([0-9a-f]{40}))?",page.text)
        if not m or page.text!=c["message"]:raise ValueError("unsupported message")
        title,value,unit,edge=m.groups()
        meta={k:c[k] for k in ("author","committer","authored_at","committed_at","sha","author_id","committer_id")}
        meta.update(value=int(value),unit=unit,origin=f"/commits/{i}",span=list(m.span(2)),
                    digest=hashlib.sha256(page.text.encode()).hexdigest())
        if edge:
            if edge not in keys or edge==c["sha"]:raise ValueError("invalid reference")
            meta["depends_on"]=[source.resource("commit",edge)]
        key=source.resource("commit",c["sha"])
        records.append(native.Record(storage_id(proj,key),key,proj,source.source_instance,
                                     source.alias,"commit",title,page.text,meta))
    w=clock()
    items=tuple(native.Item.capture(r,native.auth,"fixture-p","fixture-g") for r in records)
    return items,dict(connector_graph=u-t,physical=v-u,validation=w-v,capture=clock()-w,
                      nodes=len(graph["entities"]),edges=len(graph["relationships"]))

def main():
    raw=fixture()
    with pilot() as read:
        items,cost=catalog(raw,read)
        records=[i.restore() for i in items]
        for i,r in enumerate(records):
            c=raw["commits"][i]
            d=r.metadata
            for role in ("author","committer"):
                assert d[role]==c[role]["login"] and d[role+"_id"]==c[role]["id"]
            assert d["authored_at"]==c["commit"]["author"]["date"]
            assert d["committed_at"]==c["commit"]["committer"]["date"]
            assert d["sha"]==c["sha"] and d["unit"]=="ms" and d["value"]==5*(i+1)
            assert d.get("depends_on",[])==[x.resource for x in records[i+1:i+2]]
        scope=frozenset(r.resource for r in records)
        def allow(a,s,f):
            return a==native.auth and bool(s) and s<=scope and not f
        cases=[]
        for q,k in zip(("who authored Router","who committed Router","when was Router authored",
                        "when was Router committed"),("author","committer","authored at","committed at")):
            value=("writer","builder","2026-01-01T01:00:00Z","2026-01-01T02:00:00Z")[len(cases)]
            cases.append((q,f"The recorded {k} for Router is {value}",1))
        cases.extend([
          ("sum values of Router and Worker","The recorded total for the two named values is 15 ms",2),
          ("compare values of Router and Worker","The recorded values are Router 5 ms and Worker 10 ms",2),
          ("count distinct commits Router and Worker","The recorded number of distinct named commits is 2",2),
          ("what does Router depend on","The recorded dependency path is Router → Worker",2),
          ("trace dependencies of Router","The recorded dependency path is Router → Worker → Queue",3)])
        results=[]
        for q,expected,n in cases:
            trace=Trace()
            ans=native.execute(q,items,native.auth,allow,trace=trace)
            assert ans.status=="answer" and ans.text==expected+"."+"".join(f" [S{i+1}]" for i in range(n)),(q,ans)
            assert ans.documents==tuple(r.document_id for r in records[:n]) and trace.proof
            results.append(dict(question=q,text=ans.text,documents=ans.documents,ms=trace.elapsed_ms))
        out=dict(results=results,cost=cost,records=[json.loads(i.payload) for i in items])
        save("controlled",out)
        print(cost,sum(r["ms"] for r in results))
        negative={}
        def check(name,seq=items,policy=allow,auth=native.auth,q="trace dependencies of Router"):
            a=native.execute(q,seq,auth,policy)
            assert not a.documents and not a.text and a.status!="answer"
            negative[name]=a.status
        check("missing contributor",policy=lambda a,s,f:allow(a,s,f) and records[-1].resource not in s)
        check("tenant",auth=native.AuthorizationContext(native.Principal("foreign","review"),1))
        check("lineage",seq=items[:2]+(replace(items[2],generation="other"),))
        check("incomplete",seq=items[:2])
        count=[]
        def revoke(a,s,f):
            count.append(1)
            return len(count)<3 and allow(a,s,f)
        check("withdrawn",policy=revoke)
        assert len(count)==3
        bad=fixture()
        bad["commits"][2]["commit"]["message"]="Router\nLatency: 9 ms"
        check("ambiguous",seq=catalog(bad,read)[0],q="who authored Router")
        assert negative["ambiguous"]=="clarify"
        for suffix in (" kg","\nLatency: 77 ms","\nDepends-on: "+"f"*40):
            bad=fixture()
            bad["commits"][-1]["commit"]["message"]+=suffix
            try:catalog(bad,read)
            except ValueError:negative[suffix]="rejected"
            else:raise AssertionError
        save("negative",dict(tests=negative))
        print(negative)
if __name__=="__main__":main()
