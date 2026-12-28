"""Q-C1 distinguishing cases for the source-qualified coverage registry proposal (tide.coverage_registry).

Plus characterization tests that pin what the CURRENT ledger does in the same situations, so the Q-C1
decision is taken against measured behaviour. Those characterization tests document the present behaviour;
they are expected to change when the owners decide Q-C1 and C-02 (see docs/m3-m4-contract-temporal-arnold.md).
"""

from datetime import timedelta

import pytest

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


# ---------------------------------------------------------------- current ledger: characterization (Q-C1)

@pytest.fixture
def world(tmp_path):
    from test_maintenance_a2 import World
    w = World(tmp_path / "ledger.db")
    yield w
    w.ledger.close()


def test_current_ledger_cannot_register_a_second_instances_unscoped_partition(world):
    from tide.store import LedgerIntegrityError
    from test_maintenance_a2 import T as WT
    with pytest.raises(LedgerIntegrityError):
        world.m.register_scope(WT, "jira:other", "unscoped", [("issue", UNSCOPED)])


class CrossSourceLeak(AssertionError):
    pass


@pytest.mark.xfail(strict=True, raises=CrossSourceLeak, reason="Q-C1: foreign coverage certifies an uncovered source")
def test_foreign_coverage_must_not_prove_empty(tmp_path):
    """Q-C1 priority finding: under today's tenant-wide C-05 reading, a complete ``ownership/*`` certificate of
    source B makes a service that source A never certified read as complete, and B0 answers exact empty.
    Under the source-qualified proposal the same situation is MISSING (test above)."""
    from tide.evaluator import ExactResult, evaluate
    from tide.model import ServiceOwnersQuery
    from tide.maintenance import Maintenance
    from tide.model import AuthorizationContext, Principal, SnapshotPoint
    from tide.store import Ledger, SqliteSnapshotReader
    from test_maintenance_a2 import AT, T as WT
    with Ledger(tmp_path / "o.db") as ledger:
        m = Maintenance(ledger)
        m.register_scope(WT, "sql:owners", "services", [("ownership", "registry:payments")])
        m.reconcile(WT, "sql:owners", "services", through_sequence=0, snapshot={}, reconciliation_id="a")
        query = ServiceOwnersQuery("registry:billing")
        point = lambda: SnapshotPoint(AT, ledger.head())   # noqa: E731
        assert not SqliteSnapshotReader(ledger)(tenant=WT, query=query, point=point()).complete
        m.register_scope(WT, "csv:other-owners", "all", [("ownership", WHOLE)])
        m.reconcile(WT, "csv:other-owners", "all", through_sequence=0, snapshot={}, reconciliation_id="b")
        snapshot = SqliteSnapshotReader(ledger)(tenant=WT, query=query, point=point())
        result = evaluate(query, snapshot, AuthorizationContext(Principal(WT, "u"), 0), lambda c, r: True,
                          requested_point=snapshot.point)
        if snapshot.complete and isinstance(result, ExactResult) and result.rows == ():
            raise CrossSourceLeak("Foreign wildcard incorrectly established exact absence")
        assert not snapshot.complete and not isinstance(result, ExactResult)
