"""Bitemporal and authorization visibility of candidate fact versions.

Given candidate facts, a read point ``(t, k)``, the committed head ``h``, the
principal and its pinned policy, decide which fact versions are visible, or that
no exact answer can be supported (``unavailable``).

The algorithm is written as whole-set steps so the outcome cannot depend on the
order of candidates:

1. Tenant equality: facts of another tenant are never candidates.
2. A version whose transaction interval names an epoch after ``h`` is
   *uncommitted*. Committed versions are relevant only if known at ``k``
   (``tx_from <= k < tx_to``) and, for effective-time facts, valid at ``t``
   (``valid_from <= t < valid_to``). Observed-time facts carry no valid-time
   claim and are not filtered on valid time.
3. Authorization of every relevant or uncommitted version. A definitive deny
   hides the version. An indeterminate decision makes the read unavailable.
4. A readable uncommitted version makes the read unavailable: the snapshot
   cannot certify it.
5. Readable copies sharing a version identity must be identical; identical
   copies (duplicate delivery) collapse, conflicting copies make the read
   unavailable.
6. At most one visible effective version per logical fact (``fact_id``); two
   make the read unavailable (overlapping effective versions).

Hidden versions are recorded only in an internal trace and are never part of the
canonical output.
"""

from collections import defaultdict
from dataclasses import dataclass

from .acl import Decision, PinnedPolicy, fact_decision
from .identity import Principal
from .schema import FactRecord
from .temporal import Point


@dataclass(frozen=True, slots=True)
class HiddenFact:
    version_key: tuple[str, str, str]
    reason: str  # other_tenant | not_known_at_point | not_valid_at_point | denied


@dataclass(frozen=True, slots=True)
class Visible:
    facts: tuple[FactRecord, ...]  # canonical order by version identity
    hidden: tuple[HiddenFact, ...]  # internal trace only


@dataclass(frozen=True, slots=True)
class VisibilityUnavailable:
    reason: str  # acl_indeterminate | uncommitted_version | conflicting_version_copies | overlapping_effective_versions


def _relevance(fact: FactRecord, point: Point, head: int) -> str:
    """Return 'uncommitted', 'relevant', or the reason the version is out of scope."""
    if fact.tx.references_uncommitted(head):
        return "uncommitted"
    if not fact.tx.contains(point.known_epoch):
        return "not_known_at_point"
    if fact.effective and not fact.valid.contains(point.valid_at):
        return "not_valid_at_point"
    return "relevant"


def visible_facts(
    candidates: tuple[FactRecord, ...] | list[FactRecord],
    point: Point,
    committed_head: int,
    principal: Principal,
    policy: PinnedPolicy,
) -> Visible | VisibilityUnavailable:
    hidden: list[HiddenFact] = []
    readable: list[tuple[FactRecord, bool]] = []  # (fact, uncommitted)
    indeterminate = False

    for fact in candidates:
        if fact.tenant != principal.tenant:
            hidden.append(HiddenFact(fact.version_key, "other_tenant"))
            continue
        relevance = _relevance(fact, point, committed_head)
        if relevance not in ("relevant", "uncommitted"):
            hidden.append(HiddenFact(fact.version_key, relevance))
            continue
        decision = fact_decision(policy, principal, fact)
        if decision is Decision.DENY:
            hidden.append(HiddenFact(fact.version_key, "denied"))
        elif decision is Decision.INDETERMINATE:
            indeterminate = True
        else:
            readable.append((fact, relevance == "uncommitted"))

    if indeterminate:
        return VisibilityUnavailable("acl_indeterminate")
    if any(uncommitted for _, uncommitted in readable):
        return VisibilityUnavailable("uncommitted_version")

    copies: dict[tuple[str, str, str], set[FactRecord]] = defaultdict(set)
    for fact, _ in readable:
        copies[fact.version_key].add(fact)
    if any(len(group) > 1 for group in copies.values()):
        return VisibilityUnavailable("conflicting_version_copies")

    effective_versions: dict[tuple[str, str], set[str]] = defaultdict(set)
    for (tenant, fact_id, version), group in copies.items():
        if next(iter(group)).effective:
            effective_versions[tenant, fact_id].add(version)
    if any(len(versions) > 1 for versions in effective_versions.values()):
        return VisibilityUnavailable("overlapping_effective_versions")

    facts = tuple(next(iter(copies[key])) for key in sorted(copies))
    return Visible(facts, tuple(sorted(hidden, key=lambda item: (item.version_key, item.reason))))
