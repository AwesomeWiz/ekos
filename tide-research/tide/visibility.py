"""Shared bitemporal and resource visibility for fresh evaluation."""

from collections.abc import Callable, Iterable
from typing import TypeVar

from .model import AuthorizationContext, FactReference, SnapshotPoint, TemporalFact, TimeBasis

ReadPolicy = Callable[[AuthorizationContext, str], bool]
Fact = TypeVar("Fact", bound=TemporalFact)


class ReadUnavailable(RuntimeError):
    """The read cannot support an exact result."""


def required_resources(fact: TemporalFact) -> frozenset[str]:
    return frozenset((
        fact.resource_id, fact.source.resource_id, *fact.additional_resources,
        *(source.resource_id for source in fact.additional_sources),
    ))


def _can_read_fact(fact: TemporalFact, context: AuthorizationContext, can_read: ReadPolicy) -> bool:
    failed = False
    for resource in required_resources(fact):
        try:
            decision = can_read(context, resource)
        except Exception:
            failed = True
            continue
        if decision is False:
            return False
        if decision is not True:
            failed = True
    if failed:
        raise ReadUnavailable
    return True


def visible_versions(
    candidates: Iterable[Fact], point: SnapshotPoint, committed_epoch: int,
    context: AuthorizationContext, can_read: ReadPolicy,
) -> list[Fact]:
    """Resolve visibility before surfacing data-dependent integrity failures."""
    visible: dict[FactReference, Fact] = {}
    effective_keys: set[str] = set()
    for fact in candidates:
        if fact.key.tenant != context.principal.tenant:
            continue
        uncommitted = fact.tx_from > committed_epoch or (fact.tx_to is not None and fact.tx_to > committed_epoch)
        effective = fact.time_basis is TimeBasis.EFFECTIVE
        if not uncommitted and (
            not fact.known_at(point.known_epoch) or (effective and not fact.effective_at(point.valid_at))
        ):
            continue
        if not _can_read_fact(fact, context, can_read):
            continue
        existing = visible.get(fact.key)
        if uncommitted or (existing is not None and existing != fact):
            raise ReadUnavailable
        if existing is not None:
            continue
        if effective:
            if fact.key.fact_id in effective_keys:
                raise ReadUnavailable
            effective_keys.add(fact.key.fact_id)
        visible[fact.key] = fact
    return list(visible.values())
