"""Q-C1 distinguishing cases for the source-qualified coverage registry proposal (tide.coverage_registry).

Plus characterization tests that pin what the CURRENT ledger does in the same situations, so the Q-C1
decision is taken against measured behaviour. Those characterization tests document the present behaviour;
they are expected to change when the owners decide Q-C1 and C-02 (see docs/m3-m4-contract-temporal-arnold.md).
"""

from datetime import timedelta

import pytest

from tide.model import SnapshotPoint
from tide.coverage_registry import (DIMENSIONS, Assessment, Certificate, Finding, Partition, Registry, Requirement,
                                    Scope, Status, UNSCOPED, WHOLE, assess, eligible_for_guarded_reuse)

T = "synthetic:tenant"
REPO_A = Scope(T, "github", "github:acme", "repo-node-111")
REPO_B = Scope(T, "github", "github:acme", "repo-node-222")
REPO_A_OTHER_APP = Scope(T, "github", "github:acme-app-2", "repo-node-111")   # second connector, same repo
JIRA = Scope(T, "jira", "jira:cloud-1", "project-10000")
JIRA_2 = Scope(T, "jira", "jira:server-2", "project-10000")                   # same native id, other instance
DAY = 86_400_000_000
NOW = 400 * DAY
from test_maintenance_a2 import AT as AT_WORLD  # noqa: E402
WT_OWN = "synthetic:tenant-owners"


def part(scope, relation="issue", key=None):
    return Partition(scope, relation, key or scope.native_scope)


def req(*partitions, at=NOW, epoch=None, registry=None, **kw):
    return Requirement(tuple(partitions), at, epoch if epoch is not None else registry.epoch, **kw)


@pytest.fixture
def reg():
    r = Registry()
    for scope in (REPO_A, REPO_B):
        r.register(scope, [("issue", scope.native_scope), ("issue", UNSCOPED), ("commit_with_author", WHOLE)])
    r.register(JIRA, [("issue", JIRA.native_scope), ("issue", UNSCOPED)])
    return r


# ---------------------------------------------------------------- partition identity

def test_two_repositories_in_one_tenant_register_the_same_relation_wide_partitions(reg):
    reg.certify(REPO_A)
    a = assess(req(part(REPO_A, "commit_with_author", WHOLE), registry=reg), reg.certificates)
    b = assess(req(part(REPO_B, "commit_with_author", WHOLE), registry=reg), reg.certificates)
    assert a.status is Status.CERTIFIED and b.status is Status.UNCERTIFIED
    assert b.findings == ((part(REPO_B, "commit_with_author", WHOLE), Finding.INCOMPLETE),)


def test_identical_native_identifiers_in_different_instances_are_distinct(reg):
    reg.register(JIRA_2, [("issue", JIRA_2.native_scope)])
    reg.certify(JIRA_2)
    assert part(JIRA).identity != part(JIRA_2).identity
    assert assess(req(part(JIRA), registry=reg), reg.certificates).status is Status.UNCERTIFIED
    assert assess(req(part(JIRA_2), registry=reg), reg.certificates).status is Status.CERTIFIED


def test_unscoped_partitions_of_two_connectors_never_stand_for_each_other(reg):
    reg.certify(JIRA)
    assert assess(req(part(JIRA, key=UNSCOPED), registry=reg), reg.certificates).status is Status.CERTIFIED
    assert assess(req(part(REPO_A, key=UNSCOPED), registry=reg), reg.certificates).status is Status.UNCERTIFIED


def test_a_relation_wide_certificate_speaks_only_for_its_own_scope(reg):
    reg.certify(REPO_A)
    unregistered = Partition(JIRA, "commit_with_author", "sha:abc")      # no scope of JIRA registers it
    assert assess(req(unregistered, registry=reg), reg.certificates).findings == ((unregistered, Finding.MISSING),)
    sibling = Partition(REPO_B, "commit_with_author", "sha:abc")         # REPO_B's own '*', never reconciled
    assert assess(req(sibling, registry=reg), reg.certificates).findings == ((sibling, Finding.INCOMPLETE),)
    own = Partition(REPO_A, "commit_with_author", "sha:abc")       # covered by REPO_A's own '*'
    assert assess(req(own, registry=reg), reg.certificates).status is Status.CERTIFIED


def test_two_connectors_on_overlapping_repositories_certify_independently(reg):
    reg.register(REPO_A_OTHER_APP, [("issue", REPO_A_OTHER_APP.native_scope)])
    reg.certify(REPO_A_OTHER_APP)
    # Same repository, other connector: its certificate does not certify REPO_A's partition.
    assert assess(req(part(REPO_A), registry=reg), reg.certificates).status is Status.UNCERTIFIED
    reg.certify(REPO_A)
    both = assess(req(part(REPO_A), part(REPO_A_OTHER_APP), registry=reg), reg.certificates)
    assert both.status is Status.CERTIFIED and len(both.relied_on) == 2


def test_dimensions_record_what_is_decided_and_what_is_proposed():
    assert DIMENSIONS["source_instance"].startswith("proposed")
    assert DIMENSIONS["native_scope"].startswith("proposed")
    assert DIMENSIONS["tenant"].startswith("decided")


# ---------------------------------------------------------------- completeness

def test_missing_coverage_is_unknown_never_empty(reg):
    result = assess(req(part(REPO_A), registry=reg), [])
    assert result.status is Status.UNCERTIFIED and not result.certified_absence_allowed
    assert result.findings == ((part(REPO_A), Finding.MISSING),)


def test_certified_empty_coverage_allows_certified_absence(reg):
    reg.certify(JIRA)                    # an authoritative empty snapshot is still a complete certificate
    result = assess(req(part(JIRA), registry=reg), reg.certificates)
    assert result.status is Status.CERTIFIED and result.certified_absence_allowed


def test_one_fully_covered_source_does_not_complete_a_multi_source_query(reg):
    reg.certify(REPO_A)
    reg.certify(REPO_B)
    result = assess(req(part(REPO_A), part(REPO_B), part(JIRA), registry=reg), reg.certificates)
    assert result.status is Status.UNCERTIFIED
    assert [f for _, f in result.findings] == [Finding.INCOMPLETE]
    reg.certify(JIRA)
    assert assess(req(part(REPO_A), part(REPO_B), part(JIRA), registry=reg),
                  reg.certificates).status is Status.CERTIFIED


def test_partial_synchronization_certifies_only_what_was_reconciled(reg):
    reg.certify(REPO_A, only={("issue", REPO_A.native_scope)})
    assert assess(req(part(REPO_A), registry=reg), reg.certificates).status is Status.CERTIFIED
    unscoped = assess(req(part(REPO_A, key=UNSCOPED), registry=reg), reg.certificates)
    assert unscoped.findings == ((part(REPO_A, key=UNSCOPED), Finding.INCOMPLETE),)


def test_overlapping_certificates_incomplete_dominates(reg):
    reg.certify(REPO_A)
    contradicting = Certificate(Partition(REPO_A, "commit_with_author", WHOLE), False, reg.generation, reg.epoch,
                                reason="feed gap")
    target = Partition(REPO_A, "commit_with_author", "sha:1")
    result = assess(req(target, registry=reg), [*reg.certificates, contradicting])
    assert result.findings == ((target, Finding.INCOMPLETE),)


def test_stale_coverage_is_read_at_its_epoch_and_replacement_wins_later(reg):
    early = reg.certify(REPO_A)
    reg.certify(REPO_A, complete=False)                     # a later reconciliation found a gap
    assert assess(req(part(REPO_A), epoch=early, registry=reg), reg.certificates).status is Status.CERTIFIED
    assert assess(req(part(REPO_A), registry=reg), reg.certificates).status is Status.UNCERTIFIED
    reg.certify(REPO_A)                                     # coverage replacement
    assert assess(req(part(REPO_A), registry=reg), reg.certificates).status is Status.CERTIFIED


def test_valid_time_and_observation_window(reg):
    reg.certify(JIRA, valid_from=100 * DAY, observed_since=300 * DAY)
    assert assess(req(part(JIRA), at=50 * DAY, registry=reg), reg.certificates).findings[0][1] \
        is Finding.OUTSIDE_INTERVAL
    assert assess(req(part(JIRA), at=200 * DAY, registry=reg), reg.certificates).findings[0][1] \
        is Finding.BEFORE_OBSERVATION
    assert assess(req(part(JIRA), at=350 * DAY, registry=reg), reg.certificates).status is Status.CERTIFIED
    reg.certify(JIRA, valid_from=100 * DAY, observed_since=300 * DAY, history_attested=True)
    assert assess(req(part(JIRA), at=200 * DAY, registry=reg), reg.certificates).status is Status.CERTIFIED


def test_mapping_change_and_authority_lineage_must_match(reg):
    reg.certify(JIRA, mapping=("jira@1", "d1"), authority_lineage="policy:a")
    ok = req(part(JIRA), registry=reg, mapping=("jira@1", "d1"), authority_lineage="policy:a")
    assert assess(ok, reg.certificates).status is Status.CERTIFIED
    remapped = req(part(JIRA), registry=reg, mapping=("jira@2", "d2"), authority_lineage="policy:a")
    assert assess(remapped, reg.certificates).findings[0][1] is Finding.MAPPING_MISMATCH
    rotated = req(part(JIRA), registry=reg, mapping=("jira@1", "d1"), authority_lineage="policy:b")
    assert assess(rotated, reg.certificates).findings[0][1] is Finding.LINEAGE_MISMATCH


def test_an_empty_requirement_certifies_nothing():
    with pytest.raises(ValueError):
        Requirement((), NOW, 1)


# ---------------------------------------------------------------- lifecycle

def test_repository_rename_keeps_identity_and_certification(reg):
    reg.certify(REPO_A)
    generation = reg.generation
    reg.rename(REPO_A, "acme/renamed-repo")
    assert reg.generation == generation
    assert assess(req(part(REPO_A), registry=reg), reg.certificates).status is Status.CERTIFIED


def test_repository_transfer_withdraws_and_requires_new_certification(reg):
    reg.certify(REPO_A)
    moved = reg.transfer(REPO_A, "github:other-org")
    old = assess(req(part(REPO_A), registry=reg), reg.certificates)
    assert old.findings == ((part(REPO_A), Finding.WITHDRAWN),)
    assert assess(req(part(moved), registry=reg), reg.certificates).status is Status.UNCERTIFIED
    reg.certify(moved)
    assert assess(req(part(moved), registry=reg), reg.certificates).status is Status.CERTIFIED


def test_source_withdrawal_is_never_certified_absence(reg):
    reg.certify(JIRA)
    before = reg.epoch
    reg.withdraw(JIRA)
    assert assess(req(part(JIRA), registry=reg), reg.certificates).findings[0][1] is Finding.WITHDRAWN
    assert assess(req(part(JIRA), epoch=before, registry=reg), reg.certificates).status is Status.CERTIFIED


def test_connector_replacement_inherits_nothing(reg):
    reg.certify(REPO_B)
    new = reg.replace_connector(REPO_B, "github:acme-v2")
    assert assess(req(part(new), registry=reg), reg.certificates).status is Status.UNCERTIFIED


def test_credential_rotation_changes_neither_identity_nor_generation(reg):
    reg.certify(REPO_A)
    generation = reg.generation
    reg.rotate_credentials(REPO_A)
    assert reg.generation == generation
    assert assess(req(part(REPO_A), registry=reg), reg.certificates).status is Status.CERTIFIED
    reg.certify(REPO_A, only=set())      # the new credential sees less: reported as partial, not hidden
    assert assess(req(part(REPO_A), registry=reg), reg.certificates).status is Status.UNCERTIFIED


def test_uncertified_coverage_never_satisfies_guarded_reuse(reg):
    reg.certify(REPO_A)
    certified = assess(req(part(REPO_A), registry=reg), reg.certificates)
    assert eligible_for_guarded_reuse(certified, recorded_generation=reg.generation,
                                      current_generation=reg.generation)
    assert not eligible_for_guarded_reuse(certified, recorded_generation=reg.generation - 1,
                                          current_generation=reg.generation)
    uncertified = assess(req(part(REPO_B), registry=reg), reg.certificates)
    assert not eligible_for_guarded_reuse(uncertified, recorded_generation=reg.generation,
                                          current_generation=reg.generation)


# ---------------------------------------------------------------- ledger: Q-C1 corrective regressions (0009)
#
# These two tests were characterizations of the defect (FI-1 audit): the ledger could not register a second
# instance's '<unscoped>' partition, and one instance's relation-wide certificate certified another instance's
# key. Migration 0009 and ``store.required_partitions`` correct both; the tests are inverted and extended with
# positive, stale, withdrawal and mixed-source controls.

@pytest.fixture
def world(tmp_path):
    from test_maintenance_a2 import World
    w = World(tmp_path / "ledger.db")
    yield w
    w.ledger.close()


def test_ledger_registers_a_second_instances_unscoped_partition_independently(world):
    from test_maintenance_a2 import T as WT
    world.m.register_scope(WT, "jira:other", "unscoped", [("issue", UNSCOPED)])     # was LedgerIntegrityError
    with world.ledger.read_view(WT) as view:
        owners = view.conn.execute("SELECT source_instance FROM scope_partitions WHERE tenant = ? AND relation = "
                                   "'issue' AND partition_key = ? ORDER BY source_instance", (WT, UNSCOPED)).fetchall()
        assert [r[0] for r in owners] == ["jira:demo", "jira:other"]
        point = SnapshotPoint(AT_WORLD, view.head)
        # jira:demo's complete '<unscoped>' certificate does not speak for jira:other's uncertified one.
        assert not view.certify("issue", UNSCOPED, point)
        required = {(r.source_instance, r.role) for r in view.required("issue", UNSCOPED, view.head)}
        assert ("jira:other", "covering") in required
    world.m.reconcile(WT, "jira:other", "unscoped", through_sequence=0, snapshot={}, reconciliation_id="o1")
    with world.ledger.read_view(WT) as view:                                   # positive control
        assert view.certify("issue", UNSCOPED, SnapshotPoint(AT_WORLD, view.head))


def _owners_ledger(tmp_path):
    from tide.maintenance import Maintenance
    from tide.store import Ledger
    ledger = Ledger(tmp_path / "o.db")
    m = Maintenance(ledger)
    m.register_scope(WT_OWN, "sql:owners", "services", [("ownership", "registry:payments")])
    m.reconcile(WT_OWN, "sql:owners", "services", through_sequence=0, snapshot={}, reconciliation_id="a")
    m.register_scope(WT_OWN, "csv:other-owners", "all", [("ownership", WHOLE)])
    m.reconcile(WT_OWN, "csv:other-owners", "all", through_sequence=0, snapshot={}, reconciliation_id="b")
    return ledger, m


def _owners(ledger, service):
    from tide.evaluator import evaluate
    from tide.model import AuthorizationContext, Principal, ServiceOwnersQuery
    from tide.store import SqliteSnapshotReader
    query = ServiceOwnersQuery(service)
    snapshot = SqliteSnapshotReader(ledger)(tenant=WT_OWN, query=query, point=SnapshotPoint(AT_WORLD, ledger.head()))
    result = evaluate(query, snapshot, AuthorizationContext(Principal(WT_OWN, "u"), 0), lambda c, r: True,
                      requested_point=snapshot.point)
    return snapshot, result


def test_one_instances_relation_wide_certificate_no_longer_certifies_another_instances_key(tmp_path):
    """Inverted Q-C1 priority finding: a complete ``ownership/*`` certificate of csv:other-owners used to make
    ``registry:billing`` (never certified by sql:owners) read as complete, and B0 answered exact empty. Now
    every publisher of the relation is required for an unqualified key, so the negative answer is withheld."""
    from tide.evaluator import ExactResult
    ledger, _ = _owners_ledger(tmp_path)
    try:
        snapshot, result = _owners(ledger, "registry:billing")
        assert not snapshot.complete
        assert not isinstance(result, ExactResult) and result.status == "insufficient_data"
        with ledger.read_view(WT_OWN) as view:
            report = view.certification("ownership", "registry:billing", SnapshotPoint(AT_WORLD, view.head))
        assert not report.certified
        assert {(r.source_instance, r.role) for r in report.unproven} == {("sql:owners", "unregistered")}
        # Qualified to the instance that does hold the key, its own '*' certificate is enough (positive control).
        with ledger.read_view(WT_OWN) as view:
            point = SnapshotPoint(AT_WORLD, view.head)
            assert view.certify("ownership", "registry:billing", point, sources=["csv:other-owners"])
            assert not view.certify("ownership", "registry:billing", point, sources=["sql:owners"])
    finally:
        ledger.close()


def test_a_key_both_publishers_hold_requires_both_and_a_stale_one_withholds(tmp_path):
    """Mixed-source and stale controls: registry:payments is held by sql:owners (exact) and csv:other-owners
    ('*'). Both complete: certified. One decertified (gap): withheld, whatever the other says."""
    ledger, m = _owners_ledger(tmp_path)
    try:
        assert _owners(ledger, "registry:payments")[0].complete
        m.mark_gap(WT_OWN, "csv:other-owners", "all", "feed interrupted")
        assert not _owners(ledger, "registry:payments")[0].complete
    finally:
        ledger.close()


def test_withdrawn_scope_never_certifies_absence(tmp_path):
    """Withdrawal control: a scope whose certificate becomes incomplete stops certifying absence immediately."""
    from tide.store import CoverageClaim
    ledger, m = _owners_ledger(tmp_path)
    try:
        assert not _owners(ledger, "registry:billing")[0].complete
        with ledger._write() as conn:     # direct incomplete claim on the whole relation dominates every publisher
            epoch = conn.execute("SELECT MAX(epoch) FROM commits").fetchone()[0] + 1
            ledger._write_coverage(conn, WT_OWN, CoverageClaim("ownership", WHOLE, False, "withdrawn"), epoch)
            ledger._record_commit(conn, WT_OWN, epoch, "versions", "withdraw:test", "w")
            ledger._bump(conn, WT_OWN, data=False, coverage=True, mapping=False, epoch=epoch)
        assert not _owners(ledger, "registry:payments")[0].complete
    finally:
        ledger.close()
