"""Controlled, bounded execution over a trusted, current, prefiltered catalog."""
from dataclasses import dataclass, field
from enum import StrEnum
import re
from time import perf_counter_ns

from intelligence.entity_conversation import Answer, Record, lexical_order, normalized, verify_field
from intelligence.knowledge import Dependencies, Item, Proof
from intelligence.knowledge_plan import Op, compile_question, choose


class Resolution(StrEnum):
    BOUND = "resolved"
    MANY = "ambiguous"
    NONE = "unavailable"
    WEAK = "insufficient"


@dataclass(frozen=True)
class Binding:
    state: Resolution
    records: tuple[Record, ...] = ()
    shortlist: tuple[str, ...] = ()


def key(r):
    return r.source_instance, r.projection, r.resource


def resolve(target, records):
    """Internal only. Similarity suggests candidates, never proves identity."""
    name, sep, repo = target.name.rpartition(" in ")
    term = normalized(name if sep else target.name)
    if not term:
        return Binding(Resolution.NONE)
    hits, weak = [], []
    tokens = set(term.split())
    for r in records:
        if r.kind != target.kind or (sep and repo.casefold() != r.repository.casefold()):
            continue
        aliases = r.metadata.get("aliases", [])
        if not isinstance(aliases, list) or len(aliases) > 32:
            raise ValueError("invalid aliases")
        if term in r.aliases() | {normalized(s) for s in aliases}:
            hits.append(r)
        else:
            overlap = len(tokens.intersection(normalized(r.title).split()))
            if overlap:
                weak.append((-overlap, r.document_id))
    if not hits:
        return Binding(Resolution.WEAK if weak else Resolution.NONE, (), tuple(k for _,k in sorted(weak)[:3]))
    if len({key(r) for r in hits}) != 1:
        return Binding(Resolution.MANY)
    # Include every observation of the resource, even under a different alias.
    group = tuple(r for r in records if key(r) == key(hits[0]))
    if any(r.kind != target.kind or r.title != hits[0].title for r in group):
        return Binding(Resolution.MANY)
    return Binding(Resolution.BOUND, group, (hits[0].document_id,))


@dataclass
class Trace:
    route: str = ""
    predicted_ms: float = 0
    elapsed_ms: float = 0
    acquisition_ms: float = 0
    bindings: list = field(default_factory=list)
    reads: list = field(default_factory=list)
    stop: str = ""
    plan: object = None
    proof: object = None


def compute(op, rows):
    if len({key(r) for r in rows}) != len(rows):
        return Answer("clarify")
    titles = [" ".join(r.title.split()) for r in rows]
    ids = tuple(r.document_id for r in rows)
    if op in (Op.EDGE, Op.TRACE):
        for a,b in zip(rows, rows[1:]):
            if key(a)[:2] != key(b)[:2] or a.metadata.get("depends_on") != [b.resource]:
                return Answer("missing")
        text = "The recorded dependency path is " + " → ".join(titles)
    elif op == Op.COUNT:
        text = f"The recorded number of distinct named commits is {len(rows)}"
    else:
        values = [r.metadata.get("value") for r in rows]
        units = [r.metadata.get("unit") for r in rows]
        if (any(type(v) is not int or abs(v) > 10**15 for v in values) or units[0] != units[1]
                or not isinstance(units[0], str) or not re.fullmatch(r"[a-zA-Z%]{1,16}", units[0])):
            return Answer("missing")
        unit = units[0]
        if op == Op.SUM:
            text = f"The recorded total for the two named values is {sum(values)} {unit}"
        else:
            text = f"The recorded values are {titles[0]} {values[0]} {unit} and {titles[1]} {values[1]} {unit}"
    return Answer("answer", text + ". " + " ".join(f"[S{i+1}]" for i in range(len(ids))), ids)


def excerpts(question, target, anchors, records, size, rank):
    name, sep, repo = target.name.rpartition(" in ")
    prefix = normalized(anchors[0].title if anchors else name if sep else target.name).split()
    docs = [r for r in records if r.kind in {"document", "readme"} and prefix
            and (not anchors or key(r)[:2] == key(anchors[0])[:2])
            and (not sep or repo.casefold() == r.repository.casefold())
            and normalized(r.title).split()[:len(prefix)] == prefix]
    if len({key(r)[:2] for r in docs}) > 1:
        return Answer("clarify")
    limit, budget = {"concise": (1,300), "standard": (2,600), "detailed": (4,1200)}[size]
    selected, seen, lines = [], set(), []
    order = rank(question, docs)
    if sorted(r.document_id for r in docs) != sorted(r.document_id for r in order):
        return Answer("unavailable")
    by_id = {r.document_id:r for r in docs}
    for candidate in order:
        r = by_id[candidate.document_id]
        text = " ".join(r.text.split())[:min(400,budget)]
        if key(r) in seen or not text:
            continue
        seen.add(key(r))
        selected.append(r.document_id)
        lines.append(f"[S{len(selected)}] “{text}”")
        budget -= len(text)
        if not budget or len(lines) >= limit:
            break
    if not selected:
        return Answer("missing")
    return Answer("extract", "## Documentation excerpts (partial)\n\n"+"\n\n".join(lines), tuple(selected))


def acquire(plan, question, records, auth, policy, trace, size, rank, checkpoint):
    op = plan.intent
    if op in (Op.STOP, Op.CLARIFY, Op.TEMPORAL):
        return Answer({Op.STOP:"missing", Op.CLARIFY:"clarify", Op.TEMPORAL:"temporal"}[op])
    groups = []
    for target in plan.targets:
        checkpoint()
        binding = resolve(target, records)
        trace.bindings.append((binding.state.value, binding.shortlist))
        if binding.state == Resolution.MANY:
            return Answer("clarify")
        if op == Op.EXTRACT:
            return excerpts(question, target, binding.records, records, size, rank)
        if not binding.records:
            return Answer("missing")
        groups.append(binding.records)
    if op == Op.LOOKUP:
        facts = []
        for target, group in zip(plan.targets, groups, strict=True):
            if any(r.metadata.get(target.attribute) is not None and
                   not isinstance(r.metadata[target.attribute], str) for r in group):
                return Answer("missing")
            fact = verify_field(group, target.attribute, auth, policy)
            if fact.status != "answer":
                return fact
            facts.append(fact)
        ids = tuple(dict.fromkeys(a.documents[0] for a in facts))
        return Answer("answer", "\n\n".join(f"{a.text} [S{ids.index(a.documents[0])+1}]" for a in facts), ids)
    if any(len(group) != 1 for group in groups):
        return Answer("conflict")
    rows = [group[0] for group in groups]
    if op in (Op.EDGE, Op.TRACE):
        for _ in range(1 if op == Op.EDGE else 2):
            checkpoint()
            last = rows[-1]
            edges = last.metadata.get("depends_on")
            if not isinstance(edges, list) or len(edges) != 1:
                return Answer("missing")
            matches = [r for r in records if key(r) == (*key(last)[:2], edges[0])]
            if len(matches) != 1:
                return Answer("missing")
            rows.extend(matches)
    return compute(op, rows)


def execute(question, items, auth, policy, *, previous=None, size="standard", semantic=None,
            observed=None, eager=False, trace=None):
    """Trusted caller checks complete snapshot equality inside policy on every call."""
    trace = trace if trace is not None else Trace()
    start = perf_counter_ns()
    try:
        plan = compile_question(question, auth, previous)
        plan.validate(auth)
        trace.plan = plan
        if plan.intent in (Op.TABLE, Op.PAGE, Op.DIAGRAM):
            return Answer("unavailable")  # Requires a current native snapshot.
        if len(items) > plan.budget or sum(len(i.payload) for i in items) > 2_000_000:
            return Answer("unavailable")
        if not items or any(i.authority != auth for i in items):
            return Answer("missing")
        scope = frozenset(i.source.resource_id for i in items)
        def checkpoint():
            if policy(auth, scope, frozenset()) is not True:
                raise PermissionError
            if perf_counter_ns()-start > plan.deadline_ms*1_000_000:
                raise TimeoutError
        checkpoint()
        catalog = {i.locator:i for i in items}
        if len(catalog) != len(items):
            return Answer("unavailable")
        records = tuple(i.restore() for i in items)
        snapshots = {}
        for item in items:
            version = (item.projection, item.publication, item.generation)
            if snapshots.setdefault(item.source.source_id, version) != version:
                return Answer("unavailable")
        strategy = choose(plan, len(records), semantic is not None, observed)
        trace.route, trace.predicted_ms = strategy.route, strategy.latency_ms
        rank = semantic if strategy.route == "semantic" else lexical_order
        if eager:
            trace.reads.extend(r.document_id for r in lexical_order(question, records))
        result = acquire(plan, question, records, auth, policy, trace, size, rank, checkpoint)
        trace.acquisition_ms = (perf_counter_ns()-start)/1e6
        checkpoint()
        if result.documents:
            trace.reads = list(dict.fromkeys(trace.reads + list(result.documents)))
            graph = Dependencies(auth, catalog, {"$answer": Proof(plan.intent.value, (result.documents,))})
            trace.proof = graph
            def verify(_, operator, contributors):
                rows = [item.restore() for item in contributors]
                if plan.intent == Op.EXTRACT:
                    lines = result.text.split("\n\n")[1:]
                    return len(lines) == len(rows) and all(
                        line.startswith(f"[S{i}] “") and line.endswith("”")
                        and " ".join(r.text.split()).startswith(line.split("“",1)[1][:-1])
                        for i,(line,r) in enumerate(zip(lines,rows),1))
                if plan.intent == Op.LOOKUP:
                    # R5 checked typed claims. Every cited value must match its source again.
                    lines = result.text.split("\n\n")
                    if len(lines) != len(plan.targets):
                        return False
                    for target,line in zip(plan.targets, lines):
                        group = resolve(target, records).records
                        if not any(r in group and r.metadata.get(target.attribute) and
                                   line == f"The recorded {target.attribute.replace('_',' ')} for {' '.join(r.title.split())} is {' '.join(r.metadata[target.attribute].split())}. [S{i}]"
                                   for i,r in enumerate(rows,1)):
                            return False
                    return True
                return compute(plan.intent, rows) == result
            live = graph.witnesses(catalog, lambda item: item.authority == auth, verify)
            if live.get("$answer") != result.documents:
                return Answer("unavailable")
        checkpoint()
        trace.stop = result.status
        return result
    except PermissionError:
        trace.stop = "withdrawn"
        return Answer("missing")
    except TimeoutError:
        trace.stop = "deadline"
        return Answer("unavailable")
    except (TypeError, AttributeError, ValueError, KeyError, RuntimeError, OSError, IndexError):
        trace.stop = "invalid"
        return Answer("unavailable")
    finally:
        trace.elapsed_ms = (perf_counter_ns()-start)/1e6
