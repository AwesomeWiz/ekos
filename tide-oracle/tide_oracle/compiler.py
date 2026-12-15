"""Independent evidence compilation (oracle reference for A1 ``build``; TIDE §8.1).

``compile_packet`` evaluates one packet with this oracle's own evaluator and, if
the result is exact, assembles a complete ``EvidenceBundleDraft`` from the
judgment's internal support. No B0 result, evaluator or compiler is used.

Steps for an exact result:

1. Convert every row's complete witnesses into atoms (fact version, primary and
   additional source versions, required resources). All alternatives are kept;
   nothing is selected, truncated or merged.
2. Check losslessness: the draft must reproduce the exact wire payload
   byte-for-byte (``render_payload``). A mismatch is an internal error.
3. Apply the caller's optional evidence limits. Exceeding a limit never
   truncates: the result stays exact, the evidence is reported ``incomplete``
   and no draft is offered (C-15: "oversized evidence is bypassed as a whole").
   No numeric limit is approved, so the default is no limit (O-9).
4. Generate guards from the bound query alone (``guards.conservative_guards``).
5. Compute the next possible valid-time boundary (C-12) over every fact version
   in the tenant that matches a guard, is known at the read epoch and has an
   effective time basis. Hidden, denied and currently invalid versions are
   included on purpose: a later start can add a row or a witness to an empty
   or non-empty answer.
6. Record dependencies: the union of the fact versions and the source versions
   of every atom of every alternative witness (C-10, O-16).

Persistence, installation, fencing and state transitions are not performed here
(TIDE-ADR-04, C-16: Arnold owns the unit of work; A3 seals dispatch).
"""

from dataclasses import dataclass

from .canonical import canonical_json
from .evaluate import evaluate_packet
from .evidence import (WITNESS_RELATIONS, CanonicalKey, CompiledEvidence, Completeness, CoverageRef,
                       EvidenceBundleDraft, RowEvidence, WitnessAtom, render_payload)
from .guards import conservative_guards, matches
from .judgment import Abstain, Exact, Judgment, Status
from .materialize import materialize
from .schema import Packet


class EvidenceCompilationError(RuntimeError):
    """The oracle's own support does not reproduce its exact payload (an internal defect)."""


@dataclass(frozen=True, slots=True)
class EvidenceLimits:
    """Optional caller-supplied ceilings. ``None`` means unbounded (no numeric default is approved)."""

    max_witnesses: int | None = None
    max_atoms: int | None = None

    def exceeded(self, witnesses: int, atoms: int) -> bool:
        return ((self.max_witnesses is not None and witnesses > self.max_witnesses)
                or (self.max_atoms is not None and atoms > self.max_atoms))


def _rows(packet: Packet, outcome: Exact) -> tuple[RowEvidence, ...]:
    relations = WITNESS_RELATIONS[packet.query.template]
    rows = []
    for support in outcome.support:
        witnesses = tuple(tuple(WitnessAtom.of(record) for record in witness) for witness in support.witnesses)
        if not witnesses or any(tuple(atom.relation for atom in witness) != relations for witness in witnesses):
            raise EvidenceCompilationError(f"{packet.id}: row {support.row} has no complete witness in join order")
        rows.append(RowEvidence(support.row, witnesses))
    return tuple(rows)


def next_valid_boundary(packet: Packet, guards) -> object:
    """Earliest valid-time start or end after ``t`` among guard-relevant versions known at ``k``."""
    t, k = packet.point.valid_at, packet.point.known_epoch
    boundaries = set()
    for fact in materialize(packet):
        if fact.tenant != packet.tenant or not fact.effective or not fact.tx.contains(k):
            continue
        if not any(matches(guard, fact) for guard in guards):
            continue
        boundaries.update(instant for instant in (fact.valid.start, fact.valid.end)
                          if instant is not None and instant > t)
    return min(boundaries) if boundaries else None


def compile_packet(packet: Packet, limits: EvidenceLimits = EvidenceLimits()) -> CompiledEvidence:
    return compile_judgment(packet, evaluate_packet(packet), limits, policy_epoch=packet.policy_epoch)


def compile_judgment(packet: Packet, judgment: Judgment, limits: EvidenceLimits = EvidenceLimits(), *,
                     policy_epoch: int) -> CompiledEvidence:
    """Steps 1-6 over an already evaluated judgment of ``packet``.

    ``policy_epoch`` is the epoch of the policy view the judgment was evaluated under. The v1 wrapper above
    passes the packet's own epoch; another policy model passes the epoch of its view.
    """
    outcome = judgment.outcome
    if isinstance(outcome, Abstain):
        return CompiledEvidence(packet.id, outcome.status, Completeness.NONE, outcome.reason, None)

    template = packet.query.template
    rows = _rows(packet, outcome)
    if canonical_json(render_payload(template, rows)) != canonical_json(outcome.payload):
        raise EvidenceCompilationError(f"{packet.id}: witness support does not reproduce the exact payload")
    atoms = tuple(atom for row in rows for witness in row.witnesses for atom in witness)
    if limits.exceeded(sum(len(row.witnesses) for row in rows), len(atoms)):
        return CompiledEvidence(packet.id, Status.EXACT, Completeness.INCOMPLETE, "evidence_budget_exceeded", None)

    guards = conservative_guards(packet.query, packet.tenant)
    context = judgment.context
    mapping = context["mapping"]
    key = CanonicalKey(
        tenant=packet.tenant, principal_id=packet.principal.principal_id, template_id=template,
        template_version=packet.query.template_version,
        canonical_params=((packet.query.parameter, packet.query.value),),
        valid_mode="fixed", fixed_t=packet.point.valid_at, tx_mode="fixed", fixed_s=packet.point.known_epoch,
        semantic_mapping_ref=None if mapping is None else (mapping["revision"], mapping["digest"]),
    )
    bundle = EvidenceBundleDraft(
        key=key,
        payload=outcome.payload,
        rows=rows,
        context=context,
        committed_epoch=packet.committed_epoch,
        compile_epoch=packet.committed_epoch,
        last_validated_epoch=packet.committed_epoch,
        policy_epoch=policy_epoch,
        coverage=CoverageRef(packet.tenant, packet.query.value, packet.snapshot_label,
                             packet.point.valid_at, packet.point.known_epoch, "certified"),
        resolution_valid_at=packet.point.valid_at,
        expires_at=next_valid_boundary(packet, guards),
        record_dependencies=tuple(sorted({atom.fact for atom in atoms})),
        source_dependencies=tuple(sorted({source for atom in atoms for source in atom.sources})),
        guards=guards,
    )
    return CompiledEvidence(packet.id, Status.EXACT, Completeness.COMPLETE, None, bundle)


def compile_packets(packets: tuple[Packet, ...], limits: EvidenceLimits = EvidenceLimits()) -> dict[str, CompiledEvidence]:
    return {packet.id: compile_packet(packet, limits) for packet in packets}
