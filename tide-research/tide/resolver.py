"""Single-process A3 for explicitly certified, fixed bitemporal points."""

from threading import Lock

from .evaluator import evaluate
from .issue_snapshot import IssueSnapshot, MappingIdentity
from .model import AuthorizationContext, EvaluationFailure, Principal, Snapshot, SnapshotPoint, validate_identifier
from .policy import TenantPolicy
from .security import seal
from .templates import BoundQuery
from .validation import index_snapshots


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
        with self._lock:
            if self._generation != expected_generation:
                raise ValueError("Stale snapshot update")
            self._snapshots = views
            self._generation += 1
            self._cache.clear()
            return self._generation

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
