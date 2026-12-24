"""Application operators above R2. No external plans or authority fields from text."""
from dataclasses import dataclass
from enum import StrEnum
import re
from uuid import uuid4

from intelligence.entity_conversation import REFERENCE, TEMPORAL, _parse, normalized
from tide.model import AuthorizationContext


class Op(StrEnum):
    LOOKUP = "metadata"
    EXTRACT = "lexical"
    EDGE = "edge"
    TRACE = "two-hop"
    SUM = "sum"
    COMPARE = "compare"
    COUNT = "count"
    TEMPORAL = "temporal-unavailable"
    CLARIFY = "clarify"
    STOP = "abstain"
    TABLE = "table"
    PAGE = "page"
    DIAGRAM = "diagram"


@dataclass(frozen=True)
class Target:
    name: str
    kind: str
    attribute: str


@dataclass(frozen=True)
class Node:
    operation: str
    parent: int
    input_type: str
    output_type: str


def pipeline(op):
    return (Node("resolve", -1, "targets", "eligible"),
            Node(op.value, 0, "eligible", "claims"),
            Node("verify", 1, "claims", "supported"),
            Node("render", 2, "supported", "answer"))


@dataclass(frozen=True)
class Plan:
    identifier: str
    authorization: AuthorizationContext
    intent: Op
    targets: tuple[Target, ...]
    nodes: tuple[Node, ...]
    budget: int = 256
    deadline_ms: int = 2000
    version: int = 3
    release: str = "recheck-all"

    def validate(self, auth):
        if (not isinstance(auth, AuthorizationContext) or self.authorization != auth
                or not isinstance(self.intent, Op) or not self.identifier or self.version != 3
                or self.release != "recheck-all" or self.nodes != pipeline(self.intent)
                or type(self.budget) is not int or not 1 <= self.budget <= 256
                or type(self.deadline_ms) is not int or not 1 <= self.deadline_ms <= 2000):
            raise ValueError("invalid plan")
        counts = {Op.STOP: (0,), Op.TEMPORAL: (0,), Op.CLARIFY: (0,), Op.LOOKUP: (1,2,3),
                  Op.SUM: (2,), Op.COMPARE: (2,), Op.COUNT: (2,)}
        if len(self.targets) not in counts.get(self.intent, (1,)):
            raise ValueError("invalid arity")
        for t in self.targets:
            fields = {"commit": {"author","committer","authored_at","committed_at","sha"},
                      "pull_request": {"creator","state"}}
            if (not isinstance(t, Target) or not normalized(t.name) or len(t.name) > 2000
                    or (self.intent == Op.LOOKUP and t.attribute not in fields.get(t.kind, set()))
                    or (self.intent != Op.LOOKUP and (t.kind != ("document" if self.intent in
                        (Op.TABLE,Op.PAGE,Op.DIAGRAM) else "commit") or t.attribute != self.intent.value))):
                raise ValueError("invalid target")


def compile_question(question, auth, previous=None):
    def build(op, *targets):
        plan = Plan(uuid4().hex, auth, op, targets, pipeline(op))
        plan.validate(auth)
        return plan

    if len(question) > 2000 or len(previous or "") > 2000:
        return build(Op.STOP)
    q = question.strip().rstrip(" ?.!").casefold()
    if TEMPORAL.search(q) or re.search(r"\b(before|after|since|previously|yesterday|at time)\b", q):
        return build(Op.TEMPORAL)
    for op,pattern in (
        (Op.TABLE,r"(?:sum|average|minimum|maximum|count|difference|percentage change|cell) .+ in .+ page [1-9]\d{0,2} table [1-9]\d{0,2}(?: row [1-9]\d{0,2})?"),
        (Op.PAGE,r"read .+ page [1-9]\d{0,2}"),
        (Op.DIAGRAM,r"connections in .+ page [1-9]\d{0,2}"),
    ):
        if re.fullmatch(pattern,q):
            return build(op,Target(q,"document",op.value))
    prior = _parse(previous or "")
    def bind(name):
        if normalized(name) in REFERENCE:
            if not prior or normalized(prior[0]) in REFERENCE or TEMPORAL.search(previous):
                return None
            return prior[0].casefold()
        return name if normalized(name) else None

    clauses = re.split(r"\s+(?:and|;)\s+(?=who |what |when |which )", q)
    if len(clauses) > 3:
        return build(Op.CLARIFY)
    parsed = [_parse(s) for s in clauses]
    if all(parsed):
        if any(not bind(t[0]) for t in parsed):
            return build(Op.CLARIFY)
        return build(Op.LOOKUP, *(Target(bind(n), k, a) for n,k,a in parsed))
    if len(clauses) > 1:
        return build(Op.STOP)
    for op, regex in (
        (Op.SUM, r"(?:sum|total) values of (.+?) and (.+)"),
        (Op.COMPARE, r"compare values of (.+?) and (.+)"),
        (Op.COUNT, r"count distinct commits (.+?) and (.+)"),
        (Op.EDGE, r"what does (.+) depend on"),
        (Op.TRACE, r"trace dependencies of (.+)"),
        (Op.EXTRACT, r"(?:explain|describe|summarize) (.+?)(?: and its design| further| in more detail)?"),
    ):
        match = re.fullmatch(regex, q)
        if match:
            names = tuple(bind(n) for n in match.groups())
            if not all(names):
                return build(Op.CLARIFY)
            return build(op, *(Target(n, "commit", op.value) for n in names))
    return build(Op.STOP)


@dataclass(frozen=True)
class Estimate:
    route: str
    latency_ms: float
    cpu_ms: float
    bytes_read: int
    risk: float
    calls: int = 0
    tokens: int = 0

    @property
    def cost(self):
        return (self.latency_ms/2000 + self.cpu_ms/100 + self.bytes_read/1_000_000
                + self.risk + self.calls + self.tokens/2048)


def choose(plan, count, semantic=False, observed=None):
    """Only equivalent eligible document rankers compete. Risk is a heuristic."""
    options = [Estimate(plan.intent.value, 1 + count*.04, .02*count, count*128, 0)]
    if plan.intent == Op.EXTRACT and semantic:
        options = [Estimate("lexical", .2+count*.15, count*.10, count*512, .06),
                   Estimate("semantic", 12+count*.01, 4+count*.01, count*128, .08)]
    def cost(item):
        sample = (observed or {}).get(item.route)
        return item.cost if sample is None else item.cost + min(2000, max(0, sample))/2000
    return min(options, key=lambda item: (cost(item), item.route))
