"""`open_high_priority` and `count_open_high_priority` v1.

Both templates evaluate one membership computation; Count is its cardinality
(TIDE §6.2: Count is the size of List's complete visible set), so List and Count
always share status, rows and witnesses.

Semantics (M1.3-01..05, M1.3-08; m1-semantic-decisions "Issue list and count"):

* Scope: the parameter is a Jira project or GitHub repository token. Only `issue`
  assertions of record kind ISSUE whose issue identity is in the scope's source
  instance are considered. Pull requests are never issue members.
* Membership predicate: `project = scope AND status ∈ OPEN_SET AND priority ∈
  HIGH_SET` (P-12: the research-approved canonical sets).
* Values resolve only through the pinned mapping: the value must be ``known``,
  the assertion's `mapping_revision` must equal the pinned revision, the native
  raw token must be in the mapping, and the mapping must agree with the asserted
  canonical value (P-13). Anything else leaves that predicate unresolved.
* Per assertion: a definitely false predicate excludes it; all predicates true
  makes it a member; otherwise it is undecidable. Observed-time assertions carry
  no effective-time claim and are undecidable.
* Grouping (P-14, UNRESOLVED; README P-14): this evaluator provisionally
  follows interpretation B and groups assertions by canonical issue id *before*
  deciding, including visible assertions that place an already-visible issue in
  a different project. Interpretation A (such assertions are not candidates)
  is kept as a separate regression expectation in the tests.
* Any undecidable visible assertion makes the result `insufficient_data`. An
  issue with both a member and an excluding assertion is a visible
  disagreement and also gives `insufficient_data`.
* Mapping: no pinned mapping gives `insufficient_data` (C-03). A mapping whose
  scope differs from the query scope is a mismatched pin and gives `unavailable`.
"""

from collections import defaultdict
from dataclasses import dataclass

from ..acl import PinnedPolicy
from ..canonical import fact_reference
from ..identity import EntityToken
from ..judgment import Abstain, Exact, Outcome, RowSupport, insufficient, unavailable
from ..schema import FactRecord, IssueFields, Packet, ValueObservation, WorkflowMappingInput
from ..visibility import VisibilityUnavailable, visible_facts

# P-12: research-approved canonical sets (M1.3-02 open status, M1.3-03 high priority).
OPEN_SET = frozenset({"OPEN"})
HIGH_SET = frozenset({"HIGH", "CRITICAL"})

MEMBER, EXCLUDED, UNDECIDABLE = "member", "excluded", "undecidable"


@dataclass(frozen=True, slots=True)
class MembershipResult:
    rows: list  # wire rows: {"issue_id", "witnesses": [[ref], ...]}
    trace: tuple
    support: tuple[RowSupport, ...] = ()


def _resolve(observation: ValueObservation, fact_revision: str | None, mapping: WorkflowMappingInput,
             table: dict[str, str], targets: frozenset[str]) -> bool | None:
    """True/False if the predicate is decided under the pinned mapping, None if unresolved."""
    if observation.state != "known" or fact_revision != mapping.revision:
        return None
    canonical = table.get(observation.raw)
    if canonical is None or canonical != observation.value:
        return None
    return canonical in targets


def classify(fact: FactRecord, scope: EntityToken, mapping: WorkflowMappingInput) -> str:
    fields: IssueFields = fact.fields
    if not fact.effective:
        return UNDECIDABLE
    if fields.project is not None and fields.project != scope:
        return EXCLUDED
    status = _resolve(fields.status, fields.mapping_revision, mapping, mapping.status_map(), OPEN_SET)
    priority = _resolve(fields.priority, fields.mapping_revision, mapping, mapping.priority_map(), HIGH_SET)
    if status is False or priority is False:
        return EXCLUDED
    if status is True and priority is True and fields.project == scope:
        return MEMBER
    return UNDECIDABLE


def evaluate_membership(packet: Packet, facts: tuple[FactRecord, ...], policy: PinnedPolicy) -> MembershipResult | Abstain:
    scope = packet.query.entity
    mapping = packet.mapping
    if mapping is not None and mapping.scope != scope:
        return unavailable("mapping_pin_scope_mismatch")

    in_source = [fact for fact in facts
                 if isinstance(fact.fields, IssueFields) and fact.fields.record_kind == "ISSUE"
                 and fact.fields.issue.source_instance == scope.source_instance]
    direct = [fact for fact in in_source
              if not fact.effective or fact.fields.project is None or fact.fields.project == scope]
    first = visible_facts(direct, packet.point, packet.committed_epoch, packet.principal, policy)
    if isinstance(first, VisibilityUnavailable):
        return unavailable(first.reason)
    visible_ids = {fact.fields.issue for fact in first.facts}
    direct_set = set(direct)
    elsewhere = [fact for fact in in_source if fact not in direct_set and fact.fields.issue in visible_ids]
    second = visible_facts(elsewhere, packet.point, packet.committed_epoch, packet.principal, policy)
    if isinstance(second, VisibilityUnavailable):
        return unavailable(second.reason)

    trace: tuple = (("hidden_candidates", len(first.hidden) + len(second.hidden)),)
    if not packet.complete:
        return insufficient("coverage_not_certified")
    if mapping is None:
        return insufficient("no_pinned_mapping")

    groups: dict[EntityToken, dict[str, list[FactRecord]]] = defaultdict(lambda: defaultdict(list))
    for fact in (*first.facts, *second.facts):
        groups[fact.fields.issue][classify(fact, scope, mapping)].append(fact)

    if any(group[UNDECIDABLE] for group in groups.values()):
        return insufficient("undecidable_visible_assertion")
    if any(group[MEMBER] and group[EXCLUDED] for group in groups.values()):
        return insufficient("visible_assertions_disagree")

    counterevidence = tuple(
        (issue.token, tuple(f.version_key for f in sorted(group[EXCLUDED], key=lambda f: f.version_key)))
        for issue, group in sorted(groups.items(), key=lambda item: item[0].token) if group[EXCLUDED]
    )
    support = tuple(
        RowSupport((issue.token,), tuple((f,) for f in sorted(group[MEMBER], key=lambda f: f.version_key)))
        for issue, group in sorted(groups.items(), key=lambda item: item[0].token) if group[MEMBER]
    )
    rows = [{"issue_id": item.row[0], "witnesses": [[fact_reference(f)] for (f,) in item.witnesses]}
            for item in support]
    return MembershipResult(rows, trace + (("authorized_counterevidence", counterevidence),), support)


def evaluate_list(packet: Packet, facts: tuple[FactRecord, ...], policy: PinnedPolicy) -> tuple[Outcome, tuple]:
    result = evaluate_membership(packet, facts, policy)
    if isinstance(result, Abstain):
        return result, ()
    return Exact({"rows": result.rows}, result.support), result.trace


def evaluate_count(packet: Packet, facts: tuple[FactRecord, ...], policy: PinnedPolicy) -> tuple[Outcome, tuple]:
    result = evaluate_membership(packet, facts, policy)
    if isinstance(result, Abstain):
        return result, ()
    return Exact({"visible_count": len(result.rows), "evidence": result.rows}, result.support), result.trace
