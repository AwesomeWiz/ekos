from dataclasses import replace
import pytest

from tide.certified_acl import Decision, acquire
from tide.controlled_acl_sync import Observation, Page, ScopeInventory, reconcile
from tide.maintenance import Maintenance
from tide.model import Principal
from tide.store import Ledger, LedgerIntegrityError
from tide.visibility import ReadUnavailable


@pytest.mark.parametrize("change", ["withdraw", "partial", "duplicate", "mixed", "error", "stale"])
def test_effective_matrix(tmp_path, change):
    inventory = ScopeInventory("tenant", "source", "project", (("alice", "one"), ("bob", "two")), ("restricted",))
    first = Page("fixture-1", 0, 2, (Observation("one", "restricted", True, "team"),))
    second = Page("fixture-1", 1, 2, (Observation("two", "restricted", False),))
    with Ledger(tmp_path / "db") as ledger:
        m = Maintenance(ledger)
        def run(event, read):
            return reconcile(m, inventory, read, event_id=event, clock_us=lambda: 1, ttl_us=15)
        def decision(user):
            with ledger.read_view("tenant") as view:
                pin = acquire(view, Principal("tenant", user), (("source", "project"),), 2)
                return pin.decide("restricted", 2)
        run("first", (first, second).__getitem__)
        assert decision("alice") == Decision.ALLOW and decision("bob") == Decision.DENY
        withdrawn = replace(first, rows=(Observation("one", "restricted", False),))
        def fetch(index):
            if index == 0:
                return withdrawn
            if change == "error":
                raise OSError
            if change == "partial":
                return replace(second, rows=())
            if change == "duplicate":
                return replace(second, rows=first.rows)
            if change == "mixed":
                return replace(second, snapshot="fixture-2")
            if change == "stale":
                run("competing", (withdrawn, second).__getitem__)
            return second
        if change == "stale":
            with pytest.raises(LedgerIntegrityError):
                run("late", fetch)
            assert decision("alice") == Decision.DENY
        else:
            run("second", fetch)
            if change == "withdraw":
                assert decision("alice") == Decision.DENY
            else:
                with pytest.raises(ReadUnavailable):
                    decision("alice")


def test_first_sync_cannot_cross_authority_rotation(tmp_path):
    with Ledger(tmp_path / "db") as ledger:
        m = Maintenance(ledger)
        inventory = ScopeInventory("new", "source", "scope", (("user", "account"),), ("issue",))
        def read_page(_):
            m.rotate_policy_lineage("replace")
            return Page("s", 0, 1, (Observation("account", "issue", True),))
        with pytest.raises(LedgerIntegrityError):
            reconcile(m, inventory, read_page, event_id="first", clock_us=lambda: 10, ttl_us=10)
