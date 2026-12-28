"""Canonical GitHub graph projection. Identity comes from a verified binding."""

from .schemas import EntityRecord, RelationshipRecord
from .source_identity import SourceIdentity, canonical_digest, native_id, storage_id, issue_identity


def github_relationship_key(start, kind, end):
    return "github-source-v1:edge:" + canonical_digest([start, kind, end])


def normalize_github_data(data: dict, identity: SourceIdentity, projection: str):
    if SourceIdentity.from_repository(identity.tenant, identity.connector_id, data["repository"]) != identity:
        raise ValueError("Source data does not match repository binding")
    entities = {}
    relationships = {}
    common = {**identity.properties(), "projection_id": projection}

    def entity(kind, native, label, description=""):
        key = identity.resource(kind, native)
        item = EntityRecord(storage_id(projection, key), kind, {
            **common, "resource_key": key, "kind": kind, "label": label, "description": description,
        })
        if item.id in entities and entities[item.id] != item:
            raise ValueError("Conflicting records for the same source identity")
        entities[item.id] = item
        return item

    def relationship(source, kind, target):
        key = github_relationship_key(source.properties["resource_key"], kind, target.properties["resource_key"])
        relationships[key] = RelationshipRecord(source.id, source.type, kind, target.id, target.type,
                                                 {**common, "resource_key": key, "kind": kind})

    repo = entity("repository", None, identity.alias, data["repository"].get("description") or "")
    for commit in data.get("commits", []):
        node = entity("commit", commit["sha"], commit["sha"], commit.get("message") or "")
        relationship(node, "BELONGS_TO", repo)
        if commit.get("author_id") is not None:
            author = entity("account", native_id(commit["author_id"]), commit.get("author") or "Contributor")
            relationship(author, "COMMITTED", node)
        # An unattributed commit remains a commit. A mutable login cannot identify its author.

    for issue in data.get("issues", []):
        kind = "pull_request" if issue.get("is_pull_request") else "issue"
        node = entity(kind, issue_identity(issue), issue["title"], issue.get("body") or "")
        relationship(node, "BELONGS_TO", repo)

    return {"entities": tuple(entities.values()), "relationships": tuple(relationships.values())}
