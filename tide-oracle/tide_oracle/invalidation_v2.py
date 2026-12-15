"""Policy-view change assessment under the draft C-08 v2 model (D4.2b, oracle reference).

Transition semantics are UNRESOLVED (the C-06/C-11 event envelope with grant,
revoke, membership and coverage deltas is only a proposal), so no delta is ever
applied. The caller supplies two *complete* policy views of one principal, the
one a bundle was compiled under and a later one, each with its own explicit
expiry judgment. This follows the handoff's "never derive authority by applying
a partial webhook body".

Verdicts (``invalidation.Impact``):

* ``reevaluate`` when the authority lineage differs, or when the read decision
  for any resource differs between the two views. A changed lineage is never
  compared further: equal numbers from different authorities prove nothing
  (proposed C-17, O-23).
* ``unaffected`` otherwise. Every resource keeps its decision, so the visibility
  of every fact version, and therefore the answer and its evidence, is
  unchanged. ``policy_epoch`` is still listed as a moved fence whenever the views
  differ at all, because a policy change moves the tenant epoch and reuse must
  recheck it (TIDE §8.2, §8.3).

No removal is predicted for v2 changes. Under roles a removed membership can
drop a deny as well as a grant, and the handoff states "a remaining witness
alone cannot establish completeness after a grant or revocation". The v1
``PolicyChange`` predictions in ``invalidation`` are unchanged.

Why the resource universe is complete: a resource named by no rule and no scope
of either view is listed by no scope, so it is INDETERMINATE under both views.
The universe is therefore every resource named by a rule or a scope of either
view, plus every resource of the bundle's witness atoms.

Under the current reading (a resource no scope lists is INDETERMINATE) the scope
resources of both views already suffice: atom resources of an exact bundle are
ALLOW and so listed, and a rule on an unlisted resource cannot change its
decision. Rule and atom resources are kept on purpose, because the "relevant
coverage" reading is unresolved: if ratification made an unlisted resource a
plain deny, rule resources would become necessary.
"""

from collections.abc import Callable

from .acl import Decision
from .evidence import EvidenceBundleDraft
from .invalidation import Impact, Verdict
from .policy_v2 import PolicyViewV2, Scope, decide

REASONS = {  # informational only: the verdict is reevaluate for every change
    (Decision.ALLOW, Decision.DENY): "decision_allow_to_deny",
    (Decision.DENY, Decision.ALLOW): "decision_deny_to_allow",
}


def resource_universe(bundle: EvidenceBundleDraft, *views: PolicyViewV2) -> frozenset[str]:
    named = {rule.resource_id for view in views for rule in view.rules}
    named |= {resource for view in views for scope in view.scopes for resource in scope.resource_ids}
    named |= {resource for atom in bundle.atoms() for resource in atom.resources}
    return frozenset(named)


def decision_changes(before: PolicyViewV2, after: PolicyViewV2, resources: frozenset[str], *,
                     expired_before: Callable[[Scope], bool],
                     expired_after: Callable[[Scope], bool]) -> dict[str, tuple[Decision, Decision]]:
    changes = {}
    for resource in sorted(resources):
        old = decide(before, before.principal, resource, expired=expired_before)
        new = decide(after, after.principal, resource, expired=expired_after)
        if old is not new:
            changes[resource] = (old, new)
    return changes


def assess_policy_v2(bundle: EvidenceBundleDraft, before: PolicyViewV2, after: PolicyViewV2, *,
                     expired_before: Callable[[Scope], bool], expired_after: Callable[[Scope], bool]) -> Impact:
    if before.principal != after.principal:
        raise ValueError("both policy views must belong to one principal")
    if (bundle.tenant, bundle.key.principal_id) != (before.tenant_id, before.principal_id):
        raise ValueError("the bundle belongs to another tenant or principal")
    if bundle.policy_epoch != before.policy_epoch:
        raise ValueError("the bundle was not compiled under the 'before' view")

    if before.lineage_id != after.lineage_id:
        return Impact(Verdict.REEVALUATE, ("authority_lineage_changed",), ("policy_epoch", "policy_lineage"))
    fences = ("policy_epoch",) if before != after else ()
    changes = decision_changes(before, after, resource_universe(bundle, before, after),
                               expired_before=expired_before, expired_after=expired_after)
    if changes:
        reasons = sorted({REASONS.get(pair, "decision_coverage_changed") for pair in changes.values()})
        return Impact(Verdict.REEVALUATE, tuple(reasons), fences)
    return Impact(Verdict.UNAFFECTED, ("no_decision_changed",), fences, predicted_payload=bundle.payload)
