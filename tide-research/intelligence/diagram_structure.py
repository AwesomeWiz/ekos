"""Only exact joins of visible, explicitly authorized fixture paths."""
from collections import defaultdict
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Connection:
    start: str
    end: str
    direction: str
    contributors: tuple[str,...]


@dataclass(frozen=True)
class Diagram:
    labels: tuple[tuple[str,str],...]
    connections: tuple[Connection,...]
    uncertain: bool


def inside(box, inner):
    return box[0]<inner[0]<=inner[2]<box[2] and box[1]<inner[1]<=inner[3]<box[3]


def touches(box, pt):
    x,y = pt
    a,b,c,d = box
    return (x in (a,c) and b<y<d) or (y in (b,d) and a<x<c)


def reconstruct(page, primitives, texts):
    """Centipoints. Interior crossings do not create endpoints."""
    if (len(primitives)+len(texts)>256 or page.rotation or page.cropbox and page.cropbox!=page.mediabox
            or page.unrepresented or any(p.page!=page.page for p in (*primitives,*texts))):
        return Diagram((),(),True)
    nodes, lines = [], []
    for p in primitives:
        if p.group[2]=="table":
            continue
        if (not p.style.stroke or p.style.fill or p.style.dash and p.style.dash[0]
                or p.bbox[0]<0 or p.bbox[1]<0 or p.bbox[2]>page.width or p.bbox[3]>page.height):
            return Diagram((),(),True)
        if p.kind=="rect":
            nodes.append(p)
        elif (not p.closed and 2<=len(p.segments)<=13 and p.segments[0].op=="m"
              and all(s.op=="l" for s in p.segments[1:])):
            points = [s.points[0] for s in p.segments]
            if len(set(points))!=len(points):
                return Diagram((),(),True)
            for ordinal,(a,b) in enumerate(zip(points,points[1:])):
                lines.append(((p.id,ordinal),a,b))
        else:
            return Diagram((),(),True)
    labels = {}
    for node in nodes:
        x,y,u,v = node.bbox
        if any(other!=node and not (other.bbox[2]<x or other.bbox[0]>u or
                                     other.bbox[3]<y or other.bbox[1]>v) for other in nodes):
            return Diagram((),(),True)
        matches = [t for t in texts if inside(node.bbox,t.bbox)]
        if len(matches)!=1 or matches[0].char_rotations!=(0,) or not matches[0].v1_path:
            return Diagram((),(),True)
        labels[node.id]=matches[0]
    names = tuple((k,t.text.strip()) for k,t in labels.items())
    if not nodes or len({s.casefold() for _,s in names if s})!=len(nodes):
        return Diagram(names,(),True)
    if len(lines)>256:
        return Diagram(names,(),True)
    adj = defaultdict(list)
    for identifier,a,b in lines:
        if a==b:
            return Diagram(names,(),True)
        adj[a].append((identifier,b))
        adj[b].append((identifier,a))
    def owner(pt):
        return next((n for n in nodes if touches(n.bbox,pt)),None)
    def head(pt, other):
        # Two symmetric open wings directed back along the final shaft.
        wings = [(k,x) for k,x in adj[pt] if x!=other]
        if not wings:
            return ()
        if len(wings)!=2 or any(len(adj[x])!=1 or owner(x) for _,x in wings):
            return None
        dx,dy = other[0]-pt[0],other[1]-pt[1]
        pairs = [((x-pt[0])*dx+(y-pt[1])*dy,(x-pt[0])*dy-(y-pt[1])*dx)
                 for _,(x,y) in wings]
        (a,b),(c,d) = pairs
        if not (0<a==c<dx*dx+dy*dy and b==-d and 0<abs(b)<a):
            return None
        return tuple(k for k,_ in wings)
    edges, used = [], set()
    for start in adj:
        left = owner(start)
        if not left:
            continue
        for first,nxt in adj[start]:
            if first in used:
                continue
            prior, pt, path = start,nxt,[first]
            while not owner(pt) and len(adj[pt])==2 and len(path)<12:
                options = [(k,x) for k,x in adj[pt] if k not in path]
                if len(options)!=1:
                    break
                k,x = options[0]
                prior,pt = pt,x
                path.append(k)
            right = owner(pt)
            if not right or right==left:
                continue
            a,b = head(start,nxt),head(pt,prior)
            if a is None or b is None:
                continue
            path.extend(a+b)
            if used.intersection(path):
                return Diagram(names,(),True)
            used.update(path)
            direction = "both" if a and b else "forward" if a or b else "undirected"
            l,r = (right,left) if a and not b else (left,right)
            refs = (l.id,r.id,labels[l.id].id,labels[r.id].id,*dict.fromkeys(k for k,_ in path))
            edges.append(Connection(labels[l.id].text.strip(),labels[r.id].text.strip(),direction,refs))
    if len(used)!=len(lines):
        return Diagram(names,(),True)
    return Diagram(names,tuple(edges),False)


@dataclass(frozen=True)
class Interpretation:
    model_digest: str
    connection: Connection
    meaning: str
    synthetic: bool


class VisionPort(Protocol):
    def __call__(self, diagram: Diagram) -> Interpretation: ...


def interpret(diagram, provider: VisionPort, digest, admitted, *, synthetic=False):
    """The trusted provider owns the locally admitted visual input. No promotion to fact."""
    if diagram.uncertain or not diagram.connections or not digest or admitted(digest) is not True:
        return None
    candidate = provider(diagram)
    if (isinstance(candidate,Interpretation) and candidate.synthetic is synthetic
            and candidate.model_digest==digest and candidate.connection in diagram.connections
            and isinstance(candidate.meaning,str) and 0<len(candidate.meaning)<=256
            and admitted(digest) is True):
        return candidate
    return None
