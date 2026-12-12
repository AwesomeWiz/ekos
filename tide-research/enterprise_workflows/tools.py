"""Bind existing retrieval and verification to caller-selected fixture sources."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace

from adaptive_planner.contracts import (
    AnswerKind, Batch, Budget, Capability as RetrievalCapability, Cost, Estimate, Intent, Query, Reasoning, Route,
)
from adaptive_planner.planner import Planner, Registry as RetrievalRegistry
from adaptive_planner.synthetic import FreshFixture, ScriptedStrategy
from agent_runtime.contracts import Argument, Capability, Descriptor, Failure, Kind, Ref, Step, Stop, Usage
from agent_runtime.planning import Registered
from agent_runtime.tools import Retrieval, Verify
from multimodal_reasoning.contracts import MODALITY, Artifact, Claim, Request, Requirement
from multimodal_reasoning.pipeline import Engine
from tide.issue_snapshot import IssueSnapshot
from tide.model import Snapshot


READ_COST = Usage(cpu_ms=16, retrievals=1, evidence_items=20, evidence_bytes=16000)
VERIFY_COST = Usage(context_bytes=32000)


@dataclass(frozen=True, slots=True)
class DocumentBatch:
    key: str
    items: tuple[Artifact, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class ExactRead:
    key: str
    query: Query = field(repr=False)
    reader: Callable[[Query], Snapshot | IssueSnapshot] = field(repr=False)


@dataclass(frozen=True, slots=True)
class EvidenceQuestions:
    requirements: tuple[Requirement, ...] = ()
    claims: tuple[Claim, ...] = ()


def base_query(task, needs=frozenset()):
    return Query("enterprise-workflow", task.question or "Investigate the specified evidence.", Intent.CROSS_DOCUMENT,
                 AnswerKind.EVIDENCE, task.authority, task.scope, frozenset({Route.LEXICAL}),
                 Budget(Cost(16, 1000), max_steps=1, max_invocations=1), point=task.point,
                 reasoning=Reasoning.CROSS_DOCUMENT, needs=needs)


def key_arg(keys):
    return Argument("key", Kind.KEY, frozenset(keys))


def tool(task, identity, inputs, kind, handler, *, capability=Capability.READ, modalities=frozenset(),
         reservation=READ_COST):
    rights = frozenset({capability.value})
    return Registered(Descriptor(identity, inputs, kind, capability, rights, rights, task.scope, modalities,
                                 reservation, 1500), handler)


def step(name, tool_id, *, key=None, refs=(), condition=None):
    arguments = (("key", key),) if key is not None else ()
    return Step(name, tool_id, arguments + tuple((argument, Ref(parent)) for argument, parent in refs),
                tuple(parent for _, parent in refs), condition)


def _binding(task, batch, policy):
    # R2's ranking lane receives a non-claim label. R5 sees original structured assertions.
    items = tuple(replace(item, base=replace(item.base, strategy_id="enterprise_documents",
                                           value="Authorized source segment")) for item in batch.items)
    needs = frozenset(item.base.need for item in items)
    lookup = {item.base.evidence_id: item for item in items}
    if not items or len(lookup) != len(items):
        raise ValueError("Document batches require distinct authorized evidence identities.")
    query = replace(base_query(task, needs), query_id=batch.key)
    capability = RetrievalCapability("enterprise_documents", Route.LEXICAL, frozenset({query.intent}),
                                     frozenset(need.modality for need in needs), frozenset({query.reasoning}),
                                     historical=True)

    def read(_query, targets, attempt):
        attempt.checkpoint()
        return Batch(tuple(item.base for item in items if item.base.need in targets))

    strategy = ScriptedStrategy(capability, Estimate(Cost(4, 5), 800), read)
    return query, Planner(RetrievalRegistry([strategy]), policy), lookup


def documents(task, batches, policy, identity):
    if not 0 < len(batches) <= 8 or len({batch.key for batch in batches}) != len(batches):
        raise ValueError("Unsupported document acquisition plan.")
    bindings = {batch.key: _binding(task, batch, policy) for batch in batches}
    modalities = frozenset(MODALITY[item.kind] for batch in batches for item in batch.items)
    return tool(task, identity, (key_arg(bindings),), Kind.EVIDENCE, Retrieval(bindings), modalities=modalities)


def fresh(task, sources, policy, identity):
    bindings = {source.key: (
        source.query, Planner(RetrievalRegistry([FreshFixture(source.reader, Cost(8, 10))]), policy), {},
    ) for source in sources}
    if not 0 < len(bindings) == len(sources) <= 4 or any(not source.query.requires_exact for source in sources):
        raise ValueError("Invalid exact read bindings.")
    return tool(task, identity, (key_arg(bindings),), Kind.EXACT, Retrieval(bindings),
                reservation=replace(READ_COST, evidence_items=64, evidence_bytes=48000))


def reason(context, policy, questions, *, partial):
    context.checkpoint()
    needs = frozenset(req.need for req in questions.requirements)
    if len(questions.claims) > 24 or len(needs) != len(questions.requirements):
        raise Stop(Failure.INVALID)
    request = Request(base_query(context.task, needs), questions.requirements, questions.claims, partial_allowed=partial,
                      max_items=64, max_context_bytes=context.allocation.context_bytes)
    return Verify({"case": request}, Engine(policy))(context, {"key": "case"})


def verifier(task, identity, handler, inputs=()):
    return tool(task, identity, inputs, Kind.VERIFIED, handler, capability=Capability.VERIFY, reservation=VERIFY_COST)
