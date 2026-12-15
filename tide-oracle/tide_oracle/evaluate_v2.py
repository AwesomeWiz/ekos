"""In-process evaluation under the draft C-08 v2 policy model (D4.2b).

There is no v2 wire parser: the envelope is unresolved. A caller supplies

* a v1-shaped ``Packet`` that carries the data only: its ``policy`` must be
  ``null`` so that two policy views can never be combined;
* a parsed ``PolicyViewV2``;
* a ``BindingSet`` for the view's tenant;
* an explicit expiry judgment (no default exists; the proposal does not name
  the comparison instant);
* optionally an ``AuthorityPin``.

Preconditions, all refusals (``OracleInputError`` / ``AuthorityMismatch``), in
this order:

1. ``packet.policy`` is null (oracle-internal guard).
2. Tenant and principal equal the view's (TIDE §6.2: tenant equality is
   mandatory; the view is pinned to one principal).
3. ``packet.policy_epoch`` equals the view's epoch. PROVISIONAL: where the epoch
   lives in a v2 envelope is unresolved; requiring agreement refuses rather than
   choosing one.
4. The bindings belong to the view's tenant and satisfy the provisional "must
   agree" rule over every materialized version (``bindings_v2``).
5. The optional authority pin matches (``policy_v2.check_authority``).

Then evaluation is the v1 evaluation with ``PinnedPolicyV2`` in place of the v1
policy: the same committed-head check, the same template evaluators, the same
visibility steps (a definitive DENY hides a fact; an INDETERMINATE decision
makes the read ``unavailable``, as in proposed C-06). The failure order of the
v1 evaluator (P-17, provisional and unresolved) is inherited unchanged and is
not decided here.

The exact context keeps the v1 shape. Its ``policy_epoch`` is the view's (equal
to the packet's by precondition 3). Whether a v2 context should also name the
lineage is UNRESOLVED, so it does not.
"""

from collections.abc import Callable

from .bindings_v2 import BindingSet, check_bindings
from .canonical import exact_context, mapping_identity
from .errors import OracleInputError
from .evaluate import _EVALUATORS
from .judgment import Exact, Judgment, unavailable
from .materialize import materialize
from .policy_v2 import AuthorityPin, PinnedPolicyV2, PolicyViewV2, Scope, check_authority
from .schema import Packet
from .templates import MEMBERSHIP_TEMPLATES


def check_inputs(packet: Packet, view: PolicyViewV2, bindings: BindingSet, pin: AuthorityPin | None) -> None:
    """Preconditions 1-5 above. Raises; returns nothing."""
    if packet.policy is not None:
        raise OracleInputError("packet.policy", "a v2 evaluation takes its policy from the v2 view; must be null")
    if packet.principal != view.principal:
        raise OracleInputError("packet.principal", "tenant or principal differs from the v2 policy view")
    if packet.policy_epoch != view.policy_epoch:
        raise OracleInputError("packet.policy_epoch", "differs from the v2 policy view's epoch")
    if bindings.tenant_id != view.tenant_id:
        raise OracleInputError("resource_bindings", "bindings belong to another tenant")
    check_bindings(bindings, materialize(packet))
    check_authority(view, pin)


def evaluate_packet_v2(packet: Packet, view: PolicyViewV2, bindings: BindingSet, *,
                       expired: Callable[[Scope], bool], pin: AuthorityPin | None = None) -> Judgment:
    check_inputs(packet, view, bindings, pin)
    if not packet.point.within_head(packet.committed_epoch):
        return Judgment(packet.id, unavailable("read_point_after_committed_head"))

    policy = PinnedPolicyV2(view, expired)
    outcome, trace = _EVALUATORS[packet.query.template](packet, materialize(packet), policy)
    if not isinstance(outcome, Exact):
        return Judgment(packet.id, outcome, None, trace)
    mapping = mapping_identity(packet) if packet.query.template in MEMBERSHIP_TEMPLATES else None
    return Judgment(packet.id, outcome, exact_context(packet, mapping), trace)
