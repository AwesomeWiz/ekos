"""A2 maintenance: event application, reconciliation, policy epochs, fenced install, outbox.

Proposal r1 §2.4–§2.9; contracts C-09 to C-11, C-13, C-15, C-16.

Every public write is ONE ledger unit (``BEGIN IMMEDIATE``): fact versions, scope and coverage
state, invalidation of affected evidence, epoch heads, the event record and the outbox message
commit together or not at all (I6). Evidence content (rows, witnesses, guards) is produced by A1;
this module only persists, matches and fences it.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from .dependencies import (
    UNSCOPED, WILDCARD, Hit, Image, LogicalGuard, broad_relation, fact_dependents, matching_evidence,
    partition_matches, record_dependents,
)
from .events import ChangeEvent, EventReceipt, VersionDraft
from .issue_model import IssueFactVersion
from .model import FactReference, FactVersion, Ownership, validate_identifier
from .store import CoverageClaim, Fence, IdempotencyConflict, Ledger, LedgerIntegrityError, ReadView
from .store_codec import canonical, encode_version


@dataclass(frozen=True, slots=True)
class EvidenceDraft:
    """Complete evidence produced by A1 for one canonical key (C-13). Never truncated."""

    tenant: str
    canonical_key: str
    result: object
    witnesses: tuple[tuple[str, str, FactReference], ...]  # (row_id, witness_id, fact version)
    record_dependencies: tuple[FactReference, ...]
    guards: tuple[LogicalGuard, ...]
    compile_epoch: int


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    evidence_id: str
    canonical_key: str
    state: str
    result: object
    compile_epoch: int
    policy_epoch: int
    coverage_generation: int
    mapping_generation: int


def evidence_id(tenant: str, canonical_key: str) -> str:
    return hashlib.sha256(f"{tenant}\x1f{canonical_key}".encode("utf-8")).hexdigest()[:32]


_CONTENT_IGNORED = frozenset({"tx_from", "tx_to", "content_hash"})


def _same_content(stored, encoded: dict) -> bool:
    """A re-sent draft equals an open version when everything but its transaction interval matches."""
    return all(stored[key] == value for key, value in encoded.items() if key not in _CONTENT_IGNORED)


def _mint(tenant: str, fact_id: str, draft: VersionDraft, epoch: int):
    fact_type = FactVersion if isinstance(draft.fields, Ownership) else IssueFactVersion
    return fact_type(FactReference(tenant, fact_id, draft.version), draft.fields, draft.valid_from, draft.valid_to,
                     epoch, None, draft.resource_id, draft.source, draft.time_basis,
                     additional_resources=draft.additional_resources, additional_sources=draft.additional_sources)


class Maintenance:
    def __init__(self, ledger: Ledger, *, max_evidence_bytes: int | None = None):
        self.ledger = ledger
        self.max_evidence_bytes = max_evidence_bytes

    # ---------------------------------------------------------------- shared unit helpers

    @staticmethod
    def _next_epoch(conn) -> int:
        return conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0] + 1

    @staticmethod
    def _scope(conn, tenant: str, instance: str, scope_id: str):
        row = conn.execute("SELECT * FROM source_scopes WHERE tenant = ? AND source_instance = ? AND scope_id = ?",
                           (tenant, instance, scope_id)).fetchone()
        if row is None:
            raise LedgerIntegrityError(f"Source scope {instance}/{scope_id} is not registered.")
        return row

    @staticmethod
    def _partitions(conn, tenant: str, instance: str, scope_id: str) -> list[tuple[str, str]]:
        return [(r["relation"], r["partition_key"]) for r in conn.execute(
            "SELECT relation, partition_key FROM scope_partitions WHERE tenant = ? AND source_instance = ? "
            "AND scope_id = ?", (tenant, instance, scope_id))]

    def _set_scope_status(self, conn, tenant, instance, scope_id, status, epoch, reason, last_sequence) -> bool:
        row = self._scope(conn, tenant, instance, scope_id)
        conn.execute("UPDATE source_scopes SET status = ?, gap_reason = ?, updated_epoch = ?, last_sequence = ? "
                     "WHERE tenant = ? AND source_instance = ? AND scope_id = ?",
                     (status, reason, epoch, last_sequence, tenant, instance, scope_id))
        if row["status"] == status:
            return False
        for relation, key in self._partitions(conn, tenant, instance, scope_id):
            Ledger._write_coverage(conn, tenant, CoverageClaim(relation, key, status == "complete",
                                                               reason or status), epoch)
        return True

    @staticmethod
    def _mark_dirty(conn, tenant: str, epoch: int, hits: Iterable[Hit]) -> int:
        first: dict[str, Hit] = {}
        for hit in hits:
            first.setdefault(hit.evidence_id, hit)
        dirtied = 0
        for eid, hit in first.items():
            changed = conn.execute("UPDATE evidence SET state = 'DIRTY' WHERE tenant = ? AND evidence_id = ? "
                                   "AND state = 'READY'", (tenant, eid)).rowcount
            if changed:
                dirtied += 1
                conn.execute("INSERT INTO invalidations (epoch, tenant, evidence_id, reason, detail) "
                             "VALUES (?, ?, ?, ?, ?)", (epoch, tenant, eid, hit.reason, hit.detail))
        return dirtied

    @staticmethod
    def _outbox(conn, tenant: str, epoch: int, topic: str, payload: dict) -> None:
        conn.execute("INSERT INTO outbox (epoch, tenant, topic, payload) VALUES (?, ?, ?, ?)",
                     (epoch, tenant, topic, canonical(payload)))

    @staticmethod
    def _current(rows: list) -> dict | None:
        """The version that decides scope membership: the open-ended one, else the latest valid_from."""
        if not rows:
            return None
        return max(rows, key=lambda r: (r["valid_to"] is None, r["valid_from"], r["version"]))

    def _check_membership(self, conn, tenant, instance, scope_id, rows: Iterable[dict]) -> None:
        """A fact belongs to the scope whose partition holds its CURRENT version. Earlier valid-time
        intervals (e.g. before a project move) travel with the fact and are asserted by that scope."""
        current = self._current(list(rows))
        if current is None:
            return
        partitions = self._partitions(conn, tenant, instance, scope_id)
        if not any(relation == current["relation"]
                   and partition_matches(current["relation"], current["k1"], current["k2"], key)
                   for relation, key in partitions):
            raise LedgerIntegrityError(
                f"Fact {current['fact_id']} ({current['relation']}) is outside scope {instance}/{scope_id}.")

    def _replace_fact(self, conn, tenant: str, fact_id: str, drafts: tuple[VersionDraft, ...], epoch: int,
                      instance: str, scope_id: str) -> tuple[list[Hit], dict]:
        """Make ``drafts`` the complete set of open versions of ``fact_id``. Returns hits and the delta."""
        open_rows = conn.execute("SELECT * FROM fact_versions WHERE tenant = ? AND fact_id = ? AND tx_to IS NULL",
                                 (tenant, fact_id)).fetchall()
        open_by_version = {row["version"]: row for row in open_rows}
        new_facts = [_mint(tenant, fact_id, draft, epoch) for draft in drafts]
        encoded = {fact.key.version: encode_version(fact) for fact in new_facts}
        # The reporting scope must cover what it asserts. A move closes the old version wherever it was
        # (the new owner scope reports it); a pure deletion must come from the scope holding the fact.
        self._check_membership(conn, tenant, instance, scope_id,
                               list(encoded.values()) if encoded else [dict(r) for r in open_rows])

        keep = {v for v, row in encoded.items() if v in open_by_version and _same_content(open_by_version[v], row)}
        close = [row for v, row in open_by_version.items() if v not in keep]
        insert = [fact for fact in new_facts if fact.key.version not in keep]
        for row in close:
            conn.execute("UPDATE fact_versions SET tx_to = ? WHERE tenant = ? AND fact_id = ? AND version = ?",
                         (epoch, tenant, fact_id, row["version"]))
        for fact in insert:
            Ledger._insert_version(conn, fact)  # rejects a reused version id with other content (L1)
        Ledger._check_overlaps(conn, tenant, {fact_id})

        hits = record_dependents(conn, tenant, [FactReference(tenant, fact_id, r["version"]) for r in close])
        hits += matching_evidence(conn, tenant, [Image.from_row(r) for r in close])
        hits += matching_evidence(conn, tenant, [Image.from_row(encoded[f.key.version]) for f in insert])
        delta = {"fact_id": fact_id, "closed": [r["version"] for r in close],
                 "inserted": [{k: v for k, v in encoded[f.key.version].items() if k != "content_hash"} for f in insert]}
        return hits, delta

    # ---------------------------------------------------------------- scopes

    def register_scope(self, tenant: str, source_instance: str, scope_id: str,
                       partitions: Iterable[tuple[str, str]]) -> int:
        """Register a connector scope. It starts uncertified ('gap') until its first reconciliation."""
        partitions = tuple(partitions)
        if not partitions:
            raise ValueError("A scope certifies at least one partition.")
        with self.ledger._write() as conn:
            epoch = self._next_epoch(conn)
            if conn.execute("SELECT 1 FROM source_scopes WHERE tenant = ? AND source_instance = ? AND scope_id = ?",
                            (tenant, source_instance, scope_id)).fetchone():
                raise LedgerIntegrityError("The scope is already registered.")
            conn.execute("INSERT INTO source_scopes VALUES (?, ?, ?, 'gap', 0, 'never reconciled', ?)",
                         (tenant, source_instance, scope_id, epoch))
            for relation, key in partitions:
                try:
                    conn.execute("INSERT INTO scope_partitions VALUES (?, ?, ?, ?, ?)",
                                 (tenant, source_instance, scope_id, relation, key))
                except Exception as error:
                    raise LedgerIntegrityError(f"Partition {relation}/{key} already belongs to a scope.") from error
                Ledger._write_coverage(conn, tenant, CoverageClaim(relation, key, False, "never reconciled"), epoch)
            Ledger._record_commit(conn, tenant, epoch, "versions", f"scope:{tenant}:{source_instance}:{scope_id}",
                                  canonical(sorted(partitions)))
            Ledger._bump(conn, tenant, data=False, coverage=True, mapping=False, epoch=epoch)
            return epoch

    def scope_status(self, tenant: str, source_instance: str, scope_id: str) -> dict:
        conn = self.ledger._connect()
        try:
            return dict(self._scope(conn, tenant, source_instance, scope_id))
        finally:
            conn.close()

    def mark_gap(self, tenant: str, source_instance: str, scope_id: str, reason: str) -> int:
        """Decertify a scope (e.g. a record could not be normalized) until its next reconciliation."""
        with self.ledger._write() as conn:
            scope = self._scope(conn, tenant, source_instance, scope_id)
            epoch = self._next_epoch(conn)
            changed = self._set_scope_status(conn, tenant, source_instance, scope_id, "gap", epoch, reason,
                                             scope["last_sequence"])
            Ledger._record_commit(conn, tenant, epoch, "versions", f"gap:{tenant}:{source_instance}:{scope_id}:{epoch}",
                                  hashlib.sha256(reason.encode("utf-8")).hexdigest())
            Ledger._bump(conn, tenant, data=False, coverage=changed, mapping=False, epoch=epoch)
            if changed:
                self._outbox(conn, tenant, epoch, "ledger.change", {"event_id": None, "disposition": "gap",
                                                                   "delta": None,
                                                                   "scope": [source_instance, scope_id, "gap"]})
            return epoch

    def event_applied(self, tenant: str, event_id: str) -> bool:
        conn = self.ledger._connect()
        try:
            return conn.execute("SELECT 1 FROM change_events WHERE tenant = ? AND event_id = ?",
                                (tenant, event_id)).fetchone() is not None
        finally:
            conn.close()

    # ---------------------------------------------------------------- A2: apply(event)

    def apply(self, event: ChangeEvent) -> EventReceipt:
        payload_hash = event.payload_hash()
        with self.ledger._write() as conn:
            seen = conn.execute("SELECT * FROM change_events WHERE tenant = ? AND event_id = ?",
                                (event.tenant, event.event_id)).fetchone()
            if seen is not None:
                if seen["payload_hash"] != payload_hash:
                    raise IdempotencyConflict(f"Event {event.event_id!r} was already applied with another payload.")
                return EventReceipt(event.tenant, event.event_id, seen["committed_epoch"], "duplicate",
                                    seen["disposition"], seen["dirty_count"])
            scope = self._scope(conn, event.tenant, event.source_instance, event.source_scope)
            epoch = self._next_epoch(conn)
            last, status, reason = scope["last_sequence"], scope["status"], scope["gap_reason"]
            hits: list[Hit] = []
            delta = None

            if event.source_sequence <= last:
                # An unseen event older than what we already applied: never apply it over newer state.
                disposition, status, reason = "late_not_applied", "gap", "late or reordered event"
            elif event.operation == "unknown_change":
                disposition, status, reason = "unknown_change", "unknown_change", "change with unknown content"
                hits += fact_dependents(conn, event.tenant, event.fact_id)
                hits += broad_relation(conn, event.tenant, event.relation, "unknown image")
            else:
                if event.source_sequence > last + 1:
                    disposition, status, reason = "applied_after_gap", "gap", "sequence gap"
                else:
                    disposition = "applied"
                hits, delta = self._replace_fact(conn, event.tenant, event.fact_id, event.drafts, epoch,
                                                 event.source_instance, event.source_scope)

            coverage_changed = self._set_scope_status(conn, event.tenant, event.source_instance, event.source_scope,
                                                      status, epoch, reason, max(last, event.source_sequence))
            dirty = self._mark_dirty(conn, event.tenant, epoch, hits)
            data_changed = bool(delta and (delta["closed"] or delta["inserted"]))
            Ledger._record_commit(conn, event.tenant, epoch, "versions", f"event:{event.tenant}:{event.event_id}",
                                  payload_hash)
            Ledger._bump(conn, event.tenant, data=data_changed, coverage=coverage_changed, mapping=False, epoch=epoch)
            if data_changed or coverage_changed or dirty:
                self._outbox(conn, event.tenant, epoch, "ledger.change", {
                    "event_id": event.event_id, "disposition": disposition, "delta": delta,
                    "scope": [event.source_instance, event.source_scope, status]})
            conn.execute("INSERT INTO change_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (event.tenant, event.event_id, event.source_instance, event.source_scope,
                          event.source_sequence, event.operation, disposition, payload_hash, epoch, dirty))
            return EventReceipt(event.tenant, event.event_id, epoch, "applied", disposition, dirty)

    # ---------------------------------------------------------------- reconciliation

    def reconcile(self, tenant: str, source_instance: str, scope_id: str, *, through_sequence: int,
                  snapshot: Mapping[str, tuple[VersionDraft, ...]], reconciliation_id: str) -> dict:
        """Apply an authoritative full snapshot of a scope and certify it complete.

        Facts open in the ledger within the scope's partitions but absent from ``snapshot`` are
        deleted (deletion discovery). Everything happens in one unit.
        """
        with self.ledger._write() as conn:
            unit = f"reconcile:{tenant}:{source_instance}:{scope_id}:{reconciliation_id}"
            digest = hashlib.sha256(canonical({"through": through_sequence, "snapshot": {
                fact_id: [d.digest() for d in drafts] for fact_id, drafts in sorted(snapshot.items())}}).encode()).hexdigest()
            done = conn.execute("SELECT epoch, payload_hash FROM commits WHERE unit_id = ?", (unit,)).fetchone()
            if done is not None:
                if done["payload_hash"] != digest:
                    raise IdempotencyConflict("Reconciliation id reused with another snapshot.")
                return {"epoch": done["epoch"], "status": "duplicate"}
            scope = self._scope(conn, tenant, source_instance, scope_id)
            epoch = self._next_epoch(conn)
            partitions = self._partitions(conn, tenant, source_instance, scope_id)
            by_fact: dict[str, list] = {}
            for row in conn.execute("SELECT fact_id, version, relation, k1, k2, valid_from, valid_to FROM fact_versions "
                                    "WHERE tenant = ? AND tx_to IS NULL", (tenant,)):
                by_fact.setdefault(row["fact_id"], []).append(row)
            in_scope = set()
            for fact_id, rows in by_fact.items():
                row = self._current(rows)
                if any(rel == row["relation"] and partition_matches(rel, row["k1"], row["k2"], key)
                       for rel, key in partitions):
                    in_scope.add(fact_id)
            hits, deltas = [], []
            for fact_id in sorted(in_scope | set(snapshot)):
                fact_hits, delta = self._replace_fact(conn, tenant, fact_id, tuple(snapshot.get(fact_id, ())), epoch,
                                                      source_instance, scope_id)
                hits += fact_hits
                if delta["closed"] or delta["inserted"]:
                    deltas.append(delta)
            coverage_changed = self._set_scope_status(conn, tenant, source_instance, scope_id, "complete", epoch, None,
                                                      max(scope["last_sequence"], through_sequence))
            dirty = self._mark_dirty(conn, tenant, epoch, hits)
            Ledger._record_commit(conn, tenant, epoch, "versions", unit, digest)
            Ledger._bump(conn, tenant, data=bool(deltas), coverage=coverage_changed, mapping=False, epoch=epoch)
            self._outbox(conn, tenant, epoch, "ledger.reconcile", {
                "scope": [source_instance, scope_id], "deltas": deltas,
                "deleted": [d["fact_id"] for d in deltas if not d["inserted"]]})
            return {"epoch": epoch, "status": "applied", "changed_facts": len(deltas),
                    "deleted": sum(1 for d in deltas if not d["inserted"]), "dirty": dirty}

    # ---------------------------------------------------------------- policy (semantics: A3 / Antony)

    def apply_policy_change(self, tenant: str, change_id: str, payload: dict) -> dict:
        """Persist a policy transition and advance the tenant policy epoch atomically (C-06 storage side)."""
        with self.ledger._write() as conn:
            return self._publish_policy(conn, tenant, change_id, payload)

    def _publish_policy(self, conn, tenant, change_id, payload):
        body = canonical(payload)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        seen = conn.execute("SELECT * FROM policy_changes WHERE tenant = ? AND change_id = ?",
                            (tenant, change_id)).fetchone()
        if seen is not None:
            if seen["payload_hash"] != digest:
                raise IdempotencyConflict("Policy change id reused with another payload.")
            return {"policy_epoch": seen["policy_epoch"], "status": "duplicate"}
        epoch = self._next_epoch(conn)
        conn.execute("INSERT INTO tenant_heads (tenant) VALUES (?) ON CONFLICT (tenant) DO NOTHING", (tenant,))
        conn.execute("UPDATE tenant_heads SET policy_epoch = policy_epoch + 1 WHERE tenant = ?", (tenant,))
        policy_epoch = conn.execute("SELECT policy_epoch FROM tenant_heads WHERE tenant = ?", (tenant,)).fetchone()[0]
        conn.execute("INSERT INTO policy_changes VALUES (?, ?, ?, ?, ?, ?)",
                     (tenant, change_id, policy_epoch, epoch, digest, body))
        Ledger._record_commit(conn, tenant, epoch, "versions", f"policy:{tenant}:{change_id}", digest)
        self._outbox(conn, tenant, epoch, "ledger.policy", {"change_id": change_id, "policy_epoch": policy_epoch})
        return {"policy_epoch": policy_epoch, "status": "applied", "epoch": epoch}

    def publish_permission_snapshot(self, tenant: str, source: str, scope: str, denied: Iterable[str],
                                    *, expected: Fence | None = None, event_id: str | None = None):
        """Install one full source observation and its cursor atomically.

        For asynchronous deliveries pass the pre-fetch Fence and a stable source event ID.
        Legacy callers submit authoritative snapshots in writer-admission order.
        """
        if event_id is not None and (not isinstance(event_id, str) or not event_id or expected is None):
            raise ValueError("Source events require an identity and pre-fetch fence")
        for identifier in (tenant, source, scope):
            validate_identifier(identifier)
        if event_id is not None:
            validate_identifier(event_id)
        if isinstance(denied, (str, bytes, Mapping)):
            raise ValueError("A permission snapshot requires a collection of resource identifiers")
        resources = list(denied)
        for resource in resources:
            validate_identifier(resource)
        resources = sorted(set(resources))
        body = {"source": source, "scope": scope, "deny": resources}
        digest = hashlib.sha256(canonical(resources).encode()).hexdigest()
        # Legacy digest-only cursors could describe a state never committed to policy.
        cursor_value = "v2:" + digest
        key = (tenant, source, scope, "acl")
        with self.ledger._write() as conn:
            lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
            current = ReadView(conn, tenant, lineage, 0).fence()
            if expected is not None and (expected.tenant != tenant or expected.lineage_id != lineage):
                raise LedgerIntegrityError("Wrong policy authority")
            cursor = conn.execute(
                "SELECT value, updated_epoch FROM connector_cursors WHERE tenant=? AND source_instance=? "
                "AND scope_id=? AND name=?", key).fetchone()
            if event_id is None:
                predecessor = cursor["updated_epoch"] if cursor else None
                identity = ["observation", lineage, source, scope, predecessor, digest]
            else:
                identity = ["event", lineage, source, scope, event_id]
            change_id = "acl:" + hashlib.sha256(canonical(identity).encode()).hexdigest()
            if event_id is not None and conn.execute(
                    "SELECT 1 FROM policy_changes WHERE tenant=? AND change_id=?", (tenant, change_id)).fetchone():
                return self._publish_policy(conn, tenant, change_id, body)
            if expected is not None and current.policy_epoch != expected.policy_epoch:
                raise LedgerIntegrityError("Stale policy observation; refetch from source")
            if event_id is None and cursor and cursor["value"] == cursor_value:
                return None
            result = self._publish_policy(conn, tenant, change_id, body)
            conn.execute("INSERT INTO connector_cursors VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT "
                         "(tenant, source_instance, scope_id, name) DO UPDATE SET value=excluded.value, "
                         "updated_epoch=excluded.updated_epoch", (*key, cursor_value, result["epoch"]))
            return result

    # ---------------------------------------------------------------- fence and install (C-16)

    def fence(self, tenant: str) -> Fence:
        with self.ledger.read_view(tenant) as view:
            return view_fence(view)

    def install(self, fence: Fence, draft: EvidenceDraft) -> str:
        """Atomically replace evidence + witnesses + both indexes if the fence still holds.

        Returns 'installed', 'stale' (heads moved since the read; nothing written) or 'bypassed'
        (over the configured byte ceiling; nothing written).
        """
        if draft.tenant != fence.tenant:
            raise LedgerIntegrityError("Draft and fence belong to different tenants.")
        if not draft.guards:
            raise LedgerIntegrityError("Every evidence needs at least one guard, even for an empty result.")
        result = canonical(draft.result)
        size = len(result.encode("utf-8")) + 64 * (len(draft.witnesses) + len(draft.record_dependencies)
                                                   + len(draft.guards))
        if self.max_evidence_bytes is not None and size > self.max_evidence_bytes:
            return "bypassed"
        eid = evidence_id(draft.tenant, draft.canonical_key)
        with self.ledger._write() as conn:
            lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
            current = view_fence(ReadView(conn, draft.tenant, lineage, 0))
            if current != fence:
                return "stale"
            for reference in {*draft.record_dependencies, *(w[2] for w in draft.witnesses)}:
                if reference.tenant != draft.tenant or conn.execute(
                        "SELECT 1 FROM fact_versions WHERE tenant = ? AND fact_id = ? AND version = ?",
                        (reference.tenant, reference.fact_id, reference.version)).fetchone() is None:
                    raise LedgerIntegrityError("Evidence references a fact version the ledger does not hold.")
            for table in ("witnesses", "record_dependencies", "predicate_guards", "evidence"):
                conn.execute(f"DELETE FROM {table} WHERE tenant = ? AND evidence_id = ?", (draft.tenant, eid))
            conn.execute("INSERT INTO evidence VALUES (?, ?, ?, 'READY', ?, ?, ?, ?, ?, ?)",
                         (draft.tenant, eid, draft.canonical_key, result, draft.compile_epoch, fence.policy_epoch,
                          fence.coverage_generation, fence.mapping_generation, size))
            conn.executemany("INSERT INTO witnesses VALUES (?, ?, ?, ?, ?, ?)",
                             [(draft.tenant, eid, row, wid, ref.fact_id, ref.version) for row, wid, ref in draft.witnesses])
            conn.executemany("INSERT INTO record_dependencies VALUES (?, ?, ?, ?)",
                             [(draft.tenant, r.fact_id, r.version, eid) for r in set(draft.record_dependencies)])
            conn.executemany("INSERT INTO predicate_guards VALUES (?, ?, ?, ?, ?)",
                             [(draft.tenant, g.relation, g.key_kind, g.key_value, eid) for g in set(draft.guards)])
            return "installed"

    def lookup(self, tenant: str, canonical_key: str) -> EvidenceRecord | None:
        conn = self.ledger._connect()
        try:
            row = conn.execute("SELECT * FROM evidence WHERE tenant = ? AND canonical_key = ?",
                               (tenant, canonical_key)).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return EvidenceRecord(row["evidence_id"], row["canonical_key"], row["state"], json.loads(row["result"]),
                              row["compile_epoch"], row["policy_epoch"], row["coverage_generation"],
                              row["mapping_generation"])

    def reusable(self, tenant: str, canonical_key: str) -> EvidenceRecord | None:
        """Evidence eligible for reuse: READY and stamped with the tenant's current policy, coverage
        and mapping generations, read in one view. A3 still revalidates at its seal point."""
        with self.ledger.read_view(tenant) as view:
            row = view.conn.execute("SELECT * FROM evidence WHERE tenant = ? AND canonical_key = ?",
                                    (tenant, canonical_key)).fetchone()
            fence = view.fence()
        if row is None or row["state"] != "READY":
            return None
        if (row["policy_epoch"], row["coverage_generation"], row["mapping_generation"]) != (
                fence.policy_epoch, fence.coverage_generation, fence.mapping_generation):
            return None
        return EvidenceRecord(row["evidence_id"], row["canonical_key"], row["state"], json.loads(row["result"]),
                              row["compile_epoch"], row["policy_epoch"], row["coverage_generation"],
                              row["mapping_generation"])

    def evict(self, tenant: str, canonical_key: str) -> bool:
        """Remove one complete entry and all of its postings in one unit (never a partial set)."""
        eid = evidence_id(tenant, canonical_key)
        with self.ledger._write() as conn:
            removed = conn.execute("DELETE FROM evidence WHERE tenant = ? AND evidence_id = ?", (tenant, eid)).rowcount
            for table in ("witnesses", "record_dependencies", "predicate_guards"):
                conn.execute(f"DELETE FROM {table} WHERE tenant = ? AND evidence_id = ?", (tenant, eid))
            return bool(removed)

    def invalidations(self, tenant: str) -> list[dict]:
        conn = self.ledger._connect()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM invalidations WHERE tenant = ? ORDER BY invalidation_id",
                                                  (tenant,))]
        finally:
            conn.close()

    # ---------------------------------------------------------------- outbox (at-least-once delivery)

    def outbox_fetch(self, projection: str, limit: int = 100) -> list[dict]:
        conn = self.ledger._connect()
        try:
            row = conn.execute("SELECT last_seq FROM projection_state WHERE projection = ?", (projection,)).fetchone()
            after = row[0] if row else 0
            dead = {r[0] for r in conn.execute("SELECT seq FROM dead_letters WHERE projection = ?", (projection,))}
            rows = conn.execute("SELECT * FROM outbox WHERE seq > ? ORDER BY seq LIMIT ?", (after, limit)).fetchall()
        finally:
            conn.close()
        return [{"seq": r["seq"], "epoch": r["epoch"], "tenant": r["tenant"], "topic": r["topic"],
                 "payload": json.loads(r["payload"])} for r in rows if r["seq"] not in dead]

    def outbox_ack(self, projection: str, seq: int, epoch: int) -> int:
        """Advance the projection watermark (never backwards). Only call after a successful apply."""
        with self.ledger._write() as conn:
            conn.execute("INSERT INTO projection_state (projection) VALUES (?) ON CONFLICT (projection) DO NOTHING",
                         (projection,))
            conn.execute("UPDATE projection_state SET last_seq = MAX(last_seq, ?), last_epoch = MAX(last_epoch, ?), "
                         "last_error = NULL WHERE projection = ?", (seq, epoch, projection))
            return conn.execute("SELECT last_seq FROM projection_state WHERE projection = ?", (projection,)).fetchone()[0]

    def outbox_fail(self, projection: str, seq: int, error: str, *, max_attempts: int = 5) -> str:
        """Record a failed delivery. Returns 'retry', or 'dead_lettered' once ``max_attempts`` is reached."""
        error = error[:500]
        with self.ledger._write() as conn:
            conn.execute("INSERT INTO projection_state (projection) VALUES (?) ON CONFLICT (projection) DO NOTHING",
                         (projection,))
            conn.execute("UPDATE projection_state SET failures = failures + 1, last_error = ? WHERE projection = ?",
                         (error, projection))
            conn.execute("INSERT INTO delivery_attempts VALUES (?, ?, 1, ?) ON CONFLICT (projection, seq) "
                         "DO UPDATE SET attempts = attempts + 1, last_error = excluded.last_error",
                         (projection, seq, error))
            attempts = conn.execute("SELECT attempts FROM delivery_attempts WHERE projection = ? AND seq = ?",
                                    (projection, seq)).fetchone()[0]
            if attempts < max_attempts:
                return "retry"
            conn.execute("INSERT INTO dead_letters VALUES (?, ?, ?, ?) ON CONFLICT (projection, seq) DO NOTHING",
                         (projection, seq, error, attempts))
            return "dead_lettered"

    def dead_letters(self, projection: str) -> list[dict]:
        conn = self.ledger._connect()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM dead_letters WHERE projection = ? ORDER BY seq",
                                                  (projection,))]
        finally:
            conn.close()

    def projection_state(self, projection: str) -> dict:
        conn = self.ledger._connect()
        try:
            row = conn.execute("SELECT * FROM projection_state WHERE projection = ?", (projection,)).fetchone()
        finally:
            conn.close()
        return dict(row) if row else {"projection": projection, "last_seq": 0, "last_epoch": 0, "failures": 0}



def view_fence(view: ReadView) -> Fence:
    return view.fence()
