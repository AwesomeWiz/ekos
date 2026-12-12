"""Run the AT01 fresh matrix. Unconfigured external lanes are explicitly skipped."""

import json
import os
from dataclasses import replace
from importlib import import_module
from pathlib import Path

import pytest

from at01_harness import checkpoints, compare_oracle, run_checkpoint, synthetic_policy, synthetic_store


LANES = {
    "synthetic-store/synthetic-policy": (),
    "real-store/synthetic-policy": ("STORE",),
    "synthetic-store/real-policy": ("POLICY",),
    "real-store/real-policy": ("STORE", "POLICY"),
    "independent-oracle": ("ORACLE",),
}


def _adapter(spec):
    module, separator, name = spec.partition(":")
    if not separator or not module or not name:
        raise ValueError("AT01 adapter must be a module:callable")
    adapter = getattr(import_module(module), name)
    if not callable(adapter):
        raise TypeError("Configured AT01 adapter is not callable")
    return adapter


@pytest.fixture(scope="module")
def corpus():
    return checkpoints()


@pytest.mark.parametrize("lane", LANES)
def test_at01_lane(lane, corpus):
    required = LANES[lane]
    configured = {name: os.environ.get(f"TIDE_AT01_{name}") for name in ("STORE", "POLICY", "ORACLE")}
    missing = [f"TIDE_AT01_{name}" for name in required if not configured[name]]
    if missing:
        message = f"{lane} blocked: set {', '.join(missing)} to a verified adapter"
        if os.environ.get("TIDE_AT01_STRICT") == "1":
            pytest.fail(message)
        pytest.skip(message)

    store = _adapter(configured["STORE"]) if "STORE" in required else synthetic_store
    policy = _adapter(configured["POLICY"]) if "POLICY" in required else synthetic_policy
    if lane == "independent-oracle" and configured["STORE"] and configured["POLICY"]:
        store = _adapter(configured["STORE"])
        policy = _adapter(configured["POLICY"])

    results = {case.id: run_checkpoint(case, store=store, policy=policy) for case in corpus}
    if lane == "independent-oracle":
        compare_oracle(corpus, results, Path(configured["ORACLE"]))
    print(f"{lane}: {len(results)} checkpoint comparisons passed")


def _first_exact(corpus):
    return next(case for case in corpus if case.expected["status"] == "exact" and case.expected.get("rows"))


def test_contract_rejects_a_wrong_policy_epoch_and_snapshot(corpus):
    case = _first_exact(corpus)

    def stale_policy(packet):
        context, read = synthetic_policy(packet)
        return replace(context, policy_epoch=context.policy_epoch + 1), read

    def stale_store(packet):
        view = synthetic_store(packet)
        return replace(view, committed_epoch=view.committed_epoch + 1)

    with pytest.raises(AssertionError, match="wrong policy pin"):
        run_checkpoint(case, store=synthetic_store, policy=stale_policy)
    with pytest.raises(AssertionError, match="different checkpoint"):
        run_checkpoint(case, store=stale_store, policy=synthetic_policy)


def test_contract_rejects_an_incomplete_witness_projection(corpus):
    case = next(case for case in corpus if case.id == "membership/two-assertions-and-duplicate-delivery/open_high_priority")

    def lost_witness(packet):
        view = synthetic_store(packet)
        return replace(view, facts=tuple(fact for fact in view.facts if fact.key.fact_id != "j42-mirror"))

    with pytest.raises(AssertionError, match="B0 versus hand label"):
        run_checkpoint(case, store=lost_witness, policy=synthetic_policy)


def test_oracle_transport_preserves_independence_boundary_and_detects_mismatch(corpus, tmp_path):
    case = _first_exact(corpus)
    b0 = {case.id: run_checkpoint(case, store=synthetic_store, policy=synthetic_policy)}
    script = tmp_path / "mismatch_probe.py"
    script.write_text(
        "import json, sys\n"
        "case, = json.load(sys.stdin)\n"
        "assert 'expected' not in case and 'result' not in case\n"
        "assert 'tide' not in sys.modules\n"
        "print(json.dumps({case['id']: {'result': {'status': 'exact', 'rows': []}, 'context': None}}))\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="versus independent oracle"):
        compare_oracle((case,), b0, script)


def test_adapter_inputs_do_not_share_mutations_with_comparator(corpus):
    case = _first_exact(corpus)
    original = json.dumps(case.packet)

    def policy_with_local_changes(packet):
        result = synthetic_policy(packet)
        packet["facts"].clear()
        packet["query"]["params"].clear()
        return result

    assert run_checkpoint(case, store=synthetic_store, policy=policy_with_local_changes)["result"] == case.expected
    assert json.dumps(case.packet) == original


def test_antony_pinned_policy_conformance_on_synthetic_store(corpus):
    from tide.model import EvaluationFailure, Principal
    from tide.policy import ReadRule, TenantPolicy
    from tide.resolver import EvidenceResolver

    def acquire(packet):
        rules = packet["policy"]
        if rules is None:
            return EvaluationFailure("unavailable")
        principal = Principal(packet["tenant"], packet["principal_id"])
        acl = frozenset(ReadRule(resource, principal.principal_id, False, allow)
                        for allow, field in ((True, "read_grants"), (False, "read_denies"))
                        for resource in rules[field])
        resolver = EvidenceResolver(principal.tenant)
        # Advance a fresh local authority to this neutral fixture's policy checkpoint.
        for epoch in range(packet["policy_epoch"] - 1):
            resolver.replace_policy(epoch, None)
        resolver.replace_policy(packet["policy_epoch"] - 1, TenantPolicy(principal.tenant, frozenset(), acl))
        pin = resolver.pin(principal)
        return pin.context, lambda context, resource: pin.authorize(context, frozenset({resource}), frozenset())

    for case in corpus:
        run_checkpoint(case, store=synthetic_store, policy=acquire)
