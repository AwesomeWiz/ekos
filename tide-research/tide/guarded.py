"""Internal A3 fresh path. No candidate can earn a guarded hit without approved A1."""
from dataclasses import asdict, dataclass
from datetime import datetime
import json

from .certified_acl import Decision, acquire, digest
from .evaluator import evaluate
from .issue_evaluator import IssueCountResult, IssueResolverResult
from .model import ServiceOwnersQuery, validate_identifier
from .release import Authority, ReleaseStore
from .resolver import required_resources
from .security import seal
from .store import SqliteIssueSnapshotReader, SqliteSnapshotReader
from .store_codec import canonical, to_us
from .visibility import ReadUnavailable


@dataclass(frozen=True)
class Eligibility:
    """Trusted coverage lease. NOW needs a certified boundary over the entire predicate."""
    coverage_until_us: int
    now_selector: bool = False
    latest: bool = False
    next_change_us: int | None = None

    def deadline(self, point, head, now):
        if type(self.coverage_until_us) is not int or now >= self.coverage_until_us:
            raise ReadUnavailable
        if type(self.latest) is not bool or type(self.now_selector) is not bool:
            raise ReadUnavailable
        if self.latest and point.known_epoch != head:
            raise ReadUnavailable
        if self.now_selector:
            if type(self.next_change_us) is not int or not to_us(point.valid_at) <= now < self.next_change_us:
                raise ReadUnavailable
            return min(self.next_change_us, self.coverage_until_us)
        return self.coverage_until_us


def identity(pin, query, point, mapping, lease):
    """Compare the complete canonical string, never a truncated index hash."""
    return canonical(dict(schema="a3-fixed-1", principal=asdict(pin.context.principal),
                          publisher=pin.acl.publisher, lineage=pin.acl.lineage, authority=pin.lineage,
                          data=pin.fence.lineage_id, scopes=pin.scopes, query=query.to_payload(),
                          valid="NOW" if lease.now_selector else to_us(point.valid_at),
                          tx="LATEST" if lease.latest else point.known_epoch,
                          mapping=None if mapping is None else asdict(mapping)))


def _encode(value):
    if isinstance(value, datetime):
        return to_us(value)
    raise TypeError("Unsupported proof value")


def _seal(store, pin, request_id, resources, payload, proof, deadline, latest_head=None):
    validate_identifier(request_id)
    now = store._now()
    pin.require(resources, now)
    user = pin.context.principal
    authority = Authority(user.tenant, user.principal_id, pin.fence.policy_epoch,
                          pin.fence.policy_epoch, tuple(sorted(resources)), pin.lineage)
    deadline = min(deadline, now + 30_000_000)
    record = dict(request=request_id, resources=authority.scope, scopes=pin.scopes,
                  policy_digest=pin.policy_digest, generation=authority.generation,
                  proof=proof, expires_us=min(deadline, pin.certify(now)), latest_head=latest_head)
    return store.seal(pin.fence, authority, "a3:" + digest(record), payload, binding=canonical(record),
                      ttl_seconds=30, authority_check=lambda: store._now() < record["expires_us"])


def _dependencies(result, facts):
    rows = result.evidence if isinstance(result, IssueCountResult) else result.rows
    resources = set()
    for row in rows:
        if not row.witnesses:
            raise ReadUnavailable
        for group in row.witnesses:
            path = group if isinstance(result, IssueResolverResult) else (group,)
            if isinstance(result, IssueResolverResult) and len(path) != 4:
                raise ReadUnavailable
            for atom in path:
                fact = facts.get(atom.fact)
                if fact is None or fact.witness() != atom:
                    raise ReadUnavailable
                resources.update(required_resources(fact))
    return resources


def fresh(store: ReleaseStore, principal, scopes, query, point, mapping, lease: Eligibility, request_id):
    """Trusted caller supplies authenticated identity, bound selectors and certified coverage lease.

    Returns private native verification material and a release receipt. Never send the native object.
    """
    reader = SqliteSnapshotReader if isinstance(query, ServiceOwnersQuery) else SqliteIssueSnapshotReader
    snapshot, fence = reader(store.ledger).snapshot_and_fence(tenant=principal.tenant, query=query, point=point)
    now = store._now()
    deadline = lease.deadline(point, snapshot.committed_epoch, now)
    with store.ledger.read_view(principal.tenant) as view:
        pin = acquire(view, principal, scopes, now)
    domain = canonical(query.to_payload())
    covered = tuple(sorted(c.key for c in pin.acl.certificates if domain in c.queries))
    actual = getattr(snapshot, "mapping", None)
    if pin.fence != fence or covered != pin.scopes or mapping != (actual.identity if actual else None):
        raise ReadUnavailable
    facts, sources = {}, {}
    for cert in pin.acl.certificates:
        for source_id, version, resource in cert.versions:
            sources.setdefault((source_id, version), []).append((cert.key, resource))
    for fact in snapshot.facts:
        if fact.key.tenant != principal.tenant or facts.setdefault(fact.key, fact) != fact:
            raise ReadUnavailable
        for source in (fact.source, *fact.additional_sources):
            bindings = sources.get((source.source_id, source.version), ())
            if len(bindings) != 1 or bindings[0][0] not in pin.scopes or bindings[0][1] != source.resource_id:
                raise ReadUnavailable
        if any(pin.decide(r, now) is Decision.INDETERMINATE for r in required_resources(fact)):
            raise ReadUnavailable
    native = evaluate(query, snapshot, pin.context, pin.acl.policy.allows, requested_point=point,
                      requested_snapshot_id=snapshot.snapshot_id, requested_mapping=mapping)
    if native.status != "exact":
        raise ReadUnavailable
    resources = _dependencies(native, facts)
    pin.require(resources, store._now())
    proof = dict(key=identity(pin, query, point, mapping, lease), schema="native-b0-1",
                 native=json.loads(json.dumps(asdict(native), default=_encode)))
    receipt = _seal(store, pin, request_id, resources, seal(native), proof, deadline,
                    snapshot.committed_epoch if lease.latest else None)
    return native, receipt


def authorized_claim(store, release_id, recipient):
    """For authenticated, non-streaming handoff. Complete only after receiver acknowledgement."""
    if recipient is None:
        raise ReadUnavailable
    return store.claim(release_id, recipient=recipient, authority_check=lambda: True)


def assess_candidate(maintenance, key, expected_native):
    """Private diagnostics only. Current A2 records cannot establish complete A1 eligibility.

    Compare the entire canonical native shape after B0, including order and multiplicity.
    Even an equal projection cannot establish guard completeness or compiler compatibility.
    """
    candidate = maintenance.lookup(expected_native.authorization.principal.tenant, key)
    if candidate is None:
        return "fresh_fallback"
    current = maintenance.reusable(expected_native.authorization.principal.tenant, key)
    if current != candidate:
        return "invalidated_bundle"
    if not isinstance(candidate.result, dict) or "native" not in candidate.result:
        return "incomplete_evidence"
    expected = json.loads(json.dumps(asdict(expected_native), default=_encode))
    if canonical(candidate.result["native"]) != canonical(expected):
        return "semantic_mismatch"
    return "incomplete_evidence"
