"""Opt-in: evidence compilation and revocation reasoning over the 94 frozen AT01 packets.

Requires ``TIDE_AT01_PACKETS`` (the exported AT01 stdin document). The packets are
read only; every changed packet is an in-memory copy.

For every checkpoint:
* an exact result has complete evidence that reproduces its payload, and an
  abstention has none;
* for every resource an exact bundle depends on, the predicted effect of
  revoking it equals a fresh evaluation of the packet with that resource denied.
"""

import copy
import json
import os
from collections import Counter
from pathlib import Path

import pytest

from tide_oracle.compiler import compile_packets
from tide_oracle.evaluate import evaluate_packet
from tide_oracle.evidence import Completeness
from tide_oracle.invalidation import PolicyChange, Verdict, assess
from tide_oracle.judgment import Status
from tide_oracle.schema import parse_packet

pytestmark = pytest.mark.skipif(not os.environ.get("TIDE_AT01_PACKETS"), reason="set TIDE_AT01_PACKETS")


def _documents():
    return json.loads(Path(os.environ["TIDE_AT01_PACKETS"]).read_text(encoding="utf-8"))


def test_every_checkpoint_compiles_with_status_matched_completeness():
    documents = _documents()
    compiled = compile_packets(tuple(parse_packet(document) for document in documents))
    assert len(compiled) == 94
    statuses = Counter((evidence.status, evidence.completeness) for evidence in compiled.values())
    assert statuses == Counter({(Status.EXACT, Completeness.COMPLETE): 74,
                                (Status.INSUFFICIENT_DATA, Completeness.NONE): 16,
                                (Status.UNAVAILABLE, Completeness.NONE): 4}), statuses


def test_revocation_predictions_match_fresh_evaluation_on_all_checkpoints():
    verdicts = Counter()
    alternatives_kept = set()
    for document in _documents():
        packet = parse_packet(document)
        bundle = compile_packets((packet,))[packet.id].bundle
        if bundle is None:
            continue
        for resource in sorted({r for atom in bundle.atoms() for r in atom.resources}):
            impact = assess(bundle, PolicyChange(packet.tenant, revoked=frozenset({resource})))
            changed = copy.deepcopy(document)
            changed["policy"]["read_denies"] = sorted(set(changed["policy"]["read_denies"]) | {resource})
            fresh = evaluate_packet(parse_packet(changed)).wire()["result"]
            assert fresh == {"status": "exact", **impact.predicted_payload}, (packet.id, resource)
            verdicts[impact.verdict] += 1
            if impact.verdict is Verdict.STILL_SUPPORTED:
                alternatives_kept.add(packet.id)
    assert verdicts[Verdict.RESULT_CHANGED] > 0 and verdicts[Verdict.STILL_SUPPORTED] > 0, verdicts
    # the frozen alternative-witness cases keep their answer when one alternative is revoked
    assert {"ownership/two-witnesses/service_owners",
            "resolvers/two-resolving-commits-and-alternative-proofs/issue_resolvers"} <= alternatives_kept
