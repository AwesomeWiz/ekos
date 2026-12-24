"""Diagnostic-only geometry transfer. No output feeds the application."""
from collections import Counter
from pathlib import Path
import json
from benchmarks.task2.transfer import corpus,issue,DocumentStore,AUTH,structure
from intelligence.diagram_structure import inside,touches

# Post-inspection annotations for visible labelled shapes and explicit arrowheads.
LABELS={1:["Web UI","Admin UI","Service","Service","Queue","Database"],
        3:["Start","Process","Valid?","End"],5:["Internet","R1","R2","R3"]}
ARROWS={1:[("Web UI","Service"),("Admin UI","Queue"),("Service","Database"),("Service","Queue")],
        3:[("Start","Process"),("Process","Valid?"),("Valid?","End"),("Valid?","Process")],5:[]}


def candidates(snapshot,geo,n):
    # Run the complete primitive mapping and transitive contributor checks first.
    structure(snapshot,geo,n)
    page=geo.pages[n-1]
    primitives=[p for p in geo.primitives if p.page==n]
    texts=[p for p in geo.text if p.page==n]
    if (page.rotation or page.unrepresented or page.cropbox and page.cropbox!=page.mediabox
            or len(primitives)+len(texts)>256):
        raise ValueError
    nodes={}
    arrows=[]
    shafts=[]
    for p in primitives:
        ops="".join(s.op for s in p.segments)
        if ops=="mllh" and p.style.fill:
            arrows.append(tuple(s.points[0] for s in p.segments[:3]))
        elif p.closed:
            matches=[t for t in texts if inside(p.bbox,t.bbox) and t.char_rotations==(0,)]
            if len(matches)==1:
                nodes[p.bbox]=matches[0].text
        elif ops.startswith("m") and all(x=="l" for x in ops[1:]) and len(ops)>1:
            shafts.append([s.points[0] for s in p.segments])
    def owner(pt):
        hits=[box for box in nodes if touches(box,pt)]
        return nodes[hits[0]] if len(hits)==1 else None
    edges=[]
    for tip,a,b in arrows:
        dx,dy=2*tip[0]-a[0]-b[0],2*tip[1]-a[1]-b[1]
        if not dx*dx+dy*dy or dx*(b[0]-a[0])+dy*(b[1]-a[1]):
            continue
        matches=[]
        for shaft in shafts:
            for pts in (shaft,shaft[::-1]):
                x,y=tip[0]-pts[-1][0],tip[1]-pts[-1][1]
                u,v=pts[-1][0]-pts[-2][0],pts[-1][1]-pts[-2][1]
                if (x*dy==y*dx and 0<=2*(x*dx+y*dy)<=dx*dx+dy*dy and u*dy==v*dx and u*dx+v*dy>0
                        and owner(pts[0]) and owner(tip)):
                    matches.append((owner(pts[0]),owner(tip)))
        if len(matches)==1:
            edges.append(matches[0])
    snapshot.check()
    return list(nodes.values()),edges


def score(actual,expected):
    hit=sum((Counter(actual)&Counter(expected)).values())
    return dict(hits=hit,predicted=len(actual),expected=len(expected),
                precision=hit/len(actual) if actual else None,recall=hit/len(expected) if expected else None)


if __name__=="__main__":
    store=DocumentStore(":memory:")
    results=[]
    try:
        provider=issue(store,AUTH,{"vector":corpus.build("vector")})
        for n in LABELS:
            labels,arrows=candidates(provider.acquire(AUTH.principal),provider.geometry[0],n)
            results.append(dict(page=n,nodes=score(labels,LABELS[n]),directed=score(arrows,ARROWS[n]),
                                labels=labels,arrows=arrows))
    finally:
        store.close()
    print(results)
    with Path(__file__).with_name("candidates.json").open("x") as f:
        json.dump(results,f,indent=2)
