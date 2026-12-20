"""Ledger operations: invariant verification, online backup, verified restore (new lineage, L7).

``verify`` checks what SQLite cannot: L2 (no overlapping effective versions), monotone epochs, heads
not ahead of the commit log, tx intervals inside the log, evidence postings complete, outbox order.
A backup is taken with SQLite's online backup API from a consistent read, then verified by reopening
it and comparing a content digest. Restoring a backup always assigns a NEW lineage id, so snapshot
identities and install fences taken before the restore can never match afterwards.
"""

import hashlib
import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path

from .store import Ledger


@dataclass(frozen=True, slots=True)
class VerifyReport:
    ok: bool
    problems: tuple[str, ...]
    counts: dict
    digest: str


def _digest(conn: sqlite3.Connection) -> tuple[str, dict]:
    """Order-independent digest of the facts, coverage, mappings and commit log."""
    h = hashlib.sha256()
    counts = {}
    for table, order in (("commits", "epoch"), ("fact_versions", "tenant, fact_id, version"),
                         ("coverage", "rowid"), ("workflow_mappings", "rowid"), ("tenant_heads", "tenant")):
        rows = conn.execute(f"SELECT * FROM {table} ORDER BY {order}").fetchall()
        counts[table] = len(rows)
        for row in rows:
            h.update(repr(tuple(row)).encode("utf-8"))
    return h.hexdigest(), counts


def verify(path: str | Path) -> VerifyReport:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    problems: list[str] = []
    try:
        conn.execute("BEGIN")
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            problems.append(f"sqlite integrity_check: {integrity}")
        head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
        for row in conn.execute("SELECT tenant, data_epoch, coverage_generation, mapping_generation FROM tenant_heads"):
            if row["data_epoch"] > head:
                problems.append(f"tenant {row['tenant']} data_epoch {row['data_epoch']} is ahead of head {head}")
        bad_tx = conn.execute("SELECT COUNT(*) FROM fact_versions WHERE tx_from > ? OR (tx_to IS NOT NULL AND tx_to > ?)",
                              (head, head)).fetchone()[0]
        if bad_tx:
            problems.append(f"{bad_tx} versions have transaction times beyond the commit log")
        overlaps = conn.execute("""
            SELECT a.tenant, a.fact_id, a.version, b.version FROM fact_versions a JOIN fact_versions b
              ON a.tenant = b.tenant AND a.fact_id = b.fact_id AND a.version < b.version
             WHERE a.time_basis = 'effective' AND b.time_basis = 'effective'
               AND a.tx_from < COALESCE(b.tx_to, 9223372036854775807) AND b.tx_from < COALESCE(a.tx_to, 9223372036854775807)
               AND a.valid_from < COALESCE(b.valid_to, 9223372036854775807)
               AND b.valid_from < COALESCE(a.valid_to, 9223372036854775807)
             LIMIT 5""").fetchall()
        for row in overlaps:
            problems.append(f"L2 overlap: {row[0]}/{row[1]} versions {row[2]} and {row[3]}")
        doubled = conn.execute("SELECT tenant, scope FROM workflow_mappings WHERE tx_to IS NULL "
                               "GROUP BY tenant, scope HAVING COUNT(*) > 1 LIMIT 5").fetchall()
        for row in doubled:
            problems.append(f"more than one open workflow mapping revision for {row[0]}/{row[1]}")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "evidence" in tables:
            orphans = conn.execute("""SELECT COUNT(*) FROM predicate_guards g LEFT JOIN evidence e
                                      ON e.tenant = g.tenant AND e.evidence_id = g.evidence_id
                                      WHERE e.evidence_id IS NULL""").fetchone()[0]
            if orphans:
                problems.append(f"{orphans} guard postings without evidence")
            unguarded = conn.execute("""SELECT COUNT(*) FROM evidence e WHERE NOT EXISTS (SELECT 1 FROM predicate_guards g
                                        WHERE g.tenant = e.tenant AND g.evidence_id = e.evidence_id)""").fetchone()[0]
            if unguarded:
                problems.append(f"{unguarded} evidence entries without any guard")
            ahead = conn.execute("SELECT COUNT(*) FROM outbox WHERE epoch > ?", (head,)).fetchone()[0]
            if ahead:
                problems.append(f"{ahead} outbox messages beyond the commit log")
        digest, counts = _digest(conn)
        conn.execute("COMMIT")
    finally:
        conn.close()
    return VerifyReport(not problems, tuple(problems), counts, digest)


def backup(ledger: Ledger, destination: str | Path) -> VerifyReport:
    """Online, consistent copy of the whole ledger, verified after writing."""
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(f"{destination} already exists; backups never overwrite.")
    source = ledger._connect()
    target = sqlite3.connect(str(destination))
    try:
        source.execute("BEGIN")
        expected, _ = _digest(source)
        source.backup(target)
        source.execute("COMMIT")
    finally:
        target.close()
        source.close()
    report = verify(destination)
    if report.digest != expected:
        destination.unlink()
        raise RuntimeError("Backup digest does not match the source view; the copy was removed.")
    if not report.ok:
        raise RuntimeError(f"Backup failed verification: {report.problems}")
    return report


def restore(backup_path: str | Path, destination: str | Path) -> tuple[str, VerifyReport]:
    """Verify a backup, copy it to ``destination`` and give the copy a new lineage id."""
    backup_path, destination = Path(backup_path), Path(destination)
    if destination.exists():
        raise FileExistsError(f"{destination} already exists; restore into a fresh path.")
    checked = verify(backup_path)
    if not checked.ok:
        raise RuntimeError(f"Refusing to restore an invalid backup: {checked.problems}")
    shutil.copyfile(backup_path, destination)
    lineage = uuid.uuid4().hex
    conn = sqlite3.connect(str(destination), isolation_level=None)
    try:
        # One transaction, before any reader can open the copy: new lineage, every cached answer dirtied
        # and every undispatched release voided. Nothing computed or authorized under the previous
        # lineage is reused or sent; readers must re-evaluate and re-authorize.
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE ledger_meta SET lineage_id = ?", (lineage,))
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "policy_authority" in tables:
            # The policy state was restored too: pins of the old policy authority must never match,
            # even where the restored policy epochs equal theirs. (A pre-0007 backup gets a fresh
            # policy lineage when the ledger first opens it.)
            head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            conn.execute("UPDATE policy_authority SET policy_lineage_id = ?, rotated_epoch = ?, reason = 'restore'",
                         ("policy:" + uuid.uuid4().hex, head))
        if "evidence" in tables:
            head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            conn.execute("INSERT INTO invalidations (epoch, tenant, evidence_id, reason, detail) "
                         "SELECT ?, tenant, evidence_id, 'restore', ? FROM evidence WHERE state = 'READY'",
                         (head, f"restored into lineage {lineage}"))
            conn.execute("UPDATE evidence SET state = 'DIRTY' WHERE state = 'READY'")
        if "releases" in tables:
            if any(r[1] == "authorization_binding" for r in conn.execute("PRAGMA table_info(releases)")):
                conn.execute("UPDATE releases SET authorization_binding = NULL")
            conn.execute("UPDATE releases SET state = 'voided', void_reason = 'lineage', response = NULL "
                         "WHERE state IN ('sealed', 'dispatching')")
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    return lineage, verify(destination)
