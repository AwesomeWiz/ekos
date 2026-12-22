"""Source-qualified coverage registry and completeness assessment (Q-C1 reference component, NOT a contract).

Status: proposal ``coverage-registry-proposal-v0``. It is deliberately NOT wired into the ledger, the readers
or ``install``: partition identity (Q-C1), certificate identity (Q-C2) and who computes the required set (Q-C3)
are unresolved shared contracts (R-5; Abhishikth and Arnold). This module fixes the *safety rules* that must
hold under any outcome, with every candidate partition dimension explicit, so that the decision can be made on
tested behaviour rather than prose:

1. A partition is identified by tenant, provider, source instance, provider-native scope (an immutable native
   identifier, never a display name), relation and partition key. ``<unscoped>`` and ``*`` are partition keys
   *within one scope*: ``*`` means "the whole relation as seen by this scope", never the whole tenant.
2. A certificate counts only for the exact partition it names (or the ``*`` partition of the same scope). A
   certificate of another source instance or scope never counts, even with the same native identifiers.
3. Absence of a certificate is MISSING, never empty. An incomplete visible certificate dominates. A query is
   CERTIFIED only when every required partition is certified: one fully covered source does not make a
   multi-source query complete.
4. A certificate must be visible at the known epoch, cover the valid instant, start no later than the scope's
   continuous observation period allows, match the expected mapping identity and authority lineage, and not be
   withdrawn. Anything else is reported, never ignored.
5. Only a CERTIFIED assessment may support certified absence (exact empty) or guarded-reuse eligibility, and
   reuse also requires the coverage generation recorded at install to be the current one.

Lifecycle helpers model the distinguishing cases (rename, transfer, withdrawal, connector replacement,
credential rotation) without inventing provider semantics: rename keeps identity; transfer, withdrawal and
replacement withdraw certificates and require new certification; credential rotation changes nothing here.
"""

from dataclasses import dataclass, field, replace
from enum import StrEnum

from .model import validate_identifier

REGISTRY_VERSION = "coverage-registry-proposal-v0"
UNSCOPED = "<unscoped>"
WHOLE = "*"

# Dimensions and their contract status (Q-C1). "decided" means an approved shared contract already fixes it;
# "proposed" means this module assumes it pending owner decision. Nothing here is decided by this module.
DIMENSIONS = {
    "tenant": "decided (C-02, C-16)",
    "provider": "proposed (Q-C1; github-source-v1 carries it in the source instance key)",
    "source_instance": "proposed (Q-C1; Arnold R-5 amendment)",
    "native_scope": "proposed (Q-C1; registry partition definitions, Abhishikth)",
    "relation": "decided (C-05)",
    "partition_key": "decided (C-05) within a scope; scope-qualification proposed",
    "valid_interval": "approved as implemented on phase-2-arnold only (R-8, unapproved row)",
    "observed_since": "proposed (R-8 amendment, migration 0008)",
    "tx_visibility": "decided (C-05)",
    "mapping_identity": "decided for List/Count (C-03); scope in key open (K-1c)",
    "coverage_generation": "decided (C-16 fence)",
    "authority_lineage": "proposed (N-1)",
}


@dataclass(frozen=True, slots=True, order=True)
class Scope:
    tenant: str
    provider: str
    source_instance: str
    native_scope: str            # immutable provider-native id (e.g. repository node id, Jira project id)

    def __post_init__(self):
        for value in (self.tenant, self.provider, self.source_instance, self.native_scope):
            validate_identifier(value)   # no format is imposed: the identity schema is Abhishikth's (Q-C1)


@dataclass(frozen=True, slots=True, order=True)
class Partition:
    scope: Scope
    relation: str
    key: str

    def __post_init__(self):
        validate_identifier(self.relation)
        validate_identifier(self.key)

    @property
    def identity(self) -> tuple[str, ...]:
        s = self.scope
        return (s.tenant, s.provider, s.source_instance, s.native_scope, self.relation, self.key)


@dataclass(frozen=True, slots=True)
class Certificate:
    partition: Partition
    complete: bool
    generation: int
    tx_from: int
    tx_to: int | None = None
    valid_from: int | None = None             # µs UTC, None = unbounded
    valid_to: int | None = None
    observed_since: int | None = None         # start of the scope's continuous observation (R-8 amendment)
    history_attested: bool = False            # adapter attests history before observed_since
    mapping: tuple[str, str] | None = None    # (revision, digest)
    authority_lineage: str | None = None
    withdrawn: bool = False
    reason: str = ""

    def visible(self, known_epoch: int) -> bool:
        return self.tx_from <= known_epoch and (self.tx_to is None or known_epoch < self.tx_to)

    def covers(self, valid_at: int) -> bool:
        return ((self.valid_from is None or self.valid_from <= valid_at)
                and (self.valid_to is None or valid_at < self.valid_to))


class Finding(StrEnum):
    MISSING = "missing"                       # no certificate for the partition: unknown, never empty
    INCOMPLETE = "incomplete"                 # a visible certificate says incomplete (dominates)
    OUTSIDE_INTERVAL = "outside_interval"     # silent at the valid instant
    BEFORE_OBSERVATION = "before_observation" # instant precedes the continuous observation period
    MAPPING_MISMATCH = "mapping_mismatch"
    LINEAGE_MISMATCH = "lineage_mismatch"
    WITHDRAWN = "withdrawn"


class Status(StrEnum):
    CERTIFIED = "certified"
    UNCERTIFIED = "uncertified"


@dataclass(frozen=True, slots=True)
class Requirement:
    partitions: tuple[Partition, ...]
    valid_at: int
    known_epoch: int
    mapping: tuple[str, str] | None = None
    authority_lineage: str | None = None

    def __post_init__(self):
        if not self.partitions:
            raise ValueError("A requirement names at least one partition; an empty set certifies nothing.")
        if len({p.scope.tenant for p in self.partitions}) != 1:
            raise ValueError("A requirement belongs to one tenant.")


@dataclass(frozen=True, slots=True)
class Assessment:
    status: Status
    findings: tuple[tuple[Partition, Finding], ...]
    relied_on: tuple[Certificate, ...]
    version: str = REGISTRY_VERSION

    @property
    def certified_absence_allowed(self) -> bool:
        return self.status is Status.CERTIFIED


def _candidates(partition: Partition, certificates) -> list[Certificate]:
    """Certificates that speak for ``partition``: same scope and relation, key equal or the scope's ``*``."""
    return [c for c in certificates if c.partition.scope == partition.scope
            and c.partition.relation == partition.relation and c.partition.key in (partition.key, WHOLE)]


def assess(requirement: Requirement, certificates) -> Assessment:
    findings, relied = [], []
    for partition in sorted(set(requirement.partitions)):
        visible = [c for c in _candidates(partition, certificates) if c.visible(requirement.known_epoch)]
        live = [c for c in visible if not c.withdrawn]
        if not live:
            findings.append((partition, Finding.WITHDRAWN if visible else Finding.MISSING))
            continue
        problems = []
        for c in live:
            if not c.complete:
                problems.append(Finding.INCOMPLETE)
            elif not c.covers(requirement.valid_at):
                problems.append(Finding.OUTSIDE_INTERVAL)
            elif (c.observed_since is not None and not c.history_attested
                  and requirement.valid_at < c.observed_since):
                problems.append(Finding.BEFORE_OBSERVATION)
            elif requirement.mapping is not None and c.mapping != requirement.mapping:
                problems.append(Finding.MAPPING_MISMATCH)
            elif requirement.authority_lineage is not None and c.authority_lineage != requirement.authority_lineage:
                problems.append(Finding.LINEAGE_MISMATCH)
        if problems:
            findings.extend((partition, p) for p in sorted(set(problems)))
        else:
            relied.extend(live)
    status = Status.UNCERTIFIED if findings else Status.CERTIFIED
    return Assessment(status, tuple(findings), tuple(sorted(set(relied), key=lambda c: (c.partition, c.tx_from))))


def eligible_for_guarded_reuse(assessment: Assessment, *, recorded_generation: int, current_generation: int) -> bool:
    """Reuse needs a CERTIFIED assessment AND an unchanged coverage generation since install."""
    return assessment.status is Status.CERTIFIED and recorded_generation == current_generation


@dataclass
class Registry:
    """In-memory model of scope registration and certificate lifecycle for distinguishing tests."""

    scopes: dict[Scope, set[tuple[str, str]]] = field(default_factory=dict)
    names: dict[Scope, str] = field(default_factory=dict)        # display names: never identity
    certificates: list[Certificate] = field(default_factory=list)
    epoch: int = 0
    generation: int = 0

    def _tick(self, coverage_changed: bool = True) -> int:
        self.epoch += 1
        if coverage_changed:
            self.generation += 1
        return self.epoch

    def register(self, scope: Scope, partitions, display_name: str | None = None) -> int:
        if scope in self.scopes:
            raise ValueError("The scope is already registered.")
        parts = {(r, k) for r, k in partitions}
        if not parts:
            raise ValueError("A scope registers at least one partition.")
        self.scopes[scope] = parts
        self.names[scope] = display_name or scope.native_scope
        epoch = self._tick()
        for relation, key in sorted(parts):     # registered, never reconciled: explicitly incomplete
            self.certificates.append(Certificate(Partition(scope, relation, key), False, self.generation, epoch,
                                                 reason="never reconciled"))
        return epoch

    def _close(self, scope: Scope, epoch: int, *, withdrawn: bool = False, reason: str = "") -> None:
        open_ = [i for i, c in enumerate(self.certificates) if c.partition.scope == scope and c.tx_to is None]
        for i in open_:                  # indices taken first: the list grows below
            c = self.certificates[i]
            self.certificates[i] = replace(c, tx_to=epoch)
            if withdrawn:
                self.certificates.append(replace(c, tx_from=epoch, tx_to=None, withdrawn=True, reason=reason))

    def certify(self, scope: Scope, *, complete: bool = True, valid_from=None, valid_to=None, observed_since=None,
                history_attested=False, mapping=None, authority_lineage=None, only=None) -> int:
        if scope not in self.scopes:
            raise ValueError("Unknown scope.")
        epoch = self._tick()
        self._close(scope, epoch)
        for relation, key in sorted(self.scopes[scope]):
            covered = complete and (only is None or (relation, key) in only)
            self.certificates.append(Certificate(Partition(scope, relation, key), covered, self.generation, epoch,
                                                 None, valid_from, valid_to, observed_since, history_attested,
                                                 mapping, authority_lineage,
                                                 reason="" if covered else "partial synchronization"))
        return epoch

    def rename(self, scope: Scope, display_name: str) -> int:
        """A provider rename changes only the display name; identity, certificates and generation stay."""
        self.names[scope] = display_name
        return self._tick(coverage_changed=False)

    def withdraw(self, scope: Scope, reason: str = "source withdrawn") -> int:
        epoch = self._tick()
        self._close(scope, epoch, withdrawn=True, reason=reason)
        self.scopes.pop(scope)
        return epoch

    def transfer(self, scope: Scope, to_source_instance: str, to_provider: str | None = None) -> Scope:
        """A native scope moved to another source instance: the old scope is withdrawn, the new one starts
        uncertified. Certificates are never carried across source instances."""
        target = Scope(scope.tenant, to_provider or scope.provider, to_source_instance, scope.native_scope)
        parts = self.scopes[scope]
        self.withdraw(scope, f"transferred to {to_source_instance}")
        self.register(target, parts, self.names.get(scope))
        return target

    def replace_connector(self, old: Scope, new_source_instance: str) -> Scope:
        """A replacement connector is a new source instance: no inheritance of certificates."""
        return self.transfer(old, new_source_instance)

    def rotate_credentials(self, scope: Scope) -> int:
        """Credentials are not part of identity. Rotation changes nothing until a reconciliation under the
        new credential reports what it can actually see (a narrower view is then partial coverage)."""
        if scope not in self.scopes:
            raise ValueError("Unknown scope.")
        return self._tick(coverage_changed=False)
