"""Bounded composition of V3 plans on one preauthorized snapshot."""
from dataclasses import dataclass
import json
import re
from time import monotonic

from intelligence.knowledge_plan import Op, compile_question, choose
from intelligence.knowledge_execution import execute
from intelligence.knowledge import Kind
from intelligence.physical_evidence import calculate, structure


@dataclass(frozen=True)
class NativeAnswer:
    text: str
    locators: tuple[str,...]
    operations: tuple[str,...]


def page_items(bound, title, page, kind):
    rows = [i for i in bound.items if i.subject.casefold()==title and i.resource_type==kind
            and json.loads(i.payload)["evidence"]["page"]==page]
    if len({(i.subject,i.source.source_id,i.source.version) for i in rows})!=1:
        raise ValueError("missing or ambiguous document")
    return rows


def native_turn(bound, question, geometry=(), *, previous=None, detail="standard"):
    deadline = monotonic()+2
    bound.check()
    if len(question)>2000 or len(bound.items)>4096 or sum(len(x.payload) for x in bound.items)>4_000_000:
        raise ValueError("turn budget")
    clauses = question.split(" + ")
    if len(clauses)>3:
        raise ValueError("too many operations")
    auth = bound.observation.context
    refs, paragraphs, routes = [], [], []
    def cite(loc):
        if loc not in refs:
            refs.append(loc)
        if len(refs)>32:
            raise ValueError("citation budget")
        return f"[S{refs.index(loc)+1}]"
    for clause in clauses:
        bound.check()
        plan = compile_question(clause,auth,previous)
        plan.validate(auth)
        routes.append(choose(plan,len(bound.items)).route)
        if plan.intent==Op.TABLE:
            match = re.fullmatch(r"(percentage change|\w+) (.+?) in (.+) page (\d+) table (\d+)(?: row (\d+))?",
                                 plan.targets[0].name)
            if not match:
                raise ValueError("invalid table request")
            op,column,doc,page,table,row = match.groups()
            calc = calculate(bound,op,doc,int(page),int(table)-1,column,row=int(row) if row else None)
            citations = " ".join(cite(k) for k in calc.evidence)
            paragraphs.append(f"The recorded {op} for {column} is {calc.display()}. {citations}")
        elif plan.intent in (Op.PAGE,Op.DIAGRAM):
            prefix = "read " if plan.intent==Op.PAGE else "connections in "
            doc,number = plan.targets[0].name[len(prefix):].rsplit(" page ",1)
            page = int(number)
            sheet, = page_items(bound,doc,page,"page")
            if plan.intent==Op.PAGE:
                records = page_items(bound,doc,page,"text_block")
                for item in records[:{"concise":1,"standard":2,"detailed":4}[detail]]:
                    text = " ".join(json.loads(item.payload)["evidence"]["content"]["text"].split())[:400]
                    paragraphs.append(f"{cite(item.locator)} “{text}”")
            else:
                rev = json.loads(sheet.payload)["revision"]["revision_id"]
                geo, = (g for g in geometry if g.revision_id==rev)
                diagram = structure(bound,geo,page)
                if diagram.uncertain or not diagram.connections:
                    raise ValueError("unverified connection")
                for edge in diagram.connections:
                    ids = set(edge.contributors)
                    paths = {p.group for p in geo.primitives if p.id in ids}
                    paths.update(t.v1_path for t in geo.text if t.id in ids)
                    locs = [i.locator for i in bound.items if i.provenance==sheet.provenance
                            and tuple(json.loads(i.payload)["evidence"]["path"]) in paths]
                    if len(locs)!=len(paths):
                        raise ValueError("missing provenance")
                    links = " ".join(cite(k) for k in locs)
                    labels = (" ".join(s.split()) for s in (edge.start,edge.end))
                    arrow = {"both":" ↔ ","forward":" → ","undirected":" — "}[edge.direction]
                    paragraphs.append(f"The recorded geometric connection is {arrow.join(labels)}. {links}")
        else:
            metadata = tuple(i for i in bound.items if i.kind==Kind.METADATA)
            if len(metadata)>256 and plan.intent==Op.LOOKUP:
                from intelligence.eligible_snapshot import EligibleIndex
                index = EligibleIndex(tuple(i.restore() for i in metadata),bound.current,len(metadata))
                selected = set()
                for target in plan.targets:
                    binding,_ = index.lookup(target)
                    if not binding.records:
                        raise ValueError("unresolved entity")
                    selected.update(r.document_id for r in binding.records)
                metadata = tuple(i for i in metadata if i.locator in selected)
            allowed = {i.source.resource_id for i in metadata}
            def policy(context, scope, facts):
                bound.check()
                return context==auth and scope<=allowed and not facts
            result = execute(clause,metadata,auth,policy,previous=previous,size=detail)
            if result.status not in ("answer","extract"):
                raise ValueError(result.status)
            if refs and result.documents:
                # Renumber only server-generated citation positions.
                raise ValueError("put repository question first")
            refs.extend(result.documents)
            paragraphs.append(result.text)
        bound.check()
        if monotonic()>deadline:
            raise TimeoutError
    return NativeAnswer("\n\n".join(paragraphs),tuple(refs),tuple(routes))
