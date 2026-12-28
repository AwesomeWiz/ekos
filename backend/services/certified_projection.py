"""Trusted catalog preflight for controlled GitHub projections, before graph or vector reads."""
from dataclasses import dataclass
from knowledge.source_identity import SourceIdentity, storage_id
from tide.certified_acl import acquire
from tide.model import SourceReference, validate_identifier
from tide.visibility import ReadUnavailable
import re


@dataclass(frozen=True)
class ProjectedSource:
    identity: SourceIdentity
    kind: str
    native: str | None
    revision: str
    projection: str

    def reference(self):
        validate_identifier(self.revision)
        if not re.fullmatch(r"[0-9a-f]{64}", self.projection):
            raise ValueError("Invalid projection")
        resource = self.identity.resource(self.kind, self.native)
        return SourceReference(resource, self.revision, resource)


def require_projection(view, recipient, identity, projection, provenance, now):
    """Trusted complete manifest supplies all references for one candidate.
    Call within the same read view as evaluation. Release still requires a current claim.
    """
    scope = (identity.source_instance, identity.resource("repository"))
    if identity.tenant != recipient.tenant or type(provenance) is not tuple or not provenance:
        raise ReadUnavailable
    pin = acquire(view, recipient, (scope,), now)
    resources = {scope[1]}
    for item in provenance:
        if (type(item) is not ProjectedSource or item.identity.resource("repository") != scope[1]
                or item.projection != projection):
            raise ReadUnavailable
        ref = item.reference()
        owners = [(c.key, resource) for c in pin.acl.certificates for source, version, resource in c.versions
                  if (source, version) == (ref.source_id, ref.version)]
        projection_owners = [c.key for c in pin.acl.certificates
                             if storage_id(projection, ref.resource_id) in c.queries]
        if owners != [(scope, ref.resource_id)] or projection_owners != [scope]:
            raise ReadUnavailable
        resources.add(ref.resource_id)
    pin.require(resources, now)
    return pin


def require_relationship(view, recipient, identity, projection, *, edge, start, end, provenance, now):
    return require_projection(view, recipient, identity, projection, (edge, start, end, *provenance), now)


def require_document(view, recipient, identity, projection, *, document, provenance, now):
    if document.kind not in {"readme", "document"}:
        raise ReadUnavailable
    return require_projection(view, recipient, identity, projection, (document, *provenance), now)


def search_document(view, recipient, identity, projection, *, document, provenance, now, search, query, top_k):
    """Private retrieval. A later public handoff needs a separate current release claim."""
    require_document(view, recipient, identity, projection, document=document, provenance=provenance, now=now)
    properties = identity.properties()
    fields = ("identity_schema", "organization_id", "connector_id", "source_instance", "repository_key", "source")
    filters = [{name: properties[name]} for name in fields]
    filters.extend([{"projection_id": projection}, {"resource_key": document.reference().resource_id}])
    return search.search(query, top_k, where={"$and": filters})


def read_relationship(view, recipient, identity, projection, *, edge, start, end, provenance, now, graph_session):
    """Read the exact authorized relationship from Abhishikth's immutable projection."""
    require_relationship(view, recipient, identity, projection, edge=edge, start=start, end=end,
                         provenance=provenance, now=now)
    return list(graph_session.run("""
        MATCH (s:CanonicalSourceEntity)-[r:CANONICAL_RELATION]->(t:CanonicalSourceEntity)
        WHERE s.resource_key = $start AND r.resource_key = $edge AND t.resource_key = $end
        AND all(item IN [s,r,t] WHERE item.organization_id = $tenant AND item.connector_id = $connector
            AND item.source_instance = $connector AND item.repository_key = $repository
            AND item.identity_schema = $schema AND item.projection_id = $projection AND item.source = 'github')
        RETURN s.label AS source_label, r.kind AS relationship, t.label AS target_label
        """, tenant=identity.tenant, connector=identity.source_instance, repository=identity.resource("repository"),
        schema=identity.properties()["identity_schema"], projection=projection, start=start.reference().resource_id,
        edge=edge.reference().resource_id, end=end.reference().resource_id))
