"""Resource bindings (D4.2b): strict parsing and the provisional "must agree" rule. Hand-labelled."""

import copy

import pytest

from builders import TENANT, owner, scenario
from builders_v2 import binding_for, bindings_raw, data_packet, never, v2_inputs, view_raw
from tide_oracle.bindings_v2 import BindingMismatch, check_bindings, parse_resource_bindings
from tide_oracle.errors import OracleInputError
from tide_oracle.evaluate_v2 import evaluate_packet_v2
from tide_oracle.materialize import materialize
from tide_oracle.policy_v2 import parse_policy_view


def _world(**owner_kwargs):
    return scenario("service_owners", [owner("o1", "user:alice", **owner_kwargs), owner("o2", "user:bob")])


def _evaluate(packet_dict, raw_bindings):
    packet, view, bindings = v2_inputs(packet_dict, bindings=raw_bindings)
    return evaluate_packet_v2(packet, view, bindings, expired=never)


# --------------------------------------------------------------------------- parsing

def test_a_binding_is_keyed_by_fact_id_and_version_and_keeps_ids_exactly():
    parsed = parse_resource_bindings(bindings_raw(_world()), TENANT)
    binding = parsed.get("o1", "1")
    assert binding.required_resource_ids == {"acl:o1"}
    assert binding.all_resources == {"acl:o1", "src-acl:o1:1"}
    assert binding.source_keys == {("src:o1", "1")}
    assert parsed.get("O1", "1") is None and parsed.get("o1", "1 ") is None  # byte-distinct


def test_the_binding_set_is_read_only():
    parsed = parse_resource_bindings(bindings_raw(_world()), TENANT)
    with pytest.raises(TypeError):
        parsed.bindings[("x", "1")] = None  # type: ignore[index]


@pytest.mark.parametrize("mutate, message", [
    (lambda b: b.append(copy.deepcopy(b[0])), "duplicate binding"),
    (lambda b: b[0]["source_versions"].append(copy.deepcopy(b[0]["source_versions"][0])), "duplicate source version"),
    (lambda b: b[0]["required_resource_ids"].append(b[0]["required_resource_ids"][0]), "duplicate resource id"),
    (lambda b: b[0]["source_versions"][0]["required_resource_ids"].append("src-acl:o1:1"), "duplicate resource id"),
    (lambda b: b[0].update(tenant_id=TENANT), "unknown key"),
    (lambda b: b[0].pop("source_versions"), "missing required key"),
    (lambda b: b[0]["source_versions"][0].update(resource_id="x"), "unknown key"),
    (lambda b: b[0].update(fact_version=1), "nonempty string"),
    (lambda b: b[0].update(fact_id=True), "nonempty string"),
    (lambda b: b[0].update(fact_id=""), "nonempty string"),
    (lambda b: b[0].update(required_resource_ids="acl:o1"), "JSON array"),
    (lambda b: b[0]["source_versions"][0].update(version=None), "nonempty string"),
    (lambda b: b[0].update(required_resource_ids=[False]), "nonempty string"),
], ids=["dup-binding", "dup-source", "dup-resource", "dup-source-resource", "tenant-field", "missing-sources",
        "source-extra-key", "int-version", "bool-id", "empty-id", "string-not-array", "null-source-version",
        "bool-resource"])
def test_malformed_bindings_are_rejected(mutate, message):
    raw = bindings_raw(_world())
    mutate(raw)
    with pytest.raises(OracleInputError, match=message):
        parse_resource_bindings(raw, TENANT)


def test_a_binding_array_must_be_an_array():
    for value in ({}, None, "x"):
        with pytest.raises(OracleInputError, match="JSON array"):
            parse_resource_bindings(value, TENANT)


# --------------------------------------------------------------------------- the "must agree" rule (PROVISIONAL)

def test_agreeing_bindings_are_accepted():
    check_bindings(parse_resource_bindings(bindings_raw(_world()), TENANT), materialize(data_packet(_world())))


@pytest.mark.parametrize("mutate, message", [
    (lambda b: b.pop(0), "has no binding"),
    (lambda b: b[0].update(fact_version="2"), "has no binding"),
    (lambda b: b[0].update(fact_id="o1 "), "has no binding"),
    (lambda b: b[0]["required_resource_ids"].append("acl:extra"), "resources disagree"),
    (lambda b: b[0].update(required_resource_ids=[]), "resources disagree"),
    (lambda b: b[0]["source_versions"][0].update(required_resource_ids=["src-acl:other"]), "resources disagree"),
    (lambda b: b[0]["source_versions"][0].update(version="2"), "source versions disagree"),
    (lambda b: b[0]["source_versions"].append({"source_id": "src:x", "version": "1", "required_resource_ids": []}),
     "source versions disagree"),
], ids=["missing", "other-version", "look-alike-id", "extra-resource", "dropped-resource", "wrong-source-resource",
        "wrong-source-version", "extra-source"])
def test_missing_or_disagreeing_bindings_are_refused(mutate, message):
    raw = bindings_raw(_world())
    mutate(raw)
    with pytest.raises(BindingMismatch, match=message):
        _evaluate(_world(), raw)


def test_resources_may_be_attributed_to_the_fact_or_its_source_only_the_union_is_checked():
    """PROVISIONAL: the approved rule compares the union; moving a resource between lists changes no decision."""
    raw = bindings_raw(_world())
    raw[0]["required_resource_ids"] = ["acl:o1", "src-acl:o1:1"]
    raw[0]["source_versions"][0]["required_resource_ids"] = []
    assert _evaluate(_world(), raw).wire()["result"]["status"] == "exact"


def test_additional_resources_and_sources_must_be_bound():
    extra = {"additional_resources": ["acl:shared"],
             "additional_sources": [{"source_id": "src:ticket", "version": "4", "resource_id": "src-acl:ticket:4"}]}
    world = _world(**extra)
    raw = bindings_raw(world)
    assert raw[0]["required_resource_ids"] == ["acl:o1", "acl:shared"]
    assert _evaluate(world, raw).wire()["result"]["status"] == "exact"
    dropped = copy.deepcopy(raw)
    dropped[0]["source_versions"] = [s for s in dropped[0]["source_versions"] if s["source_id"] != "src:ticket"]
    with pytest.raises(BindingMismatch, match="disagree"):
        _evaluate(world, dropped)


def test_versions_of_another_tenant_need_no_binding():
    world = _world()
    world["facts"].append(owner("x1", "user:mallory", tenant="t:beta"))
    raw = bindings_raw(world)  # builds only the packet tenant's bindings
    assert all(b["fact_id"] != "x1" for b in raw)
    assert _evaluate(world, raw).wire() == _evaluate(_world(), bindings_raw(_world())).wire()


def test_event_images_and_extra_facts_need_bindings():
    world = _world()
    world["extra_facts"] = [owner("e1", "user:carol")]
    world["events"] = [{"epoch": 5, "kind": "upsert", "version_images": [owner("o2", "user:bob", version="2")]}]
    raw = bindings_raw(world)
    assert {(b["fact_id"], b["fact_version"]) for b in raw} == {("o1", "1"), ("o2", "1"), ("o2", "2"), ("e1", "1")}
    _evaluate(world, raw)
    for missing in (("e1", "1"), ("o2", "2")):
        with pytest.raises(BindingMismatch, match="has no binding"):
            _evaluate(world, [b for b in raw if (b["fact_id"], b["fact_version"]) != missing])


def test_a_binding_for_a_version_the_checkpoint_does_not_contain_is_accepted_and_unused():
    """UNRESOLVED whether such bindings are allowed; they cannot change a decision, so they are not refused."""
    raw = bindings_raw(_world()) + [binding_for(owner("ghost", "user:zed"))]
    assert _evaluate(_world(), raw).wire() == _evaluate(_world(), bindings_raw(_world())).wire()


def test_copies_of_one_version_with_different_resources_cannot_both_agree():
    world = _world()
    world["facts"].append(owner("o1", "user:alice", resource_id="acl:o1-copy"))
    with pytest.raises(BindingMismatch, match="disagree"):
        _evaluate(world, bindings_raw(world))


def test_bindings_must_belong_to_the_view_tenant():
    packet = data_packet(_world())
    view = parse_policy_view(view_raw(_world()))
    foreign = parse_resource_bindings(bindings_raw(_world()), "t:beta")
    with pytest.raises(OracleInputError, match="another tenant"):
        evaluate_packet_v2(packet, view, foreign, expired=never)


def test_binding_errors_never_echo_identifiers():
    raw = bindings_raw(_world())
    raw[0]["required_resource_ids"].append("acl:secret-resource")
    with pytest.raises(BindingMismatch) as caught:
        _evaluate(_world(), raw)
    assert "secret" not in str(caught.value)
