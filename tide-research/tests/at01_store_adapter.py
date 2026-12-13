"""AT01 real-store lane: load each neutral checkpoint into a SQLite ledger and read it back.

Enable with ``TIDE_AT01_STORE=at01_store_adapter:real_store``.

For every packet the adapter
1. restores the base version images into a fresh on-disk ledger (new lineage) at the epoch
   just before the first event, together with the coverage certificate and the workflow mapping;
2. commits each event's version images as one atomic unit at the event's epoch (inserts and
   closures only; anything that rewrites history is rejected by the ledger);
3. advances the head to the packet's committed epoch with an empty checkpoint unit;
4. serves the read through ``SqliteSnapshotReader`` / ``SqliteIssueSnapshotReader``.

Only fixture *parsing* reuses the harness loaders. Persistence, epochs, coverage, mapping pins and
read consistency come from the ledger. A ledger integrity rejection or an uncertifiable read is
reported as ``unavailable``.
"""

import shutil
import tempfile
from pathlib import Path

from at01_harness import _mapping, _ownership_fact, _point
from issue_examples import load_fact
from tide.evaluator import EvaluationFailure
from tide.issue_model import IssueRelation, IssueResolversQuery
from tide.store import (
    WHOLE_RELATION, CoverageClaim, Ledger, LedgerIntegrityError, LedgerUnavailable, SqliteIssueSnapshotReader,
    SqliteSnapshotReader,
)
from tide.templates import bind_query


def _parse(record: dict):
    return _ownership_fact(record) if record.get("relation", "ownership") == "ownership" else load_fact(record)


def _coverage(query, tenant: str, complete: bool) -> list[CoverageClaim]:
    reason = "fixture certified scope" if complete else "fixture scope incomplete"
    if query.template == "service_owners":
        keys = [("ownership", query.service_id)]
    elif isinstance(query, IssueResolversQuery):
        keys = [(IssueRelation.ISSUE.value, query.issue_id), (IssueRelation.RESOLVES.value, query.issue_id),
                (IssueRelation.COMMIT_WITH_AUTHOR.value, WHOLE_RELATION), (IssueRelation.AUTHOR.value, WHOLE_RELATION)]
    else:
        keys = [(IssueRelation.ISSUE.value, query.scope_for(tenant).token)]
    return [CoverageClaim(relation, key, complete, reason) for relation, key in keys]


def load_ledger(packet: dict, directory: Path) -> Ledger:
    tenant, head = packet["tenant"], packet["committed_epoch"]
    query = bind_query(packet["query"])
    events = packet["events"]
    base_head = events[0]["epoch"] - 1 if events else head
    ledger = Ledger(directory / "ledger.db")
    try:
        mapping = _mapping(packet)
        ledger.restore(tenant, [_parse(record) for record in packet["facts"] + packet["extra_facts"]],
                       head_epoch=max(base_head, 1) if not events else base_head,
                       coverage=_coverage(query, tenant, packet["complete"]),
                       mappings=[mapping] if mapping is not None else [], unit_id=f"{packet['id']}:restore")
        for event in events:
            ledger.apply_version_images(tenant, event["epoch"], [_parse(r) for r in event["version_images"]],
                                        unit_id=f"{packet['id']}:event:{event['epoch']}")
        if ledger.head() < head:
            ledger.commit(tenant, head, unit_id=f"{packet['id']}:checkpoint:{head}")
    except BaseException:
        ledger.close()
        raise
    return ledger


def real_store(packet: dict):
    directory = Path(tempfile.mkdtemp(prefix="tide-at01-"))
    ledger = None
    try:
        try:
            ledger = load_ledger(packet, directory)
        except LedgerIntegrityError:
            return EvaluationFailure("unavailable")
        query = bind_query(packet["query"])
        reader = SqliteSnapshotReader(ledger) if query.template == "service_owners" else SqliteIssueSnapshotReader(ledger)
        try:
            return reader(tenant=packet["tenant"], query=query, point=_point(packet))
        except LedgerUnavailable:
            return EvaluationFailure("unavailable")
    finally:
        if ledger is not None:
            ledger.close()
        shutil.rmtree(directory)
