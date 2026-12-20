"""Versioned application source identity, independent of TIDE query keys."""

from dataclasses import dataclass
import hashlib
import json
import re
from urllib.parse import quote, urlparse


SCHEMA = "github-source-v1"


def canonical_digest(value) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def component(value: str) -> str:
    if not isinstance(value, str) or not value or value.strip() != value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("Invalid source identity component")
    return quote(value, safe="")


def native_id(value) -> str:
    if type(value) is not int or value <= 0:
        raise ValueError("A positive provider-native ID is required")
    return str(value)


def issue_identity(issue: dict) -> str:
    """Keep native ID and repository-local number namespaces distinct."""
    if issue.get("id") is not None:
        return "id-" + native_id(issue["id"])
    return "number-" + native_id(issue["number"])


def repository_alias(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
        raise ValueError("Invalid GitHub repository name")
    if any(part in (".", "..") for part in value.split("/")):
        raise ValueError("Invalid GitHub repository name")
    return value.casefold()


def configured_alias(url: str) -> str:
    parsed = urlparse(url or "")
    if (parsed.scheme != "https" or parsed.netloc.casefold() != "github.com"
            or parsed.params or parsed.query or parsed.fragment):
        raise ValueError("A GitHub HTTPS repository URL is required")
    return repository_alias(parsed.path.strip("/"))


@dataclass(frozen=True)
class SourceIdentity:
    tenant: str
    connector_id: str
    repository_id: str
    alias: str

    def __post_init__(self):
        component(self.tenant)
        component(self.connector_id)
        if not isinstance(self.repository_id, str) or not re.fullmatch(r"[1-9][0-9]*", self.repository_id):
            raise ValueError("Invalid native repository ID")
        repository_alias(self.alias)

    @classmethod
    def from_repository(cls, tenant, connector_id, repository):
        repository_alias(repository["full_name"])
        return cls(tenant, connector_id, native_id(repository.get("id")), repository["full_name"])

    @property
    def source_instance(self):
        # A connector binding remains a separate source until equivalence is certified.
        return self.connector_id

    def resource(self, kind, native=None):
        if kind not in {"repository", "commit", "issue", "pull_request", "account", "readme", "document"}:
            raise ValueError("Unsupported resource kind")
        prefix = ":".join((SCHEMA, component(self.tenant), "github.com", component(self.source_instance),
                           "repository", self.repository_id))
        if kind == "repository":
            if native is not None:
                raise ValueError("Repository key already contains native ID")
            return prefix
        return f"{prefix}:{kind}:{component(native)}"

    def properties(self):
        return {"identity_schema": SCHEMA, "organization_id": self.tenant, "connector_id": self.connector_id,
                "source_instance": self.source_instance, "source": "github",
                "repository_native_id": self.repository_id, "repository_key": self.resource("repository"),
                "repository": self.alias}


def projection_id(identity: SourceIdentity, data: dict, connector_name="GitHub") -> str:
    if SourceIdentity.from_repository(identity.tenant, identity.connector_id, data["repository"]) != identity:
        raise ValueError("Source data does not match repository binding")
    if any(len(data.get(kind) or []) > 1000 for kind in ("commits", "issues", "branches", "docs")):
        raise ValueError("GitHub projection exceeds record limit")
    if len(json.dumps(data, ensure_ascii=False).encode("utf-8")) > 16 * 1024 * 1024:
        raise ValueError("GitHub projection exceeds payload limit")
    return canonical_digest({"schema": SCHEMA, "binding": identity.properties(), "data": data,
                             "connector_name": connector_name})


def storage_id(projection: str, resource: str) -> str:
    return f"{SCHEMA}:{projection}:{resource}"
