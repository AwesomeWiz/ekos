"""Single-process A3 for explicitly certified, fixed bitemporal points."""

from dataclasses import dataclass, field
from threading import Lock

from .evaluator import evaluate
from .issue_snapshot import IssueSnapshot, MappingIdentity
from .model import AuthorizationContext, EvaluationFailure, FactReference, Principal, Snapshot, SnapshotPoint, validate_identifier
from .policy import TenantPolicy
from .security import seal
from .templates import BoundQuery
from .validation import index_snapshots
from .visibility import ReadUnavailable
from .model import TemporalFact


def required_resources(fact: TemporalFact) -> frozenset[str]:
    return frozenset((
        fact.resource_id, fact.source.resource_id, *fact.additional_resources,
        *(source.resource_id for source in fact.additional_sources),
    ))


class EvidenceResolver:
    """One authority per tenant. Replace the entire certified input on sync or loss of coverage."""

    def __init__(self, tenant: str):
        validate_identifier(tenant)
        self._tenant = tenant
        self._lock = Lock()
        self._epoch = 0
        self._generation = 0
        self._policy = None
        self._snapshots = {}
        self._cache = {}
        self._bindings = {}

    def replace_policy(self, expected_epoch: int, policy: TenantPolicy | None) -> int:
        with self._lock:
            if expected_epoch != self._epoch:
                raise ValueError("Stale policy update")
            if policy is not None and policy.tenant != self._tenant:
                raise ValueError("Wrong tenant policy")
            self._policy = policy
            self._epoch += 1
            self._cache.clear()
            return self._epoch

    def replace_snapshots(self, expected_generation: int, snapshots: tuple[Snapshot | IssueSnapshot, ...]) -> int:
        views = index_snapshots(self._tenant, snapshots)
        bindings = {}
        for view in views.values():
            for fact in view.facts:
                if fact.key.tenant != self._tenant:
                    continue
                resources = required_resources(fact)
                if bindings.setdefault(fact.key, resources) != resources:
                    raise ValueError("Conflicting resource bindings for one fact version")
        with self._lock:
            if self._generation != expected_generation:
                raise ValueError("Stale snapshot update")
            self._snapshots = views
            self._bindings = bindings
            self._generation += 1
            self._cache.clear()
            return self._generation

    def pin(self, principal: Principal) -> "PinnedRead":
        with self._lock:
            if principal.tenant != self._tenant or self._policy is None:
                raise ReadUnavailable
            return PinnedRead(self, AuthorizationContext(principal, self._epoch), self._generation)

    def resolve(self, principal: Principal, query: BoundQuery, point: SnapshotPoint,
                mapping: MappingIdentity | None = None) -> bytes:
        with self._lock:
            if principal.tenant != self._tenant or self._policy is None:
                return seal(EvaluationFailure("unavailable"))
            view = self._snapshots.get((query, point))
            if view is None:
                return seal(EvaluationFailure("insufficient_data"))
            context = AuthorizationContext(principal, self._epoch)
            key = (context, query, point, mapping, self._generation)
            if key in self._cache:
                return self._cache[key]
            result = evaluate(query, view, context, self._policy.allows, requested_point=point,
                              requested_mapping=mapping)
            encoded = seal(result)
            # Both the complete input and policy are immutable until an atomic replacement.
            if result.status == "exact":
                self._cache.clear()  # One-entry conservative admission for the research adapter.
                self._cache[key] = encoded
            return encoded


@dataclass(frozen=True, slots=True)
class PinnedRead:
    """Trusted in-process adapter. Acquire through EvidenceResolver.pin per request."""

    _owner: EvidenceResolver = field(repr=False)
    context: AuthorizationContext
    _generation: int

    def epoch(self, context: AuthorizationContext) -> int | None:
        with self._owner._lock:
            if context != self.context or self._owner._policy is None:
                return None
            return self._owner._epoch

    def _current(self, context: AuthorizationContext) -> bool:
        # Caller holds the owning resolver's lock.
        return (context == self.context and context.principal.tenant == self._owner._tenant
                and self._owner._policy is not None and self._owner._epoch == context.policy_epoch
                and self._owner._generation == self._generation)

    def fence(self, task) -> bool:
        with self._owner._lock:
            return self._current(task.authority)

    def authorize(self, context: AuthorizationContext, resources: frozenset[str],
                  facts: frozenset[FactReference], *, scope: frozenset[str] | None = None) -> bool:
        with self._owner._lock:
            if not self._current(context):
                raise ReadUnavailable
            required = set(resources)
            for fact in facts:
                bindings = self._owner._bindings.get(fact)
                if bindings is None:
                    return False
                required.update(bindings)
            if scope is not None and not required <= scope:
                return False
            return all(self._owner._policy.allows(context, resource) for resource in required)

    def exact(self, query: BoundQuery, point: SnapshotPoint, snapshot_id: str,
              mapping: MappingIdentity | None = None, *, scope: frozenset[str] | None = None):
        """Seal a complete native B0 result at a fixed point for trusted consumers."""
        with self._owner._lock:
            if not self._current(self.context):
                return EvaluationFailure("unavailable")
            view = self._owner._snapshots.get((query, point))
            if view is None:
                return EvaluationFailure("insufficient_data")
            def can_read(context, resource):
                return (scope is None or resource in scope) and self._owner._policy.allows(context, resource)

            return evaluate(query, view, self.context, can_read,
                            requested_point=point, requested_snapshot_id=snapshot_id,
                            requested_mapping=mapping)
