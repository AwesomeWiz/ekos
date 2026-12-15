"""Policy transitions between two complete draft C-08 v2 views (D4.3, oracle reference).

M1: the transition data model and ``diff_views``. M2: ``assess_policy_transition``
(below), which judges a compiled bundle against a transition after first proving
that the bundle really was compiled under the ``before`` view.

No transition envelope exists (the C-06/C-11 delta fields are only a proposal),
so nothing here reads deltas, event ids or ordering. The caller supplies two
complete, immutable views of one principal and an explicit ``TransitionInput``:
one expiry judgment per view (no default; the comparison instant is
unresolved) and optional authority pins. ``diff_views`` reads nothing else.

What the report contains:

* ``structural``: rules, memberships and scopes added, removed or changed, the
  two epochs, whether the lineage changed, whether ``authorization_at`` changed;
* ``changes``: every resource whose read decision differs, classified as
  GRANT (DENY->ALLOW), REVOKE (ALLOW->DENY), COVERAGE_LOSS (->INDETERMINATE) or
  COVERAGE_RESTORE (INDETERMINATE->). The decisions are the D4.2a decisions,
  so deny dominance stays PROVISIONAL and coverage is judged before rules;
* ``consistency`` with ``violations``: only rules that are ESTABLISHED by TIDE
  v1.0 produce violations, and only within one lineage:

  - ``epoch_regression``: the epoch went down. Epochs are monotonic (§11).
  - ``rules_changed_without_epoch_advance``: a rule of the view's tenant was
    added or removed but the epoch did not increase. A policy change increments
    the tenant policy epoch (§8.2), and grant/deny rows are policy (§11
    ``resource_acl``).

* ``observations``: changes whose epoch rule is NOT established, recorded and
  never judged: memberships (proposed O-23), scopes (unresolved), records of
  another tenant, and ``authorization_at`` (a request time, not authority);
* ``fences``: stamps that actually moved. ``policy_lineage`` when the lineage
  differs; ``policy_epoch`` only when the epoch value differs; ``policy_view``
  when, within one lineage and at one epoch, the authority content differs.

A changed lineage is classified ``LINEAGE_CHANGED`` and its epochs are never
ordered: whether it is a restore or a foreign authority is unresolved (proposed
O-23, C-17), so it is neither consistent nor a violation.

Semantic problems never raise in ``diff_views``: an inconsistent pair still
yields a full report. Misuse raises: two principals (``ValueError``), a missing
or non-callable expiry judgment (``TypeError``), a pin mismatch
(``AuthorityMismatch``, as in D4.2b).

``assess_policy_transition`` (M2) adds, in this order:

1. argument types and the authority pins of both views;
2. one principal (tenant and principal id) for both views;
3. the before-view recompilation check (finding B1): the packet is compiled
   again under ``before`` with ``expired_before``, ``pin_before`` and the same
   evidence limits, and the result must equal the supplied bundle completely,
   evidence and ``PolicyAuthorityRef`` alike, both as values and as canonical
   JSON. Equal epochs are not enough: two views of one lineage at one epoch can
   still decide differently. Any difference raises ``InvalidTransition`` with
   kind ``bundle_not_from_before_view``. The D4.2b data preconditions (null v1
   policy, principal, packet epoch, bindings) are enforced by that compilation
   and raise their own D4.2b errors unchanged;
4. an INCONSISTENT transition raises ``InvalidTransition`` with kind
   ``inconsistent_transition`` and the violations: a transition that breaks an
   established epoch rule is not assessed at all;
5. ``reevaluate`` when the lineage changed or the bundle is not complete exact
   evidence (an abstention or incomplete evidence predicts nothing);
6. ``reevaluate`` when any read decision in the chosen resource set changed,
   otherwise ``unaffected`` with the bundle's payload.

The D4.2b standalone ``assess_policy_v2`` is NOT changed and keeps its
precondition limitation: it ties a bundle to its ``before`` view by epoch only.
Only this D4.3 entry point performs the recompilation check.

Resource sets (``scope``):

* ``"policy"`` (default): every resource a rule or scope of either view names,
  plus every resource of the bundle's witness atoms (as ``invalidation_v2``);
* ``"packet"``: the resources required by the packet's materialized facts of
  the view's tenant (``acl.required_resources``). Visibility consults the
  policy only for those resources (other-tenant facts are dropped before the
  ACL), so a decision change elsewhere cannot alter this packet's result.

Fences are those of ``diff_views`` (finding B2: ``policy_epoch`` only when the
epoch value changes, ``policy_view`` for a same-epoch content change). They
are reported with every verdict and never relax reuse across epochs.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from .acl import Decision, required_resources
from .bindings_v2 import BindingSet
from .canonical import canonical_json
from .compiler import EvidenceLimits
from .compiler_v2 import CompiledEvidenceV2, compile_packet_v2
from .invalidation import Impact, Verdict
from .invalidation_v2 import decision_changes
from .materialize import materialize
from .policy_v2 import AuthorityPin, Membership, PolicyViewV2, Rule, Scope, check_authority
from .schema import Packet


class ChangeKind(str, Enum):
    GRANT = "grant"  # DENY -> ALLOW
    REVOKE = "revoke"  # ALLOW -> DENY
    COVERAGE_LOSS = "coverage_loss"  # ALLOW or DENY -> INDETERMINATE
    COVERAGE_RESTORE = "coverage_restore"  # INDETERMINATE -> ALLOW or DENY


class Consistency(str, Enum):
    CONSISTENT = "consistent"
    LINEAGE_CHANGED = "lineage_changed"  # epochs not comparable; no violation is judged
    INCONSISTENT = "inconsistent"  # an established epoch rule is violated (see ``violations``)


@dataclass(frozen=True, slots=True)
class TransitionInput:
    """Explicit inputs: one expiry judgment per view (required) and optional authority pins."""

    expired_before: Callable[[Scope], bool]
    expired_after: Callable[[Scope], bool]
    pin_before: AuthorityPin | None = None
    pin_after: AuthorityPin | None = None

    def __post_init__(self) -> None:
        if not callable(self.expired_before) or not callable(self.expired_after):
            raise TypeError("both expiry judgments must be callables")
        for pin in (self.pin_before, self.pin_after):
            if pin is not None and not isinstance(pin, AuthorityPin):
                raise TypeError("a pin must be an AuthorityPin or None")


@dataclass(frozen=True, slots=True)
class ResourceChange:
    resource_id: str
    before: Decision
    after: Decision
    kind: ChangeKind


@dataclass(frozen=True, slots=True)
class StructuralDiff:
    rules_added: tuple[Rule, ...]
    rules_removed: tuple[Rule, ...]
    memberships_added: tuple[Membership, ...]
    memberships_removed: tuple[Membership, ...]
    scopes_added: tuple[tuple[str, str], ...]  # (source_instance, scope_id)
    scopes_removed: tuple[tuple[str, str], ...]
    scopes_changed: tuple[tuple[str, str], ...]  # same identity, different content
    epoch_before: int
    epoch_after: int
    lineage_changed: bool
    authorization_at_changed: bool

    @property
    def authority_content_changed(self) -> bool:
        return bool(self.rules_added or self.rules_removed or self.memberships_added or self.memberships_removed
                    or self.scopes_added or self.scopes_removed or self.scopes_changed)


@dataclass(frozen=True, slots=True)
class TransitionReport:
    consistency: Consistency
    violations: tuple[str, ...]
    observations: tuple[str, ...]
    structural: StructuralDiff
    changes: tuple[ResourceChange, ...]  # sorted by resource id
    fences: tuple[str, ...]

    @property
    def decisions_unchanged(self) -> bool:
        return not self.changes

    @property
    def epoch_fence_moved(self) -> bool:
        return "policy_epoch" in self.fences


def _kind(before: Decision, after: Decision) -> ChangeKind:
    if after is Decision.INDETERMINATE:
        return ChangeKind.COVERAGE_LOSS
    if before is Decision.INDETERMINATE:
        return ChangeKind.COVERAGE_RESTORE
    return ChangeKind.GRANT if after is Decision.ALLOW else ChangeKind.REVOKE


def _scope_index(view: PolicyViewV2) -> dict[tuple[str, str], Scope]:
    return {(scope.source_instance, scope.scope_id): scope for scope in view.scopes}


def structural_diff(before: PolicyViewV2, after: PolicyViewV2) -> StructuralDiff:
    old_scopes, new_scopes = _scope_index(before), _scope_index(after)
    shared = old_scopes.keys() & new_scopes.keys()
    return StructuralDiff(
        rules_added=tuple(sorted(set(after.rules) - set(before.rules))),
        rules_removed=tuple(sorted(set(before.rules) - set(after.rules))),
        memberships_added=tuple(sorted(set(after.memberships) - set(before.memberships))),
        memberships_removed=tuple(sorted(set(before.memberships) - set(after.memberships))),
        scopes_added=tuple(sorted(new_scopes.keys() - old_scopes.keys())),
        scopes_removed=tuple(sorted(old_scopes.keys() - new_scopes.keys())),
        scopes_changed=tuple(sorted(key for key in shared if old_scopes[key] != new_scopes[key])),
        epoch_before=before.policy_epoch,
        epoch_after=after.policy_epoch,
        lineage_changed=before.lineage_id != after.lineage_id,
        authorization_at_changed=before.authorization_at != after.authorization_at,
    )


def policy_resources(*views: PolicyViewV2) -> frozenset[str]:
    """Every resource named by a rule or a scope of any view. Any other resource is listed by no scope, so it is
    INDETERMINATE in every view and cannot change (same argument as ``invalidation_v2``)."""
    named = {rule.resource_id for view in views for rule in view.rules}
    named |= {resource for view in views for scope in view.scopes for resource in scope.resource_ids}
    return frozenset(named)


def _tenant_changed(records_added: tuple, records_removed: tuple, tenant: str) -> tuple[bool, bool]:
    """(same-tenant records changed, other-tenant records changed)."""
    changed = records_added + records_removed
    return (any(item.tenant_id == tenant for item in changed), any(item.tenant_id != tenant for item in changed))


def _judge(tenant: str, diff: StructuralDiff) -> tuple[Consistency, tuple[str, ...], tuple[str, ...]]:
    observations = []
    rules_here, rules_elsewhere = _tenant_changed(diff.rules_added, diff.rules_removed, tenant)
    members_here, members_elsewhere = _tenant_changed(diff.memberships_added, diff.memberships_removed, tenant)
    if rules_elsewhere or members_elsewhere:
        observations.append("other_tenant_records_changed")
    if diff.authorization_at_changed:
        observations.append("authorization_time_changed")
    if diff.lineage_changed:
        return Consistency.LINEAGE_CHANGED, (), tuple(sorted(observations))

    advanced = diff.epoch_after > diff.epoch_before
    violations = []
    if diff.epoch_after < diff.epoch_before:
        violations.append("epoch_regression")
    if rules_here and not advanced:
        violations.append("rules_changed_without_epoch_advance")
    if members_here and not advanced:
        observations.append("memberships_changed_without_epoch_advance")  # proposed O-23 only
    if (diff.scopes_added or diff.scopes_removed or diff.scopes_changed) and not advanced:
        observations.append("scopes_changed_without_epoch_advance")  # unresolved
    consistency = Consistency.INCONSISTENT if violations else Consistency.CONSISTENT
    return consistency, tuple(sorted(violations)), tuple(sorted(observations))


def _fences(diff: StructuralDiff) -> tuple[str, ...]:
    fences = []
    if diff.lineage_changed:
        fences.append("policy_lineage")
    if diff.epoch_before != diff.epoch_after:
        fences.append("policy_epoch")
    elif not diff.lineage_changed and diff.authority_content_changed:
        fences.append("policy_view")
    return tuple(fences)


def diff_views(before: PolicyViewV2, after: PolicyViewV2, transition: TransitionInput, *,
               resources: frozenset[str] | None = None) -> TransitionReport:
    """Compare two complete views of one principal. ``resources`` limits the decision comparison (default: every
    resource either view names). Never consults anything but its arguments."""
    if not isinstance(transition, TransitionInput):
        raise TypeError("transition must be a TransitionInput")
    if before.principal != after.principal:
        raise ValueError("both policy views must belong to one principal")
    check_authority(before, transition.pin_before)
    check_authority(after, transition.pin_after)
    if resources is None:
        resources = policy_resources(before, after)
    elif any(type(resource) is not str for resource in resources):
        raise TypeError("resource ids must be strings")

    diff = structural_diff(before, after)
    consistency, violations, observations = _judge(before.tenant_id, diff)
    decided = decision_changes(before, after, frozenset(resources), expired_before=transition.expired_before,
                               expired_after=transition.expired_after)
    changes = tuple(ResourceChange(resource, old, new, _kind(old, new))
                    for resource, (old, new) in sorted(decided.items()))
    return TransitionReport(consistency, violations, observations, diff, changes, _fences(diff))


# --------------------------------------------------------------------------- bundle assessment (M2)

SCOPES = ("policy", "packet")
REASONS = {kind: f"decision_{kind.value}" for kind in ChangeKind}  # informational: every change reevaluates


class InvalidTransition(ValueError):
    """No verdict is produced. ``kind`` is ``bundle_not_from_before_view`` or ``inconsistent_transition``;
    ``violations`` lists the established rules broken (empty for the first kind). Messages echo no identifiers."""

    def __init__(self, kind: str, violations: tuple[str, ...] = ()) -> None:
        super().__init__(f"invalid policy transition: {kind}")
        self.kind = kind
        self.violations = violations


def _same_compilation(fresh: CompiledEvidenceV2, supplied: CompiledEvidenceV2) -> bool:
    """Complete equality: evidence and authority reference, as values and as canonical JSON."""
    return fresh == supplied and canonical_json(fresh.to_dict()) == canonical_json(supplied.to_dict())


def packet_resources(packet: Packet, tenant_id: str) -> frozenset[str]:
    """Every resource the policy can be asked about while evaluating ``packet`` for ``tenant_id``."""
    return frozenset(resource for fact in materialize(packet) if fact.tenant == tenant_id
                     for resource in required_resources(fact))


def assess_policy_transition(compiled: CompiledEvidenceV2, packet: Packet, bindings: BindingSet,
                             before: PolicyViewV2, after: PolicyViewV2, transition: TransitionInput, *,
                             scope: str = "policy",
                             limits: EvidenceLimits = EvidenceLimits()) -> tuple[TransitionReport, Impact]:
    """Judge ``compiled`` (claimed to come from ``packet`` under ``before``) against ``before -> after``.

    ``limits`` must be the limits the bundle was compiled with; the recompilation uses them. Steps and refusals
    are listed in the module docstring."""
    if not isinstance(compiled, CompiledEvidenceV2):
        raise TypeError("compiled must be a CompiledEvidenceV2")
    if not isinstance(transition, TransitionInput):
        raise TypeError("transition must be a TransitionInput")
    if scope not in SCOPES:
        raise ValueError("scope must be 'policy' or 'packet'")
    check_authority(before, transition.pin_before)
    check_authority(after, transition.pin_after)
    if before.principal != after.principal:
        raise ValueError("both policy views must belong to one principal")

    fresh = compile_packet_v2(packet, before, bindings, expired=transition.expired_before,
                              pin=transition.pin_before, limits=limits)
    if not _same_compilation(fresh, compiled):
        raise InvalidTransition("bundle_not_from_before_view")

    bundle = compiled.evidence.bundle
    if scope == "packet":
        resources = packet_resources(packet, before.tenant_id)
    else:
        resources = policy_resources(before, after)
        if bundle is not None:
            resources |= {resource for atom in bundle.atoms() for resource in atom.resources}
    report = diff_views(before, after, transition, resources=frozenset(resources))
    if report.consistency is Consistency.INCONSISTENT:
        raise InvalidTransition("inconsistent_transition", report.violations)

    if report.consistency is Consistency.LINEAGE_CHANGED:
        return report, Impact(Verdict.REEVALUATE, ("authority_lineage_changed",), report.fences)
    if bundle is None:
        return report, Impact(Verdict.REEVALUATE, ("no_complete_evidence",), report.fences)
    if report.changes:
        reasons = tuple(sorted({REASONS[change.kind] for change in report.changes}))
        return report, Impact(Verdict.REEVALUATE, reasons, report.fences)
    return report, Impact(Verdict.UNAFFECTED, ("no_decision_changed",), report.fences,
                          predicted_payload=bundle.payload)
