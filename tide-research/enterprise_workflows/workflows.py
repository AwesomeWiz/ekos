"""Secondary workflow templates and verified output formatting."""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from adaptive_planner.contracts import Evidence, Modality, Need
from agent_runtime.contracts import (
    Argument, Condition, EvidenceBatch, Failure, Kind, Plan, Step, StepState, ToolId, ToolResult, Usage,
)
from agent_runtime.planning import Registry as Tools
from multimodal_reasoning.contracts import (
    Artifact, Calculate, Cells, Claim, Column, ColumnKind, Finding, Kind as ArtifactKind, Quantity, Requirement, Response,
    Row, Table, TableOp, Trust,
)
from multimodal_reasoning.report import Chart, Point, Report, ReportTable, Section, ValidatedReport, validate_report
from tide.evaluator import ExactResult
from tide.issue_evaluator import IssueCountResult, IssueListResult, IssueResolverResult
from tide.model import SourceReference, TimeBasis

from .impact import ImpactInputs, prepare as impact
from .registry import Definition, Prepared, Registry, Workflow, WorkflowId
from .tools import DocumentBatch, EvidenceQuestions, ExactRead, documents, fresh, reason, step, tool, verifier


DOCS = ToolId("workflow_documents")
CHECK = ToolId("workflow_precheck")
VERIFY = ToolId("workflow_verify")
FRESH = ToolId("workflow_exact")
METRICS = ToolId("project_metrics")
METRIC_NEED = Need("project-exact-metrics", Modality.TABLE)
METRIC_COLUMNS = ("open-high-priority", "owners", "attributed-resolutions")


class Acquisition(StrEnum):
    SINGLE = "single"
    FIXED = "fixed"
    CONDITIONAL = "conditional"


@dataclass(frozen=True, slots=True)
class InvestigationInputs:
    batches: tuple[DocumentBatch, ...]
    questions: EvidenceQuestions
    exact_reads: tuple[ExactRead, ...] = ()
    required_batches: frozenset[str] = frozenset()
    acquisition: Acquisition = Acquisition.CONDITIONAL


@dataclass(frozen=True, slots=True)
class ProjectInputs:
    batches: tuple[DocumentBatch, ...]
    questions: EvidenceQuestions
    exact_reads: tuple[ExactRead, ...]
    report_source: SourceReference = field(repr=False)


def investigate(task, inputs: InvestigationInputs, policy):
    if not inputs.batches or not inputs.required_batches <= {batch.key for batch in inputs.batches}:
        raise ValueError("Invalid required document batches.")
    baseline_keys = inputs.required_batches | {inputs.batches[0].key}
    initial = tuple(batch for batch in inputs.batches if batch.key in baseline_keys)
    followups = tuple(batch for batch in inputs.batches if batch.key not in baseline_keys)
    if inputs.acquisition is Acquisition.SINGLE:
        initial = (DocumentBatch("initial", tuple(item for batch in initial for item in batch.items)),)
        followups = ()

    def check(context, _):
        return reason(context, policy, inputs.questions, partial=True)

    def verify(context, _):
        return reason(context, policy, inputs.questions, partial=task.allow_partial)

    tools = [documents(task, initial + followups, policy, DOCS), verifier(task, VERIFY, verify)]
    steps = [step(f"initial-{i}", DOCS, key=batch.key) for i, batch in enumerate(initial)]
    required = [entry.step_id for entry in steps]
    guard = None
    if followups and inputs.acquisition is Acquisition.CONDITIONAL:
        tools.append(verifier(task, CHECK, check))
        steps.append(Step("precheck", CHECK, (), tuple(required)))
        guard = Condition("precheck", StepState.PARTIAL)
    steps.extend(step(f"followup-{i}", DOCS, key=batch.key, condition=guard) for i, batch in enumerate(followups))
    if inputs.exact_reads:
        tools.append(fresh(task, inputs.exact_reads, policy, FRESH))
        exact = [step(f"exact-{i}", FRESH, key=read.key) for i, read in enumerate(inputs.exact_reads)]
        steps.extend(exact)
        required.extend(entry.step_id for entry in exact)
    steps.append(Step("verify", VERIFY, (), tuple(required)))
    return Prepared(Tools(tuple(tools)), Plan(tuple(steps), "verify"))


def _project_table(task, source, owners, listed, counted, resolutions):
    if (not isinstance(owners, ExactResult) or not isinstance(listed, IssueListResult)
            or not isinstance(counted, IssueCountResult) or not isinstance(resolutions, IssueResolverResult)):
        return ToolResult(failure=Failure.RESPONSE, used=Usage())
    if (listed.rows != counted.evidence or counted.visible_count != len(listed.rows)
            or (listed.query.project_id, listed.point, listed.snapshot_id, listed.mapping) != (
                counted.query.project_id, counted.point, counted.snapshot_id, counted.mapping,
            )):
        return ToolResult(failure=Failure.SNAPSHOT, used=Usage())
    atoms = tuple(atom for row in (*owners.rows, *listed.rows) for atom in row.witnesses) + tuple(
        atom for row in resolutions.rows for proof in row.witnesses for atom in proof
    )
    roots = tuple(dict.fromkeys(s for atom in atoms for s in (atom.source, *atom.additional_sources)))
    # Empty exact sets still depend on the trusted report projection's pinned source.
    roots = roots or (source,)
    table = Table("project-exact-figures", tuple(Column(key, ColumnKind.NUMBER, "count") for key in METRIC_COLUMNS),
                  (Row("certified-result", 1, (Decimal(counted.visible_count), Decimal(len(owners.rows)),
                                             Decimal(len(resolutions.rows)))),), complete=True)
    base = Evidence("exact-project-projection", METRIC_NEED, "Deterministic exact projection", source, "row:1",
                    "enterprise_project", task.authority, task.point, frozenset(atom.fact for atom in atoms))
    return ToolResult(EvidenceBatch((Artifact(
        base, ArtifactKind.TABLE, Cells(table.sheet), table, trust=Trust.NATIVE, derivative=source, roots=roots,
        extraction_method="exact_result_projection", time_basis=TimeBasis.EFFECTIVE,
    ),)), Usage())


def project(task, inputs: ProjectInputs, policy):
    names = ("owners", "list", "count", "resolvers")
    if {read.key for read in inputs.exact_reads} != set(names):
        raise ValueError("Project reports require the four exact query bindings.")

    def metrics(context, args):
        return _project_table(context.task, inputs.report_source, *(args[name].exact for name in names))

    def verify(context, _):
        questions = EvidenceQuestions(
            inputs.questions.requirements + (Requirement(METRIC_NEED, frozenset({ArtifactKind.TABLE})),),
            inputs.questions.claims + tuple(Claim(key, frozenset({METRIC_NEED}), Calculate(TableOp.LOOKUP, key))
                                           for key in METRIC_COLUMNS),
        )
        return reason(context, policy, questions, partial=task.allow_partial)

    tools = [fresh(task, inputs.exact_reads, policy, FRESH),
             tool(task, METRICS, tuple(Argument(name, Kind.EXACT) for name in names), Kind.EVIDENCE, metrics,
                  modalities=frozenset({Modality.TABLE}), reservation=Usage(evidence_items=1, evidence_bytes=8000)),
             verifier(task, VERIFY, verify)]
    steps = [step(f"read-{name}", FRESH, key=name) for name in names]
    if inputs.batches:
        tools.append(documents(task, inputs.batches, policy, DOCS))
        steps.extend(step(f"document-{i}", DOCS, key=batch.key) for i, batch in enumerate(inputs.batches))
    steps.extend((step("metrics", METRICS, refs=tuple((name, f"read-{name}") for name in names)),
                  Step("verify", VERIFY, (), ())))
    return Prepared(Tools(tuple(tools)), Plan(tuple(steps), "verify"))


_CAPABILITIES = frozenset({"read", "verify"})
WORKFLOWS = Registry(tuple(
    Definition(WorkflowId(kind), shape, _CAPABILITIES, _CAPABILITIES, evidence, True, completion, compile)
    for kind, shape, evidence, completion, compile in (
        (Workflow.IMPACT, ImpactInputs, ("authorized graph snapshot", "coverage and relationship proofs"),
         "Verify paths, scoped closure and required enrichment.", impact),
        (Workflow.INCIDENT, InvestigationInputs, ("incident observations", "explanation evidence"),
         "Verify incident observations and each requested explanation.", investigate),
        (Workflow.RESEARCH, InvestigationInputs, ("subquestion sources", "lineage and counterevidence"),
         "Verify each requested claim and its source coverage.", investigate),
        (Workflow.PROJECT, ProjectInputs, ("exact membership, ownership and resolution witnesses",),
         "Reconcile exact membership and verify the report's required findings.", project),
    )
))


class AdvisoryAction(StrEnum):
    REVIEW_CONTRADICTIONS = "review_contradictions"
    GATHER_MISSING_EVIDENCE = "gather_missing_evidence"


@dataclass(frozen=True, slots=True)
class Advisory:
    action: AdvisoryAction
    claims: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkflowSummary:
    executive_summary: str | None = field(repr=False)
    report: ValidatedReport | None = field(repr=False)
    contradictions: tuple[Finding, ...] = field(repr=False)
    unanswered: tuple[str, ...]
    advisories: tuple[Advisory, ...] = ()


def summarize(result, workflow: Workflow) -> WorkflowSummary:
    """Format only the response and findings admitted by R6."""
    response = result.value
    if not isinstance(response, Response):
        return WorkflowSummary(None, None, (), ())
    supported = tuple(f for f in response.findings if f.value is not None and f.support)
    contradictions = tuple(f for f in response.findings if f.contradictions)
    conflicts = tuple(f.claim_id for f in contradictions)
    missing = tuple(key for key in response.unanswered if key not in conflicts)
    advisories = tuple(Advisory(action, claims) for action, claims in (
        (AdvisoryAction.REVIEW_CONTRADICTIONS, conflicts), (AdvisoryAction.GATHER_MISSING_EVIDENCE, missing),
    ) if claims)
    if not supported:
        return WorkflowSummary(None, None, contradictions, response.unanswered, advisories)
    report = None
    if workflow in {Workflow.INCIDENT, Workflow.PROJECT, Workflow.RESEARCH}:
        keys = tuple(f.claim_id for f in supported)
        metrics = tuple(f for f in supported if f.claim_id in METRIC_COLUMNS and isinstance(f.value, Quantity))
        charts = (Chart("bar", "count", tuple(Point(f.claim_id, f.claim_id, f.value) for f in metrics)),) if metrics else ()
        table = ReportTable(("Verified finding",), tuple((key,) for key in keys))
        draft = Report(workflow.value.replace("_", " ").capitalize(), (Section("Verified findings", keys),),
                       (table,), charts, response.unanswered)
        report = validate_report(draft, response)
    return WorkflowSummary(response.answer, report, contradictions, response.unanswered, advisories)
