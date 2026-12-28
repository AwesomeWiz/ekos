"""Private controlled inventory check. Never issues credentials or authorizes release."""
import json

from sqlalchemy.exc import SQLAlchemyError

from knowledge.normalizers import github_relationship_key
from knowledge.source_identity import storage_id
from models.source_projection import GitHubProjection
from services.certified_projection import require_projection
from services.source_access import authorized_github_scopes, now_us
from tide.model import Principal, SourceReference
from tide.visibility import ReadUnavailable


def check_fixture_inventory(db, user, scope, view, provenance, edges=()):
    """Compare a trusted complete native inventory against both scoped readers.

    The caller owns the ledger read view. Success is a point-in-time diagnostic
    only. Separate stores cannot provide a composite dispatch fence here.
    """
    try:
        db.rollback()
        if authorized_github_scopes(db, user) != (scope,):
            raise ReadUnavailable
        recipient = Principal(user.organization_id, user.id)
        identity = scope.identity
        row = db.get(GitHubProjection, identity.connector_id)
        if (not row or not row.ready or row.publication_id != scope.publication
                or row.projection_id != scope.projection or row.organization_id != recipient.tenant
                or type(provenance) is not tuple or not 0 < len(provenance) <= 4096):
            raise ReadUnavailable
        keys = json.loads(row.resource_keys)
        if (not isinstance(keys, list) or tuple(keys) != scope.resources
                or type(edges) is not tuple or len(keys) != len(provenance) + len(edges) or len(keys) > 4096
                or any(p.identity != identity or p.projection != scope.projection for p in provenance)):
            raise ReadUnavailable
        native = {p.reference().resource_id for p in provenance}
        relations = set()
        for start, kind, end, ref in edges:
            if (start not in native or end not in native or type(ref) is not SourceReference
                    or ref.source_id != ref.resource_id or ref.resource_id != github_relationship_key(start, kind, end)):
                raise ReadUnavailable
            relations.add(ref.resource_id)
        if native | relations != set(keys):
            raise ReadUnavailable
        pin = require_projection(view, recipient, identity, scope.projection, provenance, now_us())
        # Edge keys are distinct resources, never inferred from endpoint grants.
        expected = (identity.source_instance, identity.resource("repository"))
        versions, queries = {}, {}
        for cert in pin.acl.certificates:
            for version in cert.versions:
                versions.setdefault(version[:2], []).append((cert.key, version[2]))
            for query in cert.queries:
                queries.setdefault(query, []).append(cert.key)
        for _, _, _, ref in edges:
            if (versions.get((ref.source_id, ref.version)) != [(expected, ref.resource_id)]
                    or queries.get(storage_id(scope.projection, ref.resource_id)) != [expected]):
                raise ReadUnavailable
        db.rollback()
        if (authorized_github_scopes(db, user) != (scope,)
                or Principal(user.organization_id, user.id) != recipient):
            raise ReadUnavailable
        pin.require(set(keys), now_us())
    except (SQLAlchemyError, ValueError, AttributeError, TypeError, KeyError):
        raise ReadUnavailable from None
