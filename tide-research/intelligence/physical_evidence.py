"""Optional pinned document-evidence-v1 adapter. No parser or blob delivery."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
import json
import re

from intelligence.eligible_snapshot import require_chain
from intelligence.knowledge import Item, Kind, canonical
from tide.model import SourceReference


def reference(view):
    return SourceReference(view.document.source_instance,view.revision_id+"/"+view.extraction_id,
                           view.authorization.derivative_resource)


def project(views, obs):
    """Caller supplies native authorized reads and a separately issued complete chain."""
    result = []
    for v in views:
        e = v.item
        if (v.document.tenant!=obs.context.principal.tenant or v.extraction_status.value!="complete"
                or v.interface_version!="document-evidence-v1" or v.revision_state.value!="current"):
            raise PermissionError
        src = reference(v)
        parent = SourceReference(src.source_id,v.revision_id,v.authorization.parent_resource)
        if parent not in require_chain(obs,(src,)):
            raise PermissionError
        kind = {"table_cell":Kind.CELL,"text_block":Kind.TEXT}.get(e.kind.value,Kind.REGION)
        payload = v.to_json()
        if e.kind.value=="table":
            # Never carry neighboring cell contents in the table descriptor.
            payload["evidence"]["content"] = {k:e.content[k] for k in ("row_count","column_count")}
        result.append(Item(src,obs.projection,obs.publication,obs.context,obs.generation,e.locator,
                           e.kind.value,v.extraction_id,kind,canonical(payload),v.document.document_id,
                           contributors=(e.parent,) if e.parent else ()))
    return tuple(result)


@dataclass(frozen=True)
class Calculation:
    operation: str
    value: Fraction
    unit: str
    evidence: tuple[str,...]

    def display(self):
        v = self.value
        with localcontext() as ctx:
            ctx.prec = 80
            number = Decimal(v.numerator)/Decimal(v.denominator)
            text = format(number,"f") if Fraction(number)==v else str(v)
        return f"{text} {self.unit}".strip()


def cells(snapshot, document, page, table, column, *, row=None, where=None):
    snapshot.check()
    found = {}
    dimensions = None
    sources = set()
    for item in snapshot.items:
        if item.subject.casefold()!=document.casefold() or item.resource_type not in {"table","table_cell"}:
            continue
        e = json.loads(item.payload)["evidence"]
        if e["path"][:4]!=["page",page,"table",table]:
            continue
        sources.add((item.source.source_id,item.source.version,item.subject))
        content = e["content"]
        if item.resource_type=="table":
            if dimensions is not None:
                raise ValueError("ambiguous table")
            dimensions = content["row_count"],content["column_count"]
        else:
            pos = content["row"],content["column"]
            if pos in found:
                raise ValueError("duplicate cell")
            found[pos] = (content["text"].strip(),item.locator)
    if not dimensions or len(sources)!=1:
        raise ValueError("missing or ambiguous table")
    n,m = dimensions
    if not 2<=n<=256 or not 1<=m<=64 or n*m!=len(found):
        raise ValueError("incomplete table")
    headers = [found[0,c][0].casefold() for c in range(m)]
    if len(set(headers))!=m or "" in headers:
        raise ValueError("ambiguous headers")
    col = headers.index(column.casefold())
    if row is not None and not 1<=row<n:
        raise ValueError("missing row")
    values, refs = [], [found[0,col][1]]
    if where:
        field,expected = where
        selector = headers.index(field.casefold())
        refs.append(found[0,selector][1])
    for r in range(1,n):
        if row is not None and row!=r:
            continue
        if where:
            label,loc = found[r,selector]
            refs.append(loc)
            if label!=expected:
                continue
        raw,loc = found[r,col]
        if not raw:
            raise ValueError("blank")
        match = re.fullmatch(r"([+-]?\d{1,20}(?:\.\d{1,12})?)(?: ([a-zA-Z%]{1,12}))?",raw)
        if not match:
            raise ValueError("unreadable")
        values.append((Fraction(Decimal(match[1])),match[2] or ""))
        refs.append(loc)
    if not values or len({u for _,u in values})!=1:
        raise ValueError("insufficient or incompatible units")
    snapshot.check()
    return tuple(v for v,_ in values),values[0][1],tuple(dict.fromkeys(refs))


def calculate(snapshot, operation, *args, **options):
    numbers,unit,refs = cells(snapshot,*args,**options)
    if operation=="count":
        value,unit = Fraction(len(numbers)),""
    elif operation=="sum":
        value = sum(numbers)
    elif operation=="average":
        value = sum(numbers)/len(numbers)
    elif operation=="minimum":
        value = min(numbers)
    elif operation=="maximum":
        value = max(numbers)
    elif operation=="cell" and len(numbers)==1:
        value, = numbers
    elif operation in ("difference","percentage change") and len(numbers)==2:
        value = numbers[1]-numbers[0]
        if operation=="percentage change":
            if numbers[0]<=0:
                raise ValueError("undefined percentage base")
            value,unit = 100*value/numbers[0],"%"
    else:
        raise ValueError("unsupported computation")
    snapshot.check()
    return Calculation(operation,value,unit,refs)


def compare(snapshot, first, second):
    left,right = (calculate(snapshot,"sum",*args) for args in (first,second))
    if left.unit!=right.unit:
        raise ValueError("incompatible units")
    snapshot.check()
    return Calculation("difference of totals",right.value-left.value,left.unit,left.evidence+right.evidence)


def structure(snapshot, geometry, page):
    """Require explicit native primitive, text, and group membership for the whole page."""
    from intelligence.diagram_structure import reconstruct
    from copy import deepcopy
    snapshot.check()
    geometry = deepcopy(geometry)
    if (geometry.status.value!="complete" or not 1<=page<=len(geometry.pages)
            or geometry.digest not in snapshot.observation.geometry_digests):
        raise PermissionError
    native = {}
    for i in snapshot.items:
        if i.resource_type not in {"page","drawing_region","text_block"}:
            continue
        raw = json.loads(i.payload)
        if raw["revision"]["revision_id"]==geometry.revision_id:
            if raw["revision"]["sha256"]!=geometry.revision_sha256:
                raise PermissionError
            native[tuple(raw["evidence"]["path"])] = i
    sheet = native["page",page]
    primitives = [p for p in geometry.primitives if p.page==page]
    texts = [t for t in geometry.text if t.page==page]
    for part in (*primitives,*texts):
        path = part.group if hasattr(part,"group") else part.v1_path
        if path not in native:
            raise PermissionError
        src = SourceReference(sheet.source.source_id,geometry.extraction_id,part.id)
        if native[path].source not in require_chain(snapshot.observation,(src,)):
            raise PermissionError
    result = reconstruct(geometry.pages[page-1],primitives,texts)
    snapshot.check()
    return result
