"""Scripted plans and local adapters for the four end-to-end demonstrations."""

from dataclasses import dataclass, replace
from decimal import Decimal

from adaptive_planner.contracts import (
    AnswerKind, Batch, Capability as RetrievalCapability, Cost, Estimate, Evidence, Intent, Modality, Need, Route,
)
from adaptive_planner.planner import Planner, Registry as RetrievalRegistry
from adaptive_planner.simulation import POLICY, cases as r2_cases, registry as fresh_registry
from adaptive_planner.synthetic import ScriptedStrategy
from agent_runtime.contracts import (
    Argument, Capability, Condition, Descriptor, EvidenceBatch, Failure, Kind, Limits, Plan, Ref, Step, StepState,
    Task, ToolId, ToolResult, Usage,
)
from agent_runtime.planning import Registered, Registry
from agent_runtime.tools import Retrieval, Verify
from benchmarks.evidence_support.fixtures_v1 import cases_v1
from multimodal_reasoning.contracts import (
    Artifact, Calculate, Cells, Claim, Column, ColumnKind, Kind as EvidenceKind, Requirement, Request, Row, Table,
    TableOp, Trust,
)
from multimodal_reasoning.pipeline import Engine
from multimodal_reasoning.report import Chart, Point, Report, ReportTable, Section, validate_report
from tide.model import SourceReference, TimeBasis

READ = ToolId("retrieve")
VERIFY_ONE = ToolId("verify_one")
VERIFY_TWO = ToolId("verify_two")
FRESH = ToolId("fresh")
METRICS = ToolId("metrics")
REPORT = ToolId("report")
LIMITS = Limits(Usage(180, 8, 0, 0, 0, 100, 96_000, 120_000), wall_ms=4000, plans=1)
_RETRIEVAL_RESERVE = Usage(cpu_ms=25, retrievals=1, evidence_items=16, evidence_bytes=8000)
_VERIFY_RESERVE = Usage(context_bytes=12000)


@dataclass(frozen=True)
class Demo:
    task: Task
    registry: Registry
    plan: Plan
    policy: object


def arg(name, literals):
    return Argument(name, Kind.KEY, frozenset(literals))


def descriptor(
    tool, inputs, output, scope, *, capability=Capability.READ, reservation=Usage(), modalities=frozenset(), **options,
):
    return Descriptor(tool, inputs, output, capability, frozenset({capability.value}), frozenset({capability.value}),
                      scope, modalities, reservation, options.pop("timeout_ms", 500), **options)


def step(name, tool, *pairs, requires=(), condition=None):
    return Step(name, tool, tuple(pairs), requires, condition)


def _bound_read(case, key, items):
    chosen = tuple(replace(item, base=replace(item.base, value=item.base.value or "Authorized structured segment",
                                              strategy_id="fixture_read")) for item in items)
    needs = frozenset(item.base.need for item in chosen)
    query = replace(case.request.query, query_id=key, needs=needs, capabilities=frozenset({Route.LEXICAL}))
    capability = RetrievalCapability("fixture_read", Route.LEXICAL, frozenset({query.intent}),
                                     frozenset(need.modality for need in needs), frozenset({query.reasoning}))
    strategy = ScriptedStrategy(capability, Estimate(Cost(4, 5), 800),
                                lambda q, targets, attempt: Batch(tuple(item.base for item in chosen if item.base.need in targets)))
    return query, Planner(RetrievalRegistry([strategy]), case.policy), {item.base.evidence_id: item for item in chosen}


def investigation(name):
    cases = {case.case_id: case for case in cases_v1()}
    if name in {"knowledge", "replan"}:
        case = cases["two-lanes"]
        bindings = {"first": _bound_read(case, "first", case.evidence[:1]),
                    "second": _bound_read(case, "second", case.evidence[-1:])}
        part = step("precheck", VERIFY_ONE, ("key", "case"), ("first", Ref("primary")), requires=("primary",))
        primary = step("primary", READ, ("key", "first"))
        if name == "replan":
            steps, final = (primary, part), "precheck"
        else:
            follow = step("follow", READ, ("key", "second"), condition=Condition("precheck", StepState.PARTIAL))
            finish = step("answer", VERIFY_TWO, ("key", "case"), ("first", Ref("primary")), ("second", Ref("follow")),
                          requires=("primary", "follow"))
            steps, final = (primary, part, follow, finish), "answer"
    elif name == "dependency":
        case = cases["dependency-path"]
        bindings = {"edges": _bound_read(case, "edges", case.evidence)}
        steps, final = (step("links", READ, ("key", "edges")),
                        step("answer", VERIFY_ONE, ("key", "case"), ("first", Ref("links")), requires=("links",))), "answer"
    elif name == "conflict":
        case = cases["rollback-order"]
        bindings = {item.base.evidence_id: _bound_read(case, item.base.evidence_id, (item,)) for item in case.evidence}
        steps = (
            step("memo", READ, ("key", "memo")), step("runbook", READ, ("key", "runbook")),
            step("answer", VERIFY_TWO, ("key", "case"), ("first", Ref("memo")), ("second", Ref("runbook")),
                 requires=("memo", "runbook")),
        )
        final = "answer"
    else:
        raise ValueError("Unknown demo.")
    query = case.request.query
    modalities = frozenset(need.modality for need in query.needs)
    coordinator = Verify({"case": case.request}, Engine(case.policy))
    capabilities = frozenset({"read", "verify"})
    tools = Registry((
        Registered(descriptor(READ, (arg("key", bindings),), Kind.EVIDENCE, query.scope,
                              modalities=modalities, reservation=_RETRIEVAL_RESERVE), Retrieval(bindings)),
        Registered(descriptor(VERIFY_ONE, (arg("key", ("case",)), Argument("first", Kind.EVIDENCE)), Kind.VERIFIED,
                              query.scope, capability=Capability.VERIFY, reservation=_VERIFY_RESERVE), coordinator),
        Registered(descriptor(VERIFY_TWO, (arg("key", ("case",)), Argument("first", Kind.EVIDENCE),
                                           Argument("second", Kind.EVIDENCE)), Kind.VERIFIED,
                              query.scope, capability=Capability.VERIFY, reservation=_VERIFY_RESERVE), coordinator),
    ))
    task = Task(name, "research-agent", query.authorization, query.scope, capabilities, capabilities, modalities,
                replace(LIMITS, plans=2) if name == "replan" else LIMITS, query.question, query.point)
    return Demo(task, tools, Plan(steps, final), case.policy)


def replan():
    return Plan((
        step("secondary", READ, ("key", "second")),
        step("finish", VERIFY_TWO, ("key", "case"), ("first", Ref("primary")), ("second", Ref("secondary")),
             requires=("primary", "secondary")),
    ), "finish")


def project(exact_only=False):
    queries = {case.query.query_id: case.query for case in r2_cases()}
    count = queries["issue_count"]
    owners = queries["ownership"]
    exact = Retrieval({key: (query, Planner(fresh_registry(), POLICY), {})
                       for key, query in (("count", count), ("owners", owners))})
    need = Need("project_metrics", Modality.TABLE)
    req = Request(replace(count, answer=AnswerKind.EVIDENCE, exact=None, needs=frozenset({need}),
                          question="Report the open priority issue count and the distinct owner count.",
                          intent=Intent.TABLE),
                  (Requirement(need, frozenset({EvidenceKind.TABLE})),),
                  (Claim("issue-count", frozenset({need}), Calculate(TableOp.LOOKUP, "issues")),
                   Claim("owner-count", frozenset({need}), Calculate(TableOp.LOOKUP, "owners"))))
    coordinator = Verify({"project": req}, Engine(POLICY))

    def metrics(context, args):
        issued, owned = args["issues"].exact, args["owners"].exact
        if issued.query != count.exact.query or owned.query != owners.exact.query:
            return ToolResult(failure=Failure.RESPONSE, used=Usage())
        issue_atoms = tuple(w for row in issued.evidence for w in row.witnesses)
        owner_atoms = tuple(w for row in owned.rows for w in row.witnesses)
        roots = tuple(dict.fromkeys(s for w in issue_atoms + owner_atoms for s in (w.source, *w.additional_sources)))
        derived = SourceReference("fixture-project-calculation", "v1", "docs")
        payload = Table("fixture-derived-metrics", (Column("issues", ColumnKind.NUMBER, "count"),
                        Column("owners", ColumnKind.NUMBER, "count")),
                        (Row("project", 2, (Decimal(issued.visible_count), Decimal(len(owned.rows)))),), complete=True)
        artifact = Artifact(Evidence("project-rows", need, "Derived authorized counts", derived, "fixture:2", "metrics",
                                     context.task.authority, count.point, frozenset(w.fact for w in issue_atoms + owner_atoms)),
                            EvidenceKind.TABLE, Cells(payload.sheet), payload, trust=Trust.NATIVE,
                            extraction_method="deterministic_exact_projection", derivative=derived, roots=roots,
                            time_basis=TimeBasis.EFFECTIVE)
        return ToolResult(EvidenceBatch((artifact,)), Usage())

    def report(context, args):
        result = args["verified"]
        issue = next((finding for finding in result.findings if finding.claim_id == "issue-count"), None)
        if issue is None or issue.value is None:
            return ToolResult(failure=Failure.INSUFFICIENT, used=Usage())
        draft = Report(
            "Fixture project status", (Section("Verified counts", ("issue-count", "owner-count")),),
            (ReportTable(("Open priority issues", "Owners"), (("issue-count", "owner-count"),)),),
            (Chart("bar", "count", (Point("Open priority", "issue-count", issue.value),)),),
        )
        return ToolResult(validate_report(draft, result), Usage())

    scope = count.scope
    capabilities = frozenset({"read", "verify", "report"})
    tools = Registry((
        Registered(descriptor(FRESH, (arg("key", ("count", "owners")),), Kind.EXACT, scope,
                              reservation=_RETRIEVAL_RESERVE), exact),
        Registered(descriptor(METRICS, (Argument("issues", Kind.EXACT), Argument("owners", Kind.EXACT)), Kind.EVIDENCE,
                              scope, modalities=frozenset({Modality.TABLE}), reservation=Usage(
                                  evidence_items=4, evidence_bytes=8000,
                              )), metrics),
        Registered(descriptor(VERIFY_ONE, (arg("key", ("project",)), Argument("first", Kind.EVIDENCE)), Kind.VERIFIED,
                              scope, capability=Capability.VERIFY, reservation=_VERIFY_RESERVE), coordinator),
        Registered(descriptor(REPORT, (Argument("verified", Kind.VERIFIED),), Kind.REPORT,
                              scope, capability=Capability.REPORT), report),
    ))
    task = Task("exact" if exact_only else "project", "research-agent", count.authorization, scope, capabilities, capabilities,
                frozenset({Modality.TABLE}), LIMITS, question=req.query.question, point=count.point,
                exact_query=count if exact_only else None)
    head = (step("issues", FRESH, ("key", "count")),)
    if exact_only:
        return Demo(task, tools, Plan(head, "issues"), POLICY)
    steps = head + (
        step("owners", FRESH, ("key", "owners")),
        step("numbers", METRICS, ("issues", Ref("issues")), ("owners", Ref("owners")), requires=("issues", "owners")),
        step("validate", VERIFY_ONE, ("key", "project"), ("first", Ref("numbers")), requires=("numbers",)),
        step("report", REPORT, ("verified", Ref("validate")), requires=("validate",)),
    )
    return Demo(task, tools, Plan(steps, "report"), POLICY)
