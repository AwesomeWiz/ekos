"""Controlled R8 integration over the shared SQLite fresh read and C-17 release.

The caller owns the fixture catalog and authentication boundary. No provider,
model, cache, graph or vector retrieval route is registered here.
"""

from dataclasses import dataclass, field
from enum import StrEnum
import sqlite3
from typing import Callable

from adaptive_planner.contracts import (
    AnswerKind, Batch, Budget, Capability, Cost, Estimate, ExactBinding, Intent, Query, Route, Status,
)
from adaptive_planner.planner import Planner, Registry
from agent_runtime.contracts import Failure, Limits, Task, Usage
from intelligence.entry import Exact, Lane, Ports, execute
from tide.certified_acl import Decision, acquire
from tide.guarded import Eligibility, _evaluate_fresh, _prepare_fresh, _seal_fresh, authorized_claim
from tide.issue_model import CountOpenHighPriorityQuery
from tide.issue_snapshot import MappingIdentity
from tide.model import Principal, SnapshotPoint, SourceReference, validate_identifier
from tide.release import Claim, ReleaseStore
from tide.resolver import required_resources
from tide.store import LedgerError
from tide.templates import BoundQuery, bind_query
from tide.visibility import ReadUnavailable


class FreshStatus(StrEnum):
    EXACT = "exact"
    EMPTY = "exact_empty"
    INSUFFICIENT = "insufficient_data"
    UNAVAILABLE = "unavailable"
    CONFLICT = "conflicting_evidence"


@dataclass(frozen=True, slots=True)
class FreshRequest:
    request_id: str
    query: BoundQuery = field(repr=False)
    point: SnapshotPoint
    mapping: MappingIdentity | None = None

    def __post_init__(self):
        validate_identifier(self.request_id)
        if (len(self.request_id) > 64 or not isinstance(self.query, BoundQuery) or not isinstance(self.point, SnapshotPoint)
                or bind_query(self.query.to_payload()) != self.query
                or self.mapping is not None and not isinstance(self.mapping, MappingIdentity)):
            raise ValueError("Invalid fresh request")


@dataclass(frozen=True, slots=True)
class ControlledCatalog:
    """Trusted explicit fixture mappings, separate from the actual ACL certificate."""
    tenant: str
    scopes: tuple[tuple[str, str], ...]
    source_bindings: frozenset[tuple[SourceReference, tuple[str, str]]] = field(repr=False)
    coverage_until_us: int

    def __post_init__(self):
        validate_identifier(self.tenant)
        if (type(self.scopes) is not tuple or not self.scopes
                or len(set(self.scopes)) != len(self.scopes)
                or not isinstance(self.source_bindings, frozenset)
                or any(not isinstance(source, SourceReference) or scope not in self.scopes
                       for source, scope in self.source_bindings)
                or len(self.source_versions) != len(self.source_bindings)
                or type(self.coverage_until_us) is not int):
            raise ValueError("Invalid fixture catalog")
        for source, scope in self.scopes:
            validate_identifier(source)
            validate_identifier(scope)

    @property
    def source_versions(self) -> frozenset[SourceReference]:
        return frozenset(source for source, _ in self.source_bindings)


@dataclass(frozen=True, slots=True)
class PendingFresh:
    status: FreshStatus
    release_id: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Delivery:
    recipient: Principal = field(repr=False)
    claim: Claim = field(repr=False)

    @property
    def payload(self) -> bytes:
        return self.claim.payload


class _CertifiedSession:
    def __init__(self, store, read, admitted):
        self.store, self.read, self.admitted = store, read, admitted

    def current(self):
        now = self.store._now()
        pin = self.read.pin
        if now >= self.read.deadline or self.admitted(pin.context.principal) is not True:
            raise ReadUnavailable
        with self.store.ledger.read_view(pin.context.principal.tenant) as view:
            current = acquire(view, pin.context.principal, pin.scopes, now)
        if current != pin:
            raise ReadUnavailable
        return current

    def policy(self, context, resources, facts):
        current = self.current()
        if context != current.context:
            return False
        required = set(resources)
        for key in facts:
            fact = self.read.facts.get(key)
            if fact is None:
                return False
            required.update(required_resources(fact))
        current.require(required, self.store._now())
        return True

    def epoch(self, context):
        current = self.current()
        return current.context.policy_epoch if current.context == context else None

    def fence(self, task):
        return self.current().context == task.authority


class _CertifiedFresh:
    capability = Capability(Route.FRESH.value, Route.FRESH, frozenset({Intent.HISTORICAL}), historical=True)

    def __init__(self, read, session):
        self.read, self.session = read, session
        self.native = None

    def estimate(self, query):
        return Estimate(Cost(20, 100), 1000)

    def execute(self, query, targets, attempt):
        attempt.checkpoint()
        self.session.current()
        self.native = _evaluate_fresh(self.read)
        attempt.checkpoint()
        self.session.current()
        if self.native.status == "exact":
            return Batch(exact=self.native)
        return Batch(failure=Status.MISSING if self.native.status == "insufficient_data" else Status.UNAVAILABLE)


def run_fresh(store: ReleaseStore, recipient: Principal, request: FreshRequest, catalog: ControlledCatalog,
              *, admitted: Callable[[Principal], bool]) -> PendingFresh:
    """Evaluate a fixed VT/TT request through the existing R8 scheduler, then seal.

    The returned receipt contains no evidence. Non-exact outcomes are private
    diagnostics and have no releasable payload.
    """
    unavailable = PendingFresh(FreshStatus.UNAVAILABLE)
    try:
        if recipient.tenant != catalog.tenant or admitted(recipient) is not True:
            return unavailable
        read = _prepare_fresh(store, recipient, catalog.scopes, request.query, request.point,
                              request.mapping, Eligibility(catalog.coverage_until_us))
        sources = {source for fact in read.facts.values() for source in (fact.source, *fact.additional_sources)}
        observed_bindings = frozenset((SourceReference(*version), cert.key)
                                      for cert in read.pin.acl.certificates for version in cert.versions
                                      if SourceReference(*version) in sources)
        expected_bindings = frozenset((source, scope) for source, scope in catalog.source_bindings if source in sources)
        if not sources <= catalog.source_versions or observed_bindings != expected_bindings:
            return unavailable
        session = _CertifiedSession(store, read, admitted)
        pin = session.current()
        now = store._now()
        # The R8 policy requires the entire requested scope to be allowed.
        # The B0 input still includes the complete certified universe and
        # applies deny before visibility, grouping and logical evaluation.
        scope = frozenset(resource for cert in pin.acl.certificates if cert.key in pin.scopes
                          for resource in cert.resources if pin.decide(resource, now) is Decision.ALLOW)
        query = Query(request.request_id, "Controlled fresh TIDE query", Intent.HISTORICAL,
                      AnswerKind.COUNT if isinstance(request.query, CountOpenHighPriorityQuery) else AnswerKind.ROWS,
                      pin.context, scope, frozenset({Route.FRESH}), Budget(Cost(100, 1000), 1, 1),
                      point=request.point, exact=ExactBinding(request.query, read.snapshot.snapshot_id, request.mapping))
        lease = Usage(cpu_ms=100, retrievals=1, evidence_items=1000, evidence_bytes=1_000_000)
        task = Task(request.request_id, "durable-fresh", pin.context, scope, frozenset({"read"}), frozenset({"read"}),
                    frozenset(), Limits(lease, 3000, plans=1, steps=1, calls=1, retries=0),
                    point=request.point, exact_query=query)
        strategy = _CertifiedFresh(read, session)
        planner = Planner(Registry([strategy]), session.policy)
        result = execute(task, Exact(Lane(query, planner, lease)), Ports(session.policy, session.epoch, session.fence)).result
        session.current()
        if result.failure is Failure.INSUFFICIENT and getattr(strategy.native, "status", None) == "insufficient_data":
            return PendingFresh(FreshStatus.INSUFFICIENT)
        if result.failure is Failure.CONFLICT:
            return PendingFresh(FreshStatus.CONFLICT)
        if result.value is None or result.value.exact is not strategy.native or result.value.status is not Status.EXACT:
            return unavailable
        native = strategy.native
        receipt = _seal_fresh(store, read, native, request.request_id)
        rows = native.evidence if isinstance(request.query, CountOpenHighPriorityQuery) else native.rows
        return PendingFresh(FreshStatus.EXACT if rows else FreshStatus.EMPTY, receipt.release_id)
    except (ReadUnavailable, LedgerError, sqlite3.Error, ValueError, OSError):
        return unavailable


def claim_fresh(store: ReleaseStore, recipient: Principal, release_id: str,
                *, admitted: Callable[[Principal], bool]) -> Delivery | None:
    """Use the recipient-bound C-17 claim. No evidence from an unclaimed receipt."""
    try:
        if admitted(recipient) is not True:
            return None
        claim = authorized_claim(store, release_id, recipient)
        return Delivery(recipient, claim) if claim is not None else None
    except (ReadUnavailable, LedgerError, sqlite3.Error, ValueError, OSError):
        return None


def acknowledge(store: ReleaseStore, recipient: Principal, delivery: Delivery):
    """Call after the authenticated receiver acknowledges the exact bytes."""
    if recipient != delivery.recipient:
        raise ValueError("Recipient mismatch")
    store.complete(delivery.claim)
