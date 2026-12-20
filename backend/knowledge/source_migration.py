"""Read-only inventory and deterministic reconstruction plan for legacy projections."""

from dataclasses import dataclass, asdict
import json
from pathlib import Path

from .source_identity import SCHEMA, SourceIdentity, repository_alias, configured_alias


@dataclass(frozen=True)
class InventoryRecord:
    storage: str
    id: str
    repository: str | None = None
    url: str | None = None
    organization_id: str | None = None
    connector_id: str | None = None
    repository_native_id: str | None = None
    identity_schema: str | None = None


def _aliases(record):
    candidates = set()
    for value in (record.repository, record.id if record.storage == "graph" else None):
        if isinstance(value, str):
            try:
                candidates.add(repository_alias(value.removeprefix("github:repository:")))
            except ValueError:
                pass
    if record.url:
        try:
            candidates.add(configured_alias(record.url))
        except ValueError:
            # Commit/document URLs are presentation metadata, never repository authority.
            pass
    return candidates


def plan_inventory(records, bindings):
    """Bindings must be independently verified source identities, never inferred from old rows."""
    report = []
    bindings = tuple(bindings)
    for record in sorted(records, key=lambda r: json.dumps(asdict(r), sort_keys=True)):
        if record.identity_schema == SCHEMA:
            report.append({"storage": record.storage, "id": record.id, "status": "canonical_inventory"})
            continue
        aliases = _aliases(record)
        possible = [b for b in bindings if
                    (not record.organization_id or b.tenant == record.organization_id)
                    and (not record.connector_id or b.connector_id == record.connector_id)
                    and (b.alias.casefold() in aliases or b.repository_id == record.repository_native_id)]
        distinct = {b.resource("repository"): b for b in possible}
        mapped = next(iter(distinct.values())) if len(distinct) == 1 else None
        # A legacy name/URL alone cannot establish tenant ownership. Even a matching
        # scoped row is reconstructed from the verified provider, never copied.
        if len(aliases) > 1 or len(distinct) > 1:
            status = "ambiguous"
        elif not mapped or not record.organization_id or not record.connector_id:
            status = "unverified"
        elif record.repository_native_id and mapped.repository_id != record.repository_native_id:
            status = "conflicting_native_identity"
        else:
            status = "reconstruct"
        report.append({"storage": record.storage, "id": record.id, "status": status,
                       "target_repository": mapped.resource("repository") if status == "reconstruct" else None})
    return report


def graph_inventory(service, *, skip=0, limit=1000):
    """Metadata-only read page for a trusted operator; never used for authorization."""
    with service.driver.session(default_access_mode="READ") as session:
        rows = session.run("""
            MATCH (n)
            WHERE n:Repository OR n:Commit OR n:Issue OR n:User OR n:PullRequest OR n:Document OR n:CanonicalSourceEntity
            RETURN n.id AS id, coalesce(n.repository, n.full_name) AS repository,
                   n.url AS url, n.organization_id AS organization_id, n.connector_id AS connector_id,
                   n.repository_native_id AS repository_native_id, n.identity_schema AS identity_schema
            ORDER BY id SKIP $skip LIMIT $limit
            """, skip=skip, limit=max(1, min(limit, 1000)))
        return [InventoryRecord("graph", **row.data()) for row in rows]


def vector_inventory(chroma, *, offset=0, limit=1000):
    data = chroma.collection.get(where={"source": "github"}, include=["metadatas"],
                                 offset=offset, limit=max(1, min(limit, 1000)))
    fields = ("repository", "url", "organization_id", "connector_id", "repository_native_id", "identity_schema")
    return [InventoryRecord("vector", identifier, **{field: (metadata or {}).get(field) for field in fields})
            for identifier, metadata in zip(data["ids"], data["metadatas"], strict=True)]


def plan_file(path: Path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    return plan_inventory([InventoryRecord(**row) for row in payload["inventory"]],
                          [SourceIdentity(**row) for row in payload["verified_bindings"]])
