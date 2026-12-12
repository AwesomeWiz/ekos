"""Synthetic B0-to-R6 revocation fixtures. No A3 adapter or live inference."""

from dataclasses import replace

from adaptive_planner.synthetic import FixturePolicy
from agent_runtime.contracts import Argument, EvidenceBatch, Failure, Kind, Plan, ToolId, ToolResult, Usage
from agent_runtime.planning import Registry
from agent_runtime.runtime import Runtime
from enterprise_workflows.tools import fresh, step, tool

from .fixtures_v1 import AUTH, NEW, POINT, exact_sources, task


def run_revocation(name):
    advanced = name in {"one-revoked", "both-revoked", "no-witness-control", "data-rebound"}
    auth = replace(AUTH, policy_epoch=AUTH.policy_epoch + 1) if advanced else AUTH
    scope = {"docs", "witness-a", "witness-b"}
    if name in {"one-revoked", "both-revoked", "no-witness-control"}:
        scope.remove("witness-a")
    if name in {"both-revoked", "no-witness-control"}:
        scope.remove("witness-b")
    point = NEW if name == "data-rebound" else POINT
    request = task(name, scope=frozenset(scope), auth=auth, point=point)
    sources, facts = exact_sources(request, witness_resources=("witness-a", "witness-b"))
    original = sources[-1]
    view = original.reader(original.query)
    if name == "unknown-coverage":
        view = replace(view, covered_relations=frozenset())
    if name == "no-witness-control":
        view = replace(view, facts=tuple(fact for fact in view.facts if fact.resource_id == "docs"))
    if name == "data-rebound":
        view = replace(view, snapshot_id="resolver-corrected", facts=tuple(
            replace(fact, valid_to=NEW.valid_at) if fact.key.fact_id == "commit-proof-a" else fact for fact in view.facts
        ))
        original = replace(original, query=replace(original.query, exact=replace(
            original.query.exact, snapshot_id=view.snapshot_id,
        )))
    selected = replace(original, reader=lambda _: view)
    request = replace(request, exact_query=original.query)
    policy = FixturePolicy(auth, request.scope, frozenset(fact.key for fact in facts if fact.resource_id in scope))
    if name == "policy-outage":
        policy = lambda *_: None
    live = [auth.policy_epoch]
    checks = [0]
    current_snapshot = [view.snapshot_id]

    def epoch(_):
        checks[0] += 1
        if name == "before-invocation" and checks[0] == 2:
            live[0] += 1
        return live[0]

    def dispatch(_, value):
        if name in {"before-release", "repeated-policy-change"}:
            live[0] += 2 if name == "repeated-policy-change" else 1
        if name == "before-release-data":
            current_snapshot[0] = "resolver-corrected"
        return value.exact.snapshot_id == current_snapshot[0]

    first = ToolId("fresh_resolver")
    tools = [fresh(request, (selected,), policy, first)]
    steps = [step("read", first, key="resolvers")]
    end = "read"
    if name == "during-inference":
        draft, reread = ToolId("synthetic_draft"), ToolId("fresh_after_draft")

        def synthetic_inference(context, arguments):
            context.checkpoint()
            if not arguments["proof"].exact.rows:
                return ToolResult(failure=Failure.INSUFFICIENT, used=Usage())
            # The fixture changes the epoch inside the draft callback.
            live[0] += 1
            return ToolResult(EvidenceBatch(()), Usage())

        tools.extend((tool(request, draft, (Argument("proof", Kind.EXACT),), Kind.EVIDENCE,
                           synthetic_inference, reservation=Usage()),
                      fresh(request, (selected,), policy, reread)))
        steps.extend((step("draft", draft, refs=(("proof", "read"),)),
                      replace(step("end", reread, key="resolvers"), requires=("draft",))))
        end = "end"
    runtime = Runtime(Registry(tuple(tools)), policy, epoch, dispatch=dispatch)
    result = runtime.run(request, lambda *_: Plan(tuple(steps), end))
    return result, runtime
