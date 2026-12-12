"""Selective invalidation reasoning over a compiled evidence draft (oracle reference).

``assess(bundle, change)`` states what one change can do to a compiled exact
result. It is the independent expectation that parity tests compare against
production matching and dirty-marking (C-11, O-12, owned by Arnold). It never
mutates or installs anything.

Verdicts:

* ``unaffected``: the result and its evidence are unchanged by the change.
* ``still_supported``: some witnesses are removed but every row keeps at least
  one authorized complete witness. The result rows (and Count) are unchanged;
  the stored evidence is no longer valid as it stands and must be pruned or
  rebuilt, because it would cite a removed witness.
* ``result_changed``: at least one row loses its last witness. The predicted
  payload is given.
* ``reevaluate``: the change may alter the result in a way the bundle cannot
  predict (an insert or update matching a guard, a grant, an unknown image, a
  mapping or coverage change, time outside the validity window). A fresh
  evaluation is required.

Predictions are made only for removals: revoking resources (C-06: a definitive
deny excludes the atom and every dependent witness) and deleting a version that
is a dependency. Removing visible facts from an exact answer cannot introduce an
undecidable value, a disagreement, an integrity failure or a new derivation, so
the surviving witnesses determine the new answer. The evidence property suite
checks every prediction against a fresh oracle evaluation.

``fences`` lists the read stamps a change moves independently of the verdict:
a policy change always moves the policy epoch, so A3 must revalidate even when
no witness is affected (C-06, C-17).
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Callable

from .evidence import EvidenceBundleDraft, FactRef, RowEvidence, WitnessAtom, render_payload
from .guards import guarded_relations, matches
from .schema import FactRecord


class Verdict(str, Enum):
    UNAFFECTED = "unaffected"
    STILL_SUPPORTED = "still_supported"
    RESULT_CHANGED = "result_changed"
    REEVALUATE = "reevaluate"


class Image(Enum):
    ABSENT = "absent"  # explicitly no record on this side (insert: old; delete: new)
    UNKNOWN = "unknown"  # the producer does not know this image (incomplete event)


@dataclass(frozen=True, slots=True)
class FactChange:
    tenant: str
    relation: str | None  # None only when both images are unknown
    old: FactRecord | Image
    new: FactRecord | Image

    def __post_init__(self) -> None:
        if self.old is Image.ABSENT and self.new is Image.ABSENT:
            raise ValueError("a fact change needs at least one image")
        for image in (self.old, self.new):
            if isinstance(image, FactRecord) and (image.tenant != self.tenant or image.relation != self.relation):
                raise ValueError("an image must match the change's tenant and relation")
        if self.relation is None and any(isinstance(image, FactRecord) for image in (self.old, self.new)):
            raise ValueError("a change with a known image must name its relation")


@dataclass(frozen=True, slots=True)
class PolicyChange:
    tenant: str
    revoked: frozenset[str] = frozenset()  # resources this principal can no longer read
    granted: frozenset[str] = frozenset()  # resources newly readable


@dataclass(frozen=True, slots=True)
class MappingChange:
    tenant: str
    scope: str  # the membership scope whose workflow mapping changed


@dataclass(frozen=True, slots=True)
class CoverageChange:
    tenant: str  # packet v1 has no partition identity, so coverage loss is tenant-wide (E-5)


@dataclass(frozen=True, slots=True)
class ValidTimeAdvance:
    to: datetime  # a later request instant for the same query (NOW-style reuse question)


Change = FactChange | PolicyChange | MappingChange | CoverageChange | ValidTimeAdvance


@dataclass(frozen=True, slots=True)
class Impact:
    verdict: Verdict
    reasons: tuple[str, ...]
    fences: tuple[str, ...] = ()
    removed_witnesses: int = 0
    lost_rows: tuple[tuple[str, ...], ...] = ()
    predicted_payload: dict | None = None  # set for every verdict except reevaluate

    @property
    def result_still_valid(self) -> bool | None:
        """True if the result rows stay correct, False if they change, None if unknown."""
        return {Verdict.UNAFFECTED: True, Verdict.STILL_SUPPORTED: True,
                Verdict.RESULT_CHANGED: False, Verdict.REEVALUATE: None}[self.verdict]

    @property
    def evidence_still_valid(self) -> bool | None:
        return {Verdict.UNAFFECTED: True, Verdict.STILL_SUPPORTED: False,
                Verdict.RESULT_CHANGED: False, Verdict.REEVALUATE: None}[self.verdict]


def _unaffected(bundle: EvidenceBundleDraft, reason: str, fences: tuple[str, ...] = ()) -> Impact:
    return Impact(Verdict.UNAFFECTED, (reason,), fences, predicted_payload=bundle.payload)


def _reevaluate(reasons: tuple[str, ...], fences: tuple[str, ...] = ()) -> Impact:
    return Impact(Verdict.REEVALUATE, reasons, fences)


def _remove(bundle: EvidenceBundleDraft, removed: Callable[[WitnessAtom], bool], reason: str,
            fences: tuple[str, ...] = ()) -> Impact:
    rows, lost, removed_count = [], [], 0
    for row in bundle.rows:
        kept = tuple(witness for witness in row.witnesses if not any(removed(atom) for atom in witness))
        removed_count += len(row.witnesses) - len(kept)
        if kept:
            rows.append(RowEvidence(row.row, kept))
        else:
            lost.append(row.row)
    if removed_count == 0:
        return _unaffected(bundle, "no_witness_depends_on_change", fences)
    verdict = Verdict.RESULT_CHANGED if lost else Verdict.STILL_SUPPORTED
    return Impact(verdict, (reason,), fences, removed_count, tuple(lost),
                  render_payload(bundle.template, tuple(rows)))


def _fact_change(bundle: EvidenceBundleDraft, change: FactChange) -> Impact:
    if Image.UNKNOWN in (change.old, change.new):
        if change.relation is None:
            return _reevaluate(("unknown_image_tenant_scope",))
        if change.relation in guarded_relations(bundle.guards):
            return _reevaluate(("unknown_image_relation_scope",))
        return _unaffected(bundle, "relation_not_guarded")

    old = change.old if isinstance(change.old, FactRecord) else None
    new = change.new if isinstance(change.new, FactRecord) else None
    dependency = None
    if old is not None:
        key = FactRef(*old.version_key)
        if any(atom.fact == key and atom.relation == old.relation for atom in bundle.atoms()):
            dependency = key
    guard_hit = any(matches(guard, image) for guard in bundle.guards for image in (old, new) if image is not None)

    if new is None and dependency is not None:  # deletion of a version that supports the answer
        return _remove(bundle, lambda atom: atom.fact == dependency and atom.relation == old.relation,
                       "dependency_deleted")
    reasons = tuple(reason for reason, hit in (("record_dependency", dependency is not None),
                                               ("guard_match", guard_hit)) if hit)
    return _reevaluate(reasons) if reasons else _unaffected(bundle, "no_dependency_or_guard_match")


def assess(bundle: EvidenceBundleDraft, change: Change) -> Impact:
    if isinstance(change, ValidTimeAdvance):
        if change.to < bundle.resolution_valid_at:
            return _reevaluate(("before_resolution_instant",))
        if bundle.expires_at is not None and change.to >= bundle.expires_at:
            return _reevaluate(("valid_time_boundary_reached",))
        return _unaffected(bundle, "within_valid_time_window")

    if change.tenant != bundle.tenant:
        return _unaffected(bundle, "other_tenant")
    if isinstance(change, FactChange):
        return _fact_change(bundle, change)
    if isinstance(change, PolicyChange):
        fences = ("policy_epoch",)
        if change.granted:
            return _reevaluate(("grant_may_reveal_evidence",), fences)
        return _remove(bundle, lambda atom: bool(atom.resources & change.revoked), "resource_revoked", fences)
    if isinstance(change, MappingChange):
        if bundle.key.semantic_mapping_ref is not None and dict(bundle.key.canonical_params).get("project_id") == change.scope:
            return _reevaluate(("pinned_mapping_changed",), ("mapping",))
        return _unaffected(bundle, "mapping_not_pinned_by_bundle")
    if isinstance(change, CoverageChange):
        return _reevaluate(("coverage_changed",), ("coverage",))
    raise TypeError(f"unsupported change {type(change).__name__}")
