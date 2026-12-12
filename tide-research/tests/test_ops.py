"""Backup, restore and offline invariant verification (tide/ops.py)."""

import sqlite3
import threading

import pytest

from test_maintenance_a2 import P, Q, World, draft
from tide.issue_model import CountOpenHighPriorityQuery
from tide.ops import backup, restore, verify
from tide.store import Ledger


def test_verify_accepts_a_healthy_ledger(tmp_path):
    w = World(tmp_path / "l.db")
    w.upsert(draft(1, 1, P))
    w.compile("k", CountOpenHighPriorityQuery(P))
    report = verify(w.ledger.path)
    assert report.ok, report.problems
    assert report.counts["fact_versions"] == 1


def test_verify_detects_tampering(tmp_path):
    w = World(tmp_path / "l.db")
    w.upsert(draft(1, 1, P))
    w.upsert(draft(2, 2, Q))
    conn = sqlite3.connect(w.ledger.path)
    conn.execute("UPDATE fact_versions SET fact_id = 'issue-1', tx_to = NULL WHERE fact_id = 'issue-2'")
    conn.execute("UPDATE tenant_heads SET data_epoch = 999")
    conn.commit()
    conn.close()
    problems = " ".join(verify(w.ledger.path).problems)
    assert "L2 overlap" in problems and "ahead of head" in problems


def test_backup_is_consistent_under_concurrent_writes_and_restore_changes_lineage(tmp_path):
    w = World(tmp_path / "l.db")
    for n in range(1, 6):
        w.upsert(draft(n, n, P))
    stop = threading.Event()

    def writer():
        version = 100
        while not stop.is_set():
            version += 1
            w.m.apply_policy_change("synthetic:tenant", f"synthetic:policy:bg:{version}", {"v": version})

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        report = backup(w.ledger, tmp_path / "backup.db")
    finally:
        stop.set()
        thread.join()
    assert report.ok
    with pytest.raises(FileExistsError):
        backup(w.ledger, tmp_path / "backup.db")
    lineage, restored = restore(tmp_path / "backup.db", tmp_path / "restored.db")
    assert restored.ok and lineage != w.ledger.lineage_id
    reopened = Ledger(tmp_path / "restored.db")
    assert reopened.lineage_id == lineage
    assert reopened.heads("synthetic:tenant").data_epoch >= 1


def test_restore_refuses_a_corrupt_backup(tmp_path):
    w = World(tmp_path / "l.db")
    w.upsert(draft(1, 1, P))
    backup(w.ledger, tmp_path / "b.db")
    conn = sqlite3.connect(tmp_path / "b.db")
    conn.execute("UPDATE fact_versions SET tx_from = 10000")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError):
        restore(tmp_path / "b.db", tmp_path / "r.db")
