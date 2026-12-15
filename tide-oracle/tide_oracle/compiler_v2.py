"""Evidence compilation under the draft C-08 v2 policy model (D4.2b, in-process only).

The v1 evidence draft is built by the shared ``compiler.compile_judgment`` from
the v2 judgment, with the view's policy epoch. Nothing in the v1 draft changes
shape. The draft is paired with an internal ``PolicyAuthorityRef`` (lineage,
epoch, authorization time, scope ids, earliest scope expiry). Whether lineage
belongs in the shared key or bundle (C-13, C-14) is UNRESOLVED, so the record
stays beside the draft rather than inside it, and the policy-coverage expiry is
never merged into the valid-time ``expires_at`` (C-12).

Guards (C-09) and the valid-time boundary are computed exactly as for v1: they
depend on the bound query and on every guard-matching version, never on
authorization, so the four provisional membership guards are untouched.
"""

from collections.abc import Callable
from dataclasses import dataclass

from .bindings_v2 import BindingSet
from .compiler import EvidenceLimits, compile_judgment
from .evaluate_v2 import evaluate_packet_v2
from .evidence import CompiledEvidence
from .policy_v2 import AuthorityPin, PolicyAuthorityRef, PolicyViewV2, Scope, authority_ref
from .schema import Packet


@dataclass(frozen=True, slots=True)
class CompiledEvidenceV2:
    evidence: CompiledEvidence
    authority: PolicyAuthorityRef

    def to_dict(self) -> dict:
        return {**self.evidence.to_dict(), "policy_authority": self.authority.to_dict()}


def compile_packet_v2(packet: Packet, view: PolicyViewV2, bindings: BindingSet, *,
                      expired: Callable[[Scope], bool], pin: AuthorityPin | None = None,
                      limits: EvidenceLimits = EvidenceLimits()) -> CompiledEvidenceV2:
    judgment = evaluate_packet_v2(packet, view, bindings, expired=expired, pin=pin)
    evidence = compile_judgment(packet, judgment, limits, policy_epoch=view.policy_epoch)
    return CompiledEvidenceV2(evidence, authority_ref(view))
