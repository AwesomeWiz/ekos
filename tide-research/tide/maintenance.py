"""A2 maintenance: event application, reconciliation, policy epochs, fenced install, outbox.

Proposal r1 §2.4–§2.9; contracts C-09 to C-11, C-13, C-15, C-16.

Every public write is ONE ledger unit (``BEGIN IMMEDIATE``): fact versions, scope and coverage
state, invalidation of affected evidence, epoch heads, the event record and the outbox message
commit together or not at all (I6). Evidence content (rows, witnesses, guards) is produced by A1;
this module only persists, matches and fences it.
"""

import hashlib
import json
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime

from .dependencies import (
    UNSCOPED, WILDCARD, Hit, Image, LogicalGuard, broad_relation, fact_dependents, matching_evidence,
    partition_matches, record_dependents,
)
from .events import ChangeEvent, EventReceipt, VersionDraft
from .issue_model import IssueFactVersion
from .issue_snapshot import WorkflowMapping
from .model import FactReference, FactVersion, Ownership, SourceReference, validate_identifier
from .store import (
    CoverageClaim, Fence, IdempotencyConflict, Ledger, LedgerIntegrityError, ReadView, mapping_from_row,
)
from .store_codec import canonical, decode_version, encode_version, from_us, to_us


@dataclass(frozen=True, slots=True)
class EvidenceDraft:
    """Complete evidence produced by A1 for one canonical key (C-13). Never truncated."""

    tenant: str
    canonical_key: str
    result: object
    witnesses: tuple[tuple[str, str, FactReference], ...]  # (row_id, witness_id, fact version)
    record_dependencies: tuple[FactReference, ...]
    guards: tuple[LogicalGuard, ...]
    compile_epoch: int  # the known epoch the answer was evaluated at (install refuses one below the fence's
                        # data epoch: a latest-mode answer read before the newest data change is stale)
    # A1 metadata agreed in the closure handoff (optional until production A1 exists):
    coverage: tuple[tuple[str, str], ...] = ()  # (relation, partition) certificates the answer relied on
    expires_at: datetime | None = None          # first valid instant at which the answer may change
    # S-1: the source references the answer relied on (A1 ``dependencies.sources``). Not indexed separately:
    # a source reference is part of the immutable fact version that carries it (its content hash covers
    # it, L1), so a source change is a new fact version and the record dependency on the old one fires.
    # Install only verifies that every listed source is carried by a dependent fact version.
    sources: tuple[SourceReference, ...] = ()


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
_INF = 2 ** 63 - 1
_EVIDENCE_TABLES = ("witnesses", "record_dependencies", "predicate_guards", "coverage_dependencies", "evidence")


def _same_content(stored, encoded: dict) -> bool:
    """A re-sent draft equals an open version when everything but its transaction interval matches."""
    return all(stored[key] == value for key, value in encoded.items() if key not in _CONTENT_IGNORED)


def _interval(row) -> tuple[int, int]:
    return (-_INF if row["valid_from"] is None else row["valid_from"],
            _INF if row["valid_to"] is None else row["valid_to"])


def _subtract(intervals: list[tuple[int, int]], cover: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """Half-open interval difference: the parts of ``intervals`` not covered by ``cover``."""
    out = list(intervals)
    for a, b in cover:
        out = [piece for x, y in out
               for piece in ([(x, y)] if b <= x or y <= a else [p for p in ((x, a), (b, y)) if p[0] < p[1]])]
    return out


def _bound(value: int) -> int | None:
    return None if value in (-_INF, _INF) else value


@dataclass
class _Effects:
    """Cross-scope consequences collected during one unit and applied once at its end."""

    reporting: tuple[str, str]
    decertify: dict = None   # (instance, scope_id) -> reason
    audits: list = None
    self_gap: str | None = None  # the reporting scope must reconcile too (an event withdrew others' history)

    def __post_init__(self) -> None:
        self.decertify, self.audits = {}, []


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

    def _set_scope_status(self, conn, tenant, instance, scope_id, status, epoch, reason, last_sequence, *,
                          certificate: dict | None = None) -> tuple[bool, list[Hit]]:
        """Move a scope to ``status`` and rewrite its partitions' certificates when that changes, or
        always when ``certificate`` (a reconciliation: valid bounds and generation) is given.

        Returns whether the certified meaning changed (complete flag or valid interval), which bumps
        the coverage generation, and the evidence to dirty when certification was lost.
        """
        row = self._scope(conn, tenant, instance, scope_id)
        conn.execute("UPDATE source_scopes SET status = ?, gap_reason = ?, updated_epoch = ?, last_sequence = ? "
                     "WHERE tenant = ? AND source_instance = ? AND scope_id = ?",
                     (status, reason, epoch, last_sequence, tenant, instance, scope_id))
        if row["status"] == status and certificate is None:
            return False, []
        complete = status == "complete"
        valid_from = valid_to = None
        generation = row["generation"]
        if certificate is not None:
            valid_from, valid_to = certificate.get("valid_from"), certificate.get("valid_to")
            generation = certificate.get("generation", generation)
        changed = row["status"] != status
        partitions = self._partitions(conn, tenant, instance, scope_id)
        for relation, key in partitions:
            current = conn.execute("SELECT complete, valid_from, valid_to FROM coverage WHERE tenant = ? AND "
                                   "relation = ? AND partition_key = ? AND tx_to IS NULL AND source_instance = ? "
                                   "AND scope_id = ?", (tenant, relation, key, instance, scope_id)).fetchone()
            if current is None or (current["complete"], current["valid_from"], current["valid_to"]) != (
                    int(complete), valid_from, valid_to):
                changed = True
            Ledger._write_coverage(conn, tenant, CoverageClaim(
                relation, key, complete, reason or status, valid_from=from_us(valid_from), valid_to=from_us(valid_to),
                source_instance=instance, scope_id=scope_id, generation=generation, watermark=last_sequence), epoch)
        lost = row["status"] == "complete" and not complete
        return changed, (self._coverage_hits(conn, tenant, instance, partitions) if lost else [])

    @staticmethod
    def _coverage_hits(conn, tenant: str, instance: str, partitions: Iterable[tuple[str, str]]) -> list[Hit]:
        """Evidence that relied on a lost partition or on its move frontier (the read side treats them
        as one certification unit): guards on those keys or the relation wildcard, declared coverage
        dependencies, and record dependencies on facts stored in those partitions."""
        hits: list[Hit] = []
        for relation in sorted({relation for relation, _ in partitions}):
            keys = {key for r, key in partitions if r == relation} | {r["partition_key"] for r in conn.execute(
                "SELECT partition_key FROM scope_partitions WHERE tenant = ? AND relation = ? AND source_instance = ?",
                (tenant, relation, instance))}
            marks = ",".join("?" * len(keys))
            why = f"coverage lost: {relation} frontier of {instance}"
            for sql in (f"SELECT DISTINCT evidence_id FROM predicate_guards WHERE tenant = ? AND relation = ? "
                        f"AND key_value IN ({marks}, '{WILDCARD}')",
                        f"SELECT DISTINCT evidence_id FROM coverage_dependencies WHERE tenant = ? AND relation = ? "
                        f"AND partition_key IN ({marks}, '{WILDCARD}')"):
                hits += [Hit(r[0], "coverage", why) for r in conn.execute(sql, (tenant, relation, *keys))]
            unscoped = " OR fv.k2 IS NULL" if UNSCOPED in keys or WILDCARD in keys else ""
            everything = " OR 1" if WILDCARD in keys else ""
            hits += [Hit(r[0], "coverage", why) for r in conn.execute(
                f"SELECT DISTINCT rd.evidence_id FROM record_dependencies rd JOIN fact_versions fv ON "
                f"fv.tenant = rd.tenant AND fv.fact_id = rd.fact_id AND fv.version = rd.version "
                f"WHERE rd.tenant = ? AND fv.relation = ? AND (fv.k1 IN ({marks}) OR fv.k2 IN ({marks})"
                f"{unscoped}{everything})", (tenant, relation, *keys, *keys))]
        return hits

    @staticmethod
    def _owners(conn, tenant: str, relation: str, k1, k2) -> list:
        """Every scope partition that can hold a row, exact keys before whole-relation partitions (0009: several
        instances, or several scopes of one instance, may hold the same key)."""
        rows = conn.execute("SELECT * FROM scope_partitions WHERE tenant = ? AND relation = ?",
                            (tenant, relation)).fetchall()
        matching = [r for r in rows if partition_matches(relation, k1, k2, r["partition_key"])]
        matching.sort(key=lambda r: (r["partition_key"] == WILDCARD, r["source_instance"], r["scope_id"],
                                     r["partition_key"]))
        return matching

    @classmethod
    def _owner(cls, conn, tenant: str, relation: str, k1, k2, prefer: tuple[str, str] | None = None):
        """The partition that holds a row: the preferred scope's own partition when it has one (the reporting
        scope of a write), otherwise the first matching partition in a deterministic order."""
        matching = cls._owners(conn, tenant, relation, k1, k2)
        if prefer is not None:
            own = [r for r in matching if (r["source_instance"], r["scope_id"]) == prefer]
            if own:
                return own[0]
        return matching[0] if matching else None

    def _apply_effects(self, conn, tenant: str, epoch: int, effects: _Effects) -> tuple[bool, list[Hit]]:
        """Decertify the other scopes a unit affected and write its move audit (same unit)."""
        changed, hits = False, []
        for (instance, scope_id), reason in sorted(effects.decertify.items()):
            scope = self._scope(conn, tenant, instance, scope_id)
            c, h = self._set_scope_status(conn, tenant, instance, scope_id, "gap", epoch, reason[:200],
                                          scope["last_sequence"])
            changed, hits = changed or c, hits + h
        for audit in effects.audits:
            conn.execute("INSERT INTO move_audit (tenant, epoch, fact_id, kind, relation, from_partition, to_partition, "
                         "valid_from, valid_to, reporting_scope, decertified_scope) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (tenant, epoch, audit["fact_id"], audit["kind"], audit["relation"], audit["from"], audit["to"],
                          audit["valid_from"], audit["valid_to"], "/".join(effects.reporting), audit["decertified"]))
        return changed, hits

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

    def _check_membership(self, conn, tenant, instance, scope_id, rows: Iterable[dict], *,
                          departing: bool = False) -> None:
        """A fact belongs to the scope whose partition holds its CURRENT version. Earlier valid-time
        intervals (e.g. before a project move) travel with the fact and are asserted by that scope.
        ``departing``: a fact this scope confirmed has left it; its current version must lie outside."""
        current = self._current(list(rows))
        if current is None:
            return
        partitions = self._partitions(conn, tenant, instance, scope_id)
        inside = any(relation == current["relation"]
                     and partition_matches(current["relation"], current["k1"], current["k2"], key)
                     for relation, key in partitions)
        if departing and inside:
            raise LedgerIntegrityError(f"Fact {current['fact_id']} is still inside scope {instance}/{scope_id}.")
        if not departing and not inside:
            raise LedgerIntegrityError(
                f"Fact {current['fact_id']} ({current['relation']}) is outside scope {instance}/{scope_id}.")

    def _cross_scope(self, conn, tenant: str, fact_id: str, close: list, new_rows: list, effects: _Effects,
                     *, upsert: bool) -> None:
        """Old/new image comparison across partitions (missed-move detection on the write side).

        For every closed version stored in a partition another scope certifies, the valid-time region
        it asserted there and that no new version re-asserts in the same partition either moved (a new
        version of the fact covers it elsewhere: audited) or was withdrawn without replacement (no new
        version covers it). An upsert that withdraws another scope's history cannot be told apart from a
        partial image that lost it, so that scope is decertified until it reconciles, and so is the
        reporting scope (``self_gap``; only its own reconciliation can bring the complete history back;
        reconciliation ignores it because its snapshot is authoritative). Deletions are the source's
        assertion that the fact is gone and only audited.
        """
        current = self._current(new_rows)
        destination = None if current is None else self._owner(conn, tenant, current["relation"], current["k1"],
                                                                current["k2"], prefer=effects.reporting)
        for row, owner in ((row, owner) for row in close
                           for owner in self._owners(conn, tenant, row["relation"], row["k1"], row["k2"])):
            # 0009: every OTHER scope able to hold the closed version is checked, not only the first one.
            if (owner["source_instance"], owner["scope_id"]) == effects.reporting:
                continue
            same = [_interval(n) for n in new_rows if n["relation"] == row["relation"]
                    and partition_matches(row["relation"], n["k1"], n["k2"], owner["partition_key"])]
            left = _subtract([_interval(row)], same)
            if not left:
                continue
            lost = _subtract(left, [_interval(n) for n in new_rows])
            moved = _subtract(left, lost)
            base = {"fact_id": fact_id, "relation": row["relation"], "from": owner["partition_key"]}
            for a, b in moved:
                effects.audits.append({**base, "kind": "moved", "to": destination["partition_key"] if destination
                                       else None, "valid_from": _bound(a), "valid_to": _bound(b), "decertified": None})
            for a, b in lost:
                target = (owner["source_instance"], owner["scope_id"])
                if upsert:
                    effects.decertify.setdefault(target, f"history of {fact_id} in {owner['partition_key']} "
                                                         f"withdrawn by {'/'.join(effects.reporting)}")
                    effects.self_gap = effects.self_gap or f"withdrew history of {fact_id} in {owner['partition_key']}"
                effects.audits.append({**base, "kind": "withdrawn", "to": None, "valid_from": _bound(a),
                                       "valid_to": _bound(b), "decertified": "/".join(target) if upsert else None})

    @staticmethod
    def _claim_fact(conn, tenant: str, fact_id: str, instance: str, epoch: int) -> None:
        """C-02 cross-instance identity: a fact id belongs to the first source instance that wrote it. Another
        instance writing the same id is refused (never coalesced, even with identical bytes). A fact that
        only a restore or fixture load wrote has no owner and is claimed by its first connector write."""
        owner = conn.execute("SELECT source_instance FROM fact_owners WHERE tenant = ? AND fact_id = ?",
                             (tenant, fact_id)).fetchone()
        if owner is None:
            conn.execute("INSERT INTO fact_owners (tenant, fact_id, source_instance, first_epoch) VALUES (?, ?, ?, ?)",
                         (tenant, fact_id, instance, epoch))
        elif owner["source_instance"] != instance:
            raise LedgerIntegrityError(f"Fact {fact_id} belongs to source instance {owner['source_instance']}, "
                                       f"not {instance}: identical native ids of two instances are distinct facts.")

    def _replace_fact(self, conn, tenant: str, fact_id: str, drafts: tuple[VersionDraft, ...], epoch: int,
                      instance: str, scope_id: str, effects: _Effects | None = None, *,
                      window: tuple[int | None, int | None] | None = None,
                      departing: bool = False) -> tuple[list[Hit], dict]:
        """Make ``drafts`` the complete set of open versions of ``fact_id``. Returns hits and the delta.

        ``window`` (a windowed reconciliation's valid-time bounds) keeps EFFECTIVE versions lying
        entirely outside it: the snapshot says nothing about them, so they are never silently closed.
        """
        effects = effects or _Effects((instance, scope_id))
        self._claim_fact(conn, tenant, fact_id, instance, epoch)
        open_rows = conn.execute("SELECT * FROM fact_versions WHERE tenant = ? AND fact_id = ? AND tx_to IS NULL",
                                 (tenant, fact_id)).fetchall()
        open_by_version = {row["version"]: row for row in open_rows}
        new_facts = [_mint(tenant, fact_id, draft, epoch) for draft in drafts]
        encoded = {fact.key.version: encode_version(fact) for fact in new_facts}
        # The reporting scope must cover what it asserts. A move closes the old version wherever it was
        # (the new owner scope reports it); a pure deletion must come from the scope holding the fact.
        self._check_membership(conn, tenant, instance, scope_id,
                               list(encoded.values()) if encoded else [dict(r) for r in open_rows],
                               departing=departing)
        # 0010: record this scope's assertion. A scope that stops asserting a fact another scope of the same
        # instance still asserts (a shared author account) only withdraws its own assertion.
        if drafts:
            conn.execute("INSERT OR IGNORE INTO fact_assertions (tenant, fact_id, source_instance, scope_id, "
                         "since_epoch) VALUES (?, ?, ?, ?, ?)", (tenant, fact_id, instance, scope_id, epoch))
        else:
            conn.execute("DELETE FROM fact_assertions WHERE tenant = ? AND fact_id = ? AND source_instance = ? "
                         "AND scope_id = ?", (tenant, fact_id, instance, scope_id))
            if conn.execute("SELECT 1 FROM fact_assertions WHERE tenant = ? AND fact_id = ?",
                            (tenant, fact_id)).fetchone():
                return [], {"fact_id": fact_id, "closed": [], "inserted": []}

        def outside(row) -> bool:
            if window is None or row["time_basis"] != "effective":
                return False
            low, high = window
            return ((low is not None and row["valid_to"] is not None and row["valid_to"] <= low)
                    or (high is not None and row["valid_from"] >= high))

        keep = {v for v, row in encoded.items() if v in open_by_version and _same_content(open_by_version[v], row)}
        close = [row for v, row in open_by_version.items()
                 if v not in keep and not (outside(row) and v not in encoded)]
        closing = {row["version"] for row in close}
        retained = [row for v, row in open_by_version.items() if v not in keep and v not in closing]
        insert = [fact for fact in new_facts if fact.key.version not in keep]
        new_rows = [open_by_version[v] for v in keep] + retained + [encoded[f.key.version] for f in insert]
        self._cross_scope(conn, tenant, fact_id, close, new_rows, effects, upsert=bool(drafts))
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
            conn.execute("INSERT INTO source_scopes (tenant, source_instance, scope_id, status, last_sequence, "
                         "gap_reason, updated_epoch) VALUES (?, ?, ?, 'gap', 0, 'never reconciled', ?)",
                         (tenant, source_instance, scope_id, epoch))
            for relation, key in partitions:
                try:
                    conn.execute("INSERT INTO scope_partitions (tenant, source_instance, scope_id, relation, "
                                 "partition_key, registered_epoch) VALUES (?, ?, ?, ?, ?, ?)",
                                 (tenant, source_instance, scope_id, relation, key, epoch))
                except Exception as error:
                    raise LedgerIntegrityError(f"Partition {relation}/{key} already belongs to a scope.") from error
                Ledger._write_coverage(conn, tenant, CoverageClaim(
                    relation, key, False, "never reconciled", source_instance=source_instance, scope_id=scope_id,
                    generation=0, watermark=0), epoch)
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
        """Decertify a scope (coverage loss: an unreadable record, a failed listing, an unreachable source)
        until its next reconciliation. Coverage becomes explicitly unknown, never an empty result: the
        partitions read as uncertified, and evidence that relied on them is dirtied in the same unit."""
        with self.ledger._write() as conn:
            scope = self._scope(conn, tenant, source_instance, scope_id)
            epoch = self._next_epoch(conn)
            changed, hits = self._set_scope_status(conn, tenant, source_instance, scope_id, "gap", epoch, reason,
                                                   scope["last_sequence"])
            self._mark_dirty(conn, tenant, epoch, hits)
            Ledger._record_commit(conn, tenant, epoch, "versions", f"gap:{tenant}:{source_instance}:{scope_id}:{epoch}",
                                  hashlib.sha256(reason.encode("utf-8")).hexdigest())
            Ledger._bump(conn, tenant, data=False, coverage=changed, mapping=False, epoch=epoch)
            if changed:
                self._outbox(conn, tenant, epoch, "ledger.change", {"event_id": None, "disposition": "gap",
                                                                   "delta": None,
                                                                   "scope": [source_instance, scope_id, "gap"]})
            return epoch

    coverage_lost = mark_gap

    def rejections(self, tenant: str) -> list[dict]:
        conn = self.ledger._connect()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM event_rejections WHERE tenant = ? ORDER BY first_epoch, "
                                                  "event_id", (tenant,))]
        finally:
            conn.close()

    def move_audit(self, tenant: str, fact_id: str | None = None) -> list[dict]:
        conn = self.ledger._connect()
        try:
            sql, params = "SELECT * FROM move_audit WHERE tenant = ?", [tenant]
            if fact_id is not None:
                sql, params = sql + " AND fact_id = ?", params + [fact_id]
            return [dict(r) for r in conn.execute(sql + " ORDER BY audit_id", params)]
        finally:
            conn.close()

    def event_applied(self, tenant: str, event_id: str) -> bool:
        conn = self.ledger._connect()
        try:
            return conn.execute("SELECT 1 FROM change_events WHERE tenant = ? AND event_id = ?",
                                (tenant, event_id)).fetchone() is not None
        finally:
            conn.close()

    # ---------------------------------------------------------------- A2: apply(event)

    # ---------------------------------------------------------------- source observation order (0008)

    @staticmethod
    def _observation_of(event: ChangeEvent) -> tuple[int | None, str | None]:
        """The fetch ticket and record locator a connector attached to an event (``metadata``, which
        is not part of the payload hash: re-observing the same content under a new ticket is the same
        event)."""
        metadata = event.metadata or {}
        observation, locator = metadata.get("observation"), metadata.get("locator")
        if observation is not None and (type(observation) is not int or observation < 1):
            raise ValueError("An observation ticket is a positive integer.")
        if locator is not None:
            validate_identifier(locator)
        return observation, locator

    @staticmethod
    def _stored_observation(conn, tenant: str, instance: str, fact_id: str):
        return conn.execute("SELECT * FROM source_observations WHERE tenant = ? AND source_instance = ? "
                            "AND fact_id = ?", (tenant, instance, fact_id)).fetchone()

    @classmethod
    def _observe(cls, conn, tenant: str, instance: str, fact_id: str, observation: int, *, deleted: bool,
                 locator: str | None, epoch: int) -> None:
        """Record the newest applied observation of a record (a deletion leaves a tombstone)."""
        row = cls._stored_observation(conn, tenant, instance, fact_id)
        if row is not None and row["observation"] > observation:
            return
        conn.execute("INSERT INTO source_observations (tenant, source_instance, fact_id, observation, deleted, "
                     "locator, updated_epoch) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (tenant, source_instance, "
                     "fact_id) DO UPDATE SET observation = excluded.observation, deleted = excluded.deleted, "
                     "locator = COALESCE(excluded.locator, source_observations.locator), "
                     "updated_epoch = excluded.updated_epoch",
                     (tenant, instance, fact_id, observation, int(deleted), locator, epoch))

    def observation_ticket(self, tenant: str, source_instance: str, scope_id: str, purpose: str,
                           at: datetime) -> int:
        """A fetch ticket, taken BEFORE the source is read. Later tickets name later source reads."""
        if purpose not in ("changes", "listing", "refresh"):
            raise ValueError("Ticket purpose is changes, listing or refresh.")
        with self.ledger._write() as conn:
            return conn.execute("INSERT INTO source_observation_tickets (tenant, source_instance, scope_id, purpose, "
                                "issued_at_us) VALUES (?, ?, ?, ?, ?)",
                                (tenant, source_instance, scope_id, purpose, to_us(at))).lastrowid

    def source_observation(self, tenant: str, source_instance: str, fact_id: str) -> dict | None:
        conn = self.ledger._connect()
        try:
            row = self._stored_observation(conn, tenant, source_instance, fact_id)
            return None if row is None else dict(row)
        finally:
            conn.close()

    def open_drafts(self, tenant: str, fact_id: str) -> tuple[VersionDraft, ...]:
        """The fact's open versions as drafts (what the ledger currently believes), oldest first."""
        conn = self.ledger._connect()
        try:
            rows = conn.execute("SELECT * FROM fact_versions WHERE tenant = ? AND fact_id = ? AND tx_to IS NULL "
                                "ORDER BY valid_from, version", (tenant, fact_id)).fetchall()
        finally:
            conn.close()
        drafts = []
        for row in rows:
            fact = decode_version(row)
            drafts.append(VersionDraft(fact.key.version, fact.fields, fact.valid_from, fact.valid_to,
                                       fact.resource_id, fact.source, fact.time_basis,
                                       fact.additional_resources, fact.additional_sources))
        return tuple(drafts)

    # ---------------------------------------------------------------- freshness (0008)

    def _freshness_row(self, conn, tenant: str, instance: str, scope_id: str):
        return conn.execute("SELECT * FROM scope_freshness WHERE tenant = ? AND source_instance = ? AND scope_id = ? "
                            "AND tx_to IS NULL", (tenant, instance, scope_id)).fetchone()

    def _write_freshness(self, conn, tenant: str, instance: str, scope_id: str, through_us: int, epoch: int) -> None:
        conn.execute("UPDATE scope_freshness SET tx_to = ? WHERE tenant = ? AND source_instance = ? AND scope_id = ? "
                     "AND tx_to IS NULL", (epoch, tenant, instance, scope_id))
        conn.execute("INSERT INTO scope_freshness VALUES (?, ?, ?, ?, ?, NULL)",
                     (tenant, instance, scope_id, through_us, epoch))

    def record_freshness(self, tenant: str, source_instance: str, scope_id: str, through: datetime) -> bool:
        """Record that a COMPLETE scope's feed has delivered every source change up to ``through`` (the
        read start of a feed pass that reached its end). Versioned in transaction time; it does not
        advance the coverage generation. Returns False (nothing written) when the scope is not
        complete or the stored freshness is already as recent."""
        through_us = to_us(through)
        with self.ledger._write() as conn:
            scope = self._scope(conn, tenant, source_instance, scope_id)
            current = self._freshness_row(conn, tenant, source_instance, scope_id)
            if scope["status"] != "complete" or (current is not None and current["fresh_through"] >= through_us):
                return False
            epoch = self._next_epoch(conn)
            self._write_freshness(conn, tenant, source_instance, scope_id, through_us, epoch)
            Ledger._record_commit(conn, tenant, epoch, "versions",
                                  f"fresh:{tenant}:{source_instance}:{scope_id}:{epoch}", str(through_us))
            return True

    def publish_mapping(self, tenant: str, mapping: WorkflowMapping, *, change_id: str) -> dict:
        """Replace a scope's workflow mapping in one unit (a new mapping revision).

        Every open revision of the scope is closed at the new epoch and ``mapping`` becomes the only open
        one (its own ``tx_from``/``tx_to`` are ignored). The tenant's mapping generation advances, so no
        evidence or release computed under the old mapping matches the fence any more (``reusable`` and
        release revalidation refuse it), without dirtying anything: like a policy epoch, the old answers
        stay correct for the old mapping. Reads at earlier epochs still see the old revision (stored
        with the digest of its closed manifest, since B0's mapping identity covers ``tx_to``).

        Facts keep the values they were normalized with: where the new mapping disagrees, B0 abstains
        until the connector re-normalizes them (new mapping-qualified version ids; never a rewrite).
        Idempotent per ``change_id``; reusing one with another mapping raises ``IdempotencyConflict``.
        """
        validate_identifier(change_id)
        if mapping.scope.tenant != tenant:
            raise LedgerIntegrityError("A mapping belongs to its scope's tenant.")
        unit = f"mapping:{tenant}:{change_id}"
        digest = hashlib.sha256(canonical({"scope": mapping.scope.token, "revision": mapping.revision,
                                           "digest": mapping.identity.digest,
                                           "valid": [to_us(mapping.valid_from), to_us(mapping.valid_to)]})
                                .encode("utf-8")).hexdigest()
        with self.ledger._write() as conn:
            seen = conn.execute("SELECT epoch, tenant, payload_hash FROM commits WHERE unit_id = ?", (unit,)).fetchone()
            if seen is not None:
                if seen["payload_hash"] != digest or seen["tenant"] != tenant:
                    raise IdempotencyConflict(f"Mapping change {change_id!r} was already published with another mapping.")
                return {"status": "duplicate", "epoch": seen["epoch"]}
            epoch = self._next_epoch(conn)
            # A mapping manifest's digest covers its transaction interval (B0's MappingIdentity), so a
            # closed revision is stored with the digest of its closed manifest.
            rows = conn.execute("SELECT * FROM workflow_mappings WHERE tenant = ? AND scope = ? AND tx_to IS NULL",
                                (tenant, mapping.scope.token)).fetchall()
            for row in rows:
                closed_manifest = mapping_from_row(mapping.scope, row, tx_to=epoch)
                conn.execute("UPDATE workflow_mappings SET tx_to = ?, digest = ? WHERE tenant = ? AND scope = ? "
                             "AND revision = ?", (epoch, closed_manifest.identity.digest, tenant,
                                                  mapping.scope.token, row["revision"]))
            closed = len(rows)
            Ledger._insert_mapping(conn, tenant, replace(mapping, tx_from=epoch, tx_to=None))
            Ledger._record_commit(conn, tenant, epoch, "versions", unit, digest)
            Ledger._bump(conn, tenant, data=False, coverage=False, mapping=True, epoch=epoch)
            generation = conn.execute("SELECT mapping_generation FROM tenant_heads WHERE tenant = ?",
                                      (tenant,)).fetchone()[0]
            self._outbox(conn, tenant, epoch, "ledger.mapping", {"change_id": change_id, "scope": mapping.scope.token,
                                                                 "revision": mapping.revision,
                                                                 "mapping_generation": generation})
            return {"status": "applied", "epoch": epoch, "mapping_generation": generation, "closed": closed}

    def apply(self, event: ChangeEvent) -> EventReceipt:
        payload_hash = event.payload_hash()
        observation, locator = self._observation_of(event)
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
            effects = _Effects((event.source_instance, event.source_scope))

            if event.source_sequence <= last:
                # An unseen event older than what we already applied: never apply it over newer state.
                disposition, status, reason = "late_not_applied", "gap", "late or reordered event"
            elif event.operation == "unknown_change":
                disposition, status, reason = "unknown_change", "unknown_change", "change with unknown content"
                hits += fact_dependents(conn, event.tenant, event.fact_id)
                hits += broad_relation(conn, event.tenant, event.relation, "unknown image")
            elif observation is not None and (stored := self._stored_observation(
                    conn, event.tenant, event.source_instance, event.fact_id)) is not None \
                    and stored["observation"] > observation:
                # A read that started before the state already applied: never applied over it. The newer
                # observation is already in the ledger, so nothing is lost and the scope stays as it is.
                disposition = "stale_not_applied"
            else:
                if event.source_sequence > last + 1:
                    disposition, status, reason = "applied_after_gap", "gap", "sequence gap"
                else:
                    disposition = "applied"
                hits, delta = self._replace_fact(conn, event.tenant, event.fact_id, event.drafts, epoch,
                                                 event.source_instance, event.source_scope, effects)
                if effects.self_gap:
                    status, reason = "gap", effects.self_gap[:200]
                if observation is not None:
                    self._observe(conn, event.tenant, event.source_instance, event.fact_id, observation,
                                  deleted=not event.drafts, locator=locator, epoch=epoch)

            coverage_changed, lost = self._set_scope_status(conn, event.tenant, event.source_instance,
                                                            event.source_scope, status, epoch, reason,
                                                            max(last, event.source_sequence))
            others_changed, others_lost = self._apply_effects(conn, event.tenant, epoch, effects)
            coverage_changed = coverage_changed or others_changed
            dirty = self._mark_dirty(conn, event.tenant, epoch, hits + lost + others_lost)
            data_changed = bool(delta and (delta["closed"] or delta["inserted"]))
            Ledger._record_commit(conn, event.tenant, epoch, "versions", f"event:{event.tenant}:{event.event_id}",
                                  payload_hash)
            Ledger._bump(conn, event.tenant, data=data_changed, coverage=coverage_changed, mapping=False, epoch=epoch)
            if data_changed or coverage_changed or dirty:
                payload = {"event_id": event.event_id, "disposition": disposition, "delta": delta,
                           "scope": [event.source_instance, event.source_scope, status]}
                if effects.decertify:
                    payload["decertified"] = sorted("/".join(target) for target in effects.decertify)
                self._outbox(conn, event.tenant, epoch, "ledger.change", payload)
            conn.execute("INSERT INTO change_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (event.tenant, event.event_id, event.source_instance, event.source_scope,
                          event.source_sequence, event.operation, disposition, payload_hash, epoch, dirty))
            return EventReceipt(event.tenant, event.event_id, epoch, "applied", disposition, dirty)

    def submit(self, event: ChangeEvent) -> EventReceipt:
        """Durable entry point for source deliveries: no event silently disappears.

        ``apply`` either commits the event (with a disposition) or raises with nothing written. Here a
        rejected event (outside its scope, an overlapping or reused version, a reused event ID with
        another payload, an unregistered scope) is recorded durably instead, and its scope is
        decertified in the same unit, so the loss can never be read as certified data. A later
        delivery of the same event ID is attempted again.
        """
        try:
            return self.apply(event)
        except (LedgerIntegrityError, IdempotencyConflict) as error:
            return self._reject(event, f"{type(error).__name__}: {error}")

    def _reject(self, event: ChangeEvent, reason: str) -> EventReceipt:
        payload_hash = event.payload_hash()
        with self.ledger._write() as conn:
            epoch = self._next_epoch(conn)
            conn.execute(
                "INSERT INTO event_rejections (tenant, event_id, source_instance, source_scope, source_sequence, "
                "operation, fact_id, payload_hash, reason, attempts, first_epoch, last_epoch) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?) ON CONFLICT (tenant, event_id) DO UPDATE SET "
                "attempts = attempts + 1, last_epoch = excluded.last_epoch, reason = excluded.reason, "
                "payload_hash = excluded.payload_hash",
                (event.tenant, event.event_id, event.source_instance, event.source_scope, event.source_sequence,
                 event.operation, event.fact_id, payload_hash, reason[:300], epoch, epoch))
            scope = conn.execute("SELECT * FROM source_scopes WHERE tenant = ? AND source_instance = ? AND scope_id = ?",
                                 (event.tenant, event.source_instance, event.source_scope)).fetchone()
            changed, hits = False, []
            if scope is not None:
                changed, hits = self._set_scope_status(conn, event.tenant, event.source_instance, event.source_scope,
                                                       "gap", epoch, "rejected event", scope["last_sequence"])
            dirty = self._mark_dirty(conn, event.tenant, epoch, hits)
            Ledger._record_commit(conn, event.tenant, epoch, "versions",
                                  f"reject:{event.tenant}:{event.event_id}:{epoch}", payload_hash)
            Ledger._bump(conn, event.tenant, data=False, coverage=changed, mapping=False, epoch=epoch)
            self._outbox(conn, event.tenant, epoch, "ledger.change", {
                "event_id": event.event_id, "disposition": "rejected", "delta": None,
                "scope": [event.source_instance, event.source_scope, "gap" if scope is not None else "unregistered"]})
            return EventReceipt(event.tenant, event.event_id, epoch, "rejected", "rejected", dirty)

    # ---------------------------------------------------------------- reconciliation

    def reconcile(self, tenant: str, source_instance: str, scope_id: str, *, through_sequence: int,
                  snapshot: Mapping[str, tuple[VersionDraft, ...]], reconciliation_id: str,
                  valid_from: datetime | None = None, valid_to: datetime | None = None,
                  moved_out: Mapping[str, tuple[VersionDraft, ...]] | None = None,
                  observation: int | None = None, observed_from: datetime | None = None,
                  locators: Mapping[str, str] | None = None) -> dict:
        """Apply an authoritative full snapshot of a scope and certify it complete.

        Facts open in the ledger within the scope's partitions but absent from ``snapshot`` are
        deleted (deletion discovery). Everything happens in one unit.

        ``valid_from``/``valid_to`` bound the valid time the snapshot is authoritative for (default
        unbounded: the caller asserts the snapshot carries complete history for its partitions). The
        certificate states exactly that interval; versions lying entirely outside it are kept.

        ``moved_out`` maps facts the source confirmed have LEFT this scope (re-fetched by the caller)
        to their complete current history. They are written as they are now; because the destination
        scope never reported the arrival, that scope is decertified until it reconciles (missed move).

        Connector reconciliation (0008) adds three bindings:

        * ``observation``: the fetch ticket taken before the listing was read. A record whose stored
          observation is newer (a refresh applied after the listing started) is left exactly as it is,
          neither overwritten nor deleted; every other record of the unit is stamped with the ticket,
          and a deletion leaves a tombstone.
        * ``observed_from``: the listing's read start. When no ``valid_from`` is attested, the
          certificate's lower bound is the start of the scope's current CONTINUOUS observation period:
          the stored start if the scope was complete before this unit, otherwise ``observed_from``.
          A current-state listing never certifies history from before the connector observed the
          scope, and any gap restarts the period. Replacement itself is not windowed by this bound,
          so source corrections of older history are still applied. Freshness is set to
          ``observed_from`` (continuous: never moved backwards; after a gap: reset).
        * ``locators``: adapter addresses for re-fetching records (stored with the observation).
        """
        moved_out = dict(moved_out or {})
        locators = dict(locators or {})
        if observation is not None and (type(observation) is not int or observation < 1):
            raise ValueError("An observation ticket is a positive integer.")
        low, high = to_us(valid_from), to_us(valid_to)
        if low is not None and high is not None and not low < high:
            raise ValueError("A reconciliation window must be a non-empty valid-time interval.")
        if set(moved_out) & set(snapshot):
            raise LedgerIntegrityError("A fact cannot be both in the snapshot and moved out of the scope.")
        with self.ledger._write() as conn:
            unit = f"reconcile:{tenant}:{source_instance}:{scope_id}:{reconciliation_id}"
            body = {"through": through_sequence, "snapshot": {
                fact_id: [d.digest() for d in drafts] for fact_id, drafts in sorted(snapshot.items())}}
            if low is not None or high is not None:
                body["window"] = [low, high]
            if moved_out:
                body["moved_out"] = {f: [d.digest() for d in drafts] for f, drafts in sorted(moved_out.items())}
            if observation is not None or observed_from is not None:
                body["observation"] = [observation, to_us(observed_from)]
            digest = hashlib.sha256(canonical(body).encode()).hexdigest()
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
            # C-02: a reconciliation speaks only for facts its own instance published (or no instance has
            # claimed yet); a '*' partition never reaches another instance's facts of the same relation.
            others = {r["fact_id"] for r in conn.execute(
                "SELECT fact_id FROM fact_owners WHERE tenant = ? AND source_instance <> ?", (tenant, source_instance))}
            # 0010: and only facts this scope asserted (or that no scope has asserted yet): another scope's
            # facts in a shared '*' partition are not missing from this scope's snapshot.
            asserted: dict[str, set] = {}
            for r in conn.execute("SELECT fact_id, source_instance, scope_id FROM fact_assertions WHERE tenant = ?",
                                  (tenant,)):
                asserted.setdefault(r["fact_id"], set()).add((r["source_instance"], r["scope_id"]))
            for fact_id, rows in by_fact.items():
                if fact_id in others or (fact_id in asserted and (source_instance, scope_id) not in asserted[fact_id]):
                    continue
                row = self._current(rows)
                if any(rel == row["relation"] and partition_matches(rel, row["k1"], row["k2"], key)
                       for rel, key in partitions):
                    in_scope.add(fact_id)
            window = None if low is None and high is None else (low, high)
            effects = _Effects((source_instance, scope_id))
            hits, deltas, moved, preserved = [], [], [], []
            for fact_id in sorted(in_scope | set(snapshot) | set(moved_out)):
                if observation is not None:
                    stored = self._stored_observation(conn, tenant, source_instance, fact_id)
                    if stored is not None and stored["observation"] > observation:
                        preserved.append(fact_id)   # observed after the listing started: keep it as it is
                        continue
                departing = fact_id in moved_out
                drafts = tuple(moved_out[fact_id] if departing else snapshot.get(fact_id, ()))
                fact_hits, delta = self._replace_fact(conn, tenant, fact_id, drafts, epoch, source_instance, scope_id,
                                                      effects, window=window, departing=departing)
                hits += fact_hits
                if departing:
                    moved.append(fact_id)
                    current = self._current([encode_version(_mint(tenant, fact_id, d, epoch)) for d in drafts])
                    destination = self._owner(conn, tenant, current["relation"], current["k1"], current["k2"])
                    target = None if destination is None else (destination["source_instance"], destination["scope_id"])
                    # 0009: every other scope that can hold the destination is decertified, not only the first.
                    for other in self._owners(conn, tenant, current["relation"], current["k1"], current["k2"]):
                        candidate = (other["source_instance"], other["scope_id"])
                        if candidate != effects.reporting:
                            effects.decertify.setdefault(candidate, f"missed move: {fact_id} left "
                                                                    f"{source_instance}/{scope_id} unreported")
                    effects.audits.append({"fact_id": fact_id, "kind": "moved_out", "relation": current["relation"],
                                           "from": None, "to": None if destination is None
                                           else destination["partition_key"], "valid_from": None, "valid_to": None,
                                           "decertified": None if target is None else "/".join(target)})
                if delta["closed"] or delta["inserted"]:
                    deltas.append(delta)
                if observation is not None:
                    self._observe(conn, tenant, source_instance, fact_id, observation, deleted=not drafts,
                                  locator=locators.get(fact_id), epoch=epoch)
            generation = scope["generation"] + 1
            certificate_low, observed_since = low, scope["observed_since"]
            if observed_from is not None:
                continuous = scope["status"] == "complete" and observed_since is not None
                observed_since = observed_since if continuous else to_us(observed_from)
                if low is None:
                    certificate_low = observed_since
                fresh = self._freshness_row(conn, tenant, source_instance, scope_id)
                through = to_us(observed_from)
                if not continuous or fresh is None or fresh["fresh_through"] < through:
                    self._write_freshness(conn, tenant, source_instance, scope_id, through, epoch)
            if certificate_low is not None and high is not None and not certificate_low < high:
                raise ValueError("The observation period leaves an empty certificate interval.")
            conn.execute("UPDATE source_scopes SET generation = ?, valid_from = ?, valid_to = ?, observed_since = ? "
                         "WHERE tenant = ? AND source_instance = ? AND scope_id = ?",
                         (generation, certificate_low, high, observed_since, tenant, source_instance, scope_id))
            coverage_changed, lost = self._set_scope_status(
                conn, tenant, source_instance, scope_id, "complete", epoch, None,
                max(scope["last_sequence"], through_sequence),
                certificate={"valid_from": certificate_low, "valid_to": high, "generation": generation})
            others_changed, others_lost = self._apply_effects(conn, tenant, epoch, effects)
            dirty = self._mark_dirty(conn, tenant, epoch, hits + lost + others_lost)
            Ledger._record_commit(conn, tenant, epoch, "versions", unit, digest)
            Ledger._bump(conn, tenant, data=bool(deltas), coverage=coverage_changed or others_changed, mapping=False,
                         epoch=epoch)
            payload = {"scope": [source_instance, scope_id], "deltas": deltas,
                       "deleted": [d["fact_id"] for d in deltas if not d["inserted"]]}
            if moved or effects.decertify:
                payload.update(moved_out=moved, decertified=sorted("/".join(t) for t in effects.decertify))
            self._outbox(conn, tenant, epoch, "ledger.reconcile", payload)
            return {"epoch": epoch, "status": "applied", "changed_facts": len(deltas),
                    "deleted": sum(1 for d in deltas if not d["inserted"]), "dirty": dirty,
                    "generation": generation, "moved_out": len(moved),
                    "decertified": sorted("/".join(t) for t in effects.decertify),
                    "preserved": preserved, "certified_from": from_us(certificate_low)}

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

    def rotate_policy_lineage(self, reason: str) -> dict:
        """Start a new policy authority lineage, independent of the data lineage (C-17, Antony row 2).

        For a policy authority that was restored or re-bootstrapped without a ledger restore. In one unit:
        every tenant's policy epoch advances (a recorded policy change, so pins, fences and evidence of
        the old authority stop matching numerically too), READY evidence is dirtied and every release
        not yet dispatched is voided (``policy_lineage``).
        """
        if not isinstance(reason, str) or not reason:
            raise ValueError("A policy lineage rotation needs a reason")
        new = "policy:" + uuid.uuid4().hex
        with self.ledger._write() as conn:
            tenants = [r[0] for r in conn.execute("SELECT tenant FROM tenant_heads ORDER BY tenant")]
            epochs = {tenant: self._publish_policy(conn, tenant, f"policy-lineage:{new}",
                                                   {"policy_lineage": new, "reason": reason})["policy_epoch"]
                      for tenant in tenants}
            head = conn.execute("SELECT COALESCE(MAX(epoch), 0) FROM commits").fetchone()[0]
            conn.execute("UPDATE policy_authority SET policy_lineage_id = ?, rotated_epoch = ?, reason = ?",
                         (new, head, reason))
            conn.execute("INSERT INTO invalidations (epoch, tenant, evidence_id, reason, detail) "
                         "SELECT ?, tenant, evidence_id, 'policy_lineage', ? FROM evidence WHERE state = 'READY'",
                         (head, f"policy authority lineage {new}: {reason}"))
            conn.execute("UPDATE evidence SET state = 'DIRTY' WHERE state = 'READY'")
            voided = conn.execute("UPDATE releases SET state = 'voided', void_reason = 'policy_lineage', response = NULL, authorization_binding = NULL "
                                  "WHERE state IN ('sealed', 'dispatching')").rowcount
        return {"policy_lineage": new, "policy_epochs": epochs, "voided_releases": voided}

    # ---------------------------------------------------------------- fence and install (C-16)

    def fence(self, tenant: str) -> Fence:
        with self.ledger.read_view(tenant) as view:
            return view_fence(view)

    def install(self, fence: Fence, draft: EvidenceDraft) -> str:
        """Atomically replace evidence + witnesses + both indexes if the fence still holds.

        Returns 'installed', 'stale' (heads moved since the read, or the answer was evaluated at a known
        epoch below the fence's data epoch; nothing written) or 'bypassed' (over the configured byte
        ceiling; nothing written).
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
            if current != fence or draft.compile_epoch < current.data_epoch:
                # The second test: an answer evaluated at an earlier known epoch than the fence's data
                # epoch (a head read before the view opened) must not be installed as the latest answer.
                return "stale"
            # Contract-independent (R-5 left open): a coverage partition the evidence declares it relied on
            # must hold a complete certificate visible at the epoch the answer was evaluated. Uncertified
            # coverage can never back reusable evidence, whatever partition identity Q-C1 settles on. The
            # full "recorded coverage equals A2's certification" rule (Q-C3) still awaits R-5.
            view = ReadView(conn, draft.tenant, lineage, 0)
            if any(not view.certified(relation, key, draft.compile_epoch) for relation, key in set(draft.coverage)):
                raise LedgerIntegrityError("Evidence declares coverage that is not certified at its compile epoch.")
            carried: set[tuple[str, str, str]] = set()
            for reference in {*draft.record_dependencies, *(w[2] for w in draft.witnesses)}:
                row = None if reference.tenant != draft.tenant else conn.execute(
                    "SELECT source_id, source_version, source_resource_id, additional_sources FROM fact_versions "
                    "WHERE tenant = ? AND fact_id = ? AND version = ?",
                    (reference.tenant, reference.fact_id, reference.version)).fetchone()
                if row is None:
                    raise LedgerIntegrityError("Evidence references a fact version the ledger does not hold.")
                carried.add((row["source_id"], row["source_version"], row["source_resource_id"]))
                carried.update(tuple(item) for item in json.loads(row["additional_sources"]))
            if any((s.source_id, s.version, s.resource_id) not in carried for s in draft.sources):
                raise LedgerIntegrityError("Evidence cites a source that none of its dependent fact versions carries.")
            stored = conn.execute("SELECT canonical_key FROM evidence WHERE tenant = ? AND evidence_id = ?",
                                  (draft.tenant, eid)).fetchone()
            if stored is not None and stored["canonical_key"] != draft.canonical_key:
                # R-2 / C-14: evidence_id is an index (a truncated digest), never the identity. Another key
                # owns this slot; replacing it would destroy that entry. Nothing is written.
                raise LedgerIntegrityError("Evidence index collision: the slot holds another canonical key.")
            for table in _EVIDENCE_TABLES:
                conn.execute(f"DELETE FROM {table} WHERE tenant = ? AND evidence_id = ?", (draft.tenant, eid))
            conn.execute("INSERT INTO evidence (tenant, evidence_id, canonical_key, state, result, compile_epoch, "
                         "policy_epoch, coverage_generation, mapping_generation, size_bytes, lineage_id, expires_at) "
                         "VALUES (?, ?, ?, 'READY', ?, ?, ?, ?, ?, ?, ?, ?)",
                         (draft.tenant, eid, draft.canonical_key, result, draft.compile_epoch, fence.policy_epoch,
                          fence.coverage_generation, fence.mapping_generation, size, lineage, to_us(draft.expires_at)))
            conn.executemany("INSERT INTO witnesses VALUES (?, ?, ?, ?, ?, ?)",
                             [(draft.tenant, eid, row, wid, ref.fact_id, ref.version) for row, wid, ref in draft.witnesses])
            conn.executemany("INSERT INTO record_dependencies VALUES (?, ?, ?, ?)",
                             [(draft.tenant, r.fact_id, r.version, eid) for r in set(draft.record_dependencies)])
            conn.executemany("INSERT INTO predicate_guards VALUES (?, ?, ?, ?, ?)",
                             [(draft.tenant, g.relation, g.key_kind, g.key_value, eid) for g in set(draft.guards)])
            conn.executemany("INSERT INTO coverage_dependencies VALUES (?, ?, ?, ?)",
                             [(draft.tenant, relation, key, eid) for relation, key in set(draft.coverage)])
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

    def reusable(self, tenant: str, canonical_key: str, *, at: datetime | None = None) -> EvidenceRecord | None:
        """Evidence eligible for reuse: READY, computed in the current lineage and stamped with the
        tenant's current policy, coverage and mapping generations, read in one view. With ``at`` (a
        latest-mode valid instant), an entry whose recorded ``expires_at`` has passed is refused. A3
        still revalidates at its seal point."""
        with self.ledger.read_view(tenant) as view:
            row = view.conn.execute("SELECT * FROM evidence WHERE tenant = ? AND canonical_key = ?",
                                    (tenant, canonical_key)).fetchone()
            fence = view.fence()
        if row is None or row["state"] != "READY" or row["lineage_id"] != fence.lineage_id:
            return None
        if (row["policy_epoch"], row["coverage_generation"], row["mapping_generation"]) != (
                fence.policy_epoch, fence.coverage_generation, fence.mapping_generation):
            return None
        if at is not None and row["expires_at"] is not None and to_us(at) >= row["expires_at"]:
            return None
        return EvidenceRecord(row["evidence_id"], row["canonical_key"], row["state"], json.loads(row["result"]),
                              row["compile_epoch"], row["policy_epoch"], row["coverage_generation"],
                              row["mapping_generation"])

    def evict(self, tenant: str, canonical_key: str) -> bool:
        """Remove one complete entry and all of its postings in one unit (never a partial set)."""
        eid = evidence_id(tenant, canonical_key)
        with self.ledger._write() as conn:
            # R-2 / C-14: remove the entry only if the slot holds THIS key; never another key's postings.
            removed = conn.execute("DELETE FROM evidence WHERE tenant = ? AND evidence_id = ? AND canonical_key = ?",
                                   (tenant, eid, canonical_key)).rowcount
            if removed:
                for table in _EVIDENCE_TABLES[:-1]:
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
