"""Compatibility between TIDE temporal fact tokens and the canonical source identity (Phase 2, WS2).

This module defines no identity. Canonical enterprise resource keys belong to the published schema
``github-source-v1`` (Abhishikth, ``backend/knowledge/source_identity.py`` at 5db9798f). TIDE keys
temporal facts by ``EntityId`` tokens (``github:<instance>:<kind>:<native>``) and versions them in valid
and transaction time. This module translates between the two under an explicit ``GitHubBinding`` and
refuses (``UntranslatableIdentity``) whatever the published schema does not determine. Vectors produced
by executing the published module (``tests/source_identity_vectors_github_source_v1.json``) pin the
translation: a schema change must fail those tests, never re-key facts silently.

Correspondence (spec: docs/source-identity-compatibility-arnold.md):

    TIDE token                                   github-source-v1 key (prefix = repository key)
    github:<i>:repository:<repo>                 <prefix>
    github:<i>:commit:<repo>:<sha>               <prefix>:commit:<sha>
    github:<i>:issue:<id>        (located in repo) <prefix>:issue:id-<id>
    github:<i>:pull_request:<id> (located in repo) <prefix>:pull_request:id-<id>
    github:<i>:account:<id>      (per repository)  <prefix>:account:<id>

``<i>`` is the binding's TIDE instance id: the percent-encoded ``connector_id``, the same component the
schema uses for its source instance (``source_instance = connector_id`` until equivalence is certified).
Issue tokens carry no repository: the repository is the one the fact version places the issue in, so the
caller passes it and it must equal the binding's. Accounts are instance-scoped in TIDE and
repository-scoped in the schema, so one TIDE account maps to one key per bound repository. ``issue:number-N``
keys, ``readme``/``document`` resources and Jira identities have no TIDE counterpart and are refused.
"""

from dataclasses import dataclass
import re
from urllib.parse import quote, unquote

from .issue_model import EntityId, EntityKind, SourceInstance
from .model import validate_identifier

IDENTITY_SCHEMA = "github-source-v1"
COMPATIBILITY_REVISION = "tide-compat-github-source-v1@1"
HOST = "github.com"
_NATIVE = re.compile(r"[1-9][0-9]*")


class UntranslatableIdentity(ValueError):
    """The published schema does not determine a counterpart (refuse; never guess)."""


def _component(value: str) -> str:
    validate_identifier(value)
    return quote(value, safe="")


@dataclass(frozen=True, slots=True)
class GitHubBinding:
    """One connector binding of one repository, by native id (the alias is mutable and not identity)."""

    tenant: str
    connector_id: str
    repository_id: str
    identity_schema: str = IDENTITY_SCHEMA
    host: str = HOST

    def __post_init__(self) -> None:
        _component(self.tenant)
        _component(self.connector_id)
        if not isinstance(self.repository_id, str) or not _NATIVE.fullmatch(self.repository_id):
            raise ValueError("A binding needs the repository's positive native id.")
        if self.identity_schema != IDENTITY_SCHEMA:
            raise UntranslatableIdentity(f"No compatibility mapping for identity schema {self.identity_schema!r}.")
        if self.host != HOST:
            raise UntranslatableIdentity("github-source-v1 fixes the host to github.com (no GitHub Enterprise keys).")

    @property
    def instance_id(self) -> str:
        """TIDE instance id: the schema's source-instance component (percent-encoded connector id)."""
        return _component(self.connector_id)

    @property
    def source_instance(self) -> str:
        """The ledger's source instance for this binding's scopes and observations."""
        return f"github:{self.instance_id}"

    @property
    def repository_token(self) -> str:
        return f"github:{self.instance_id}:repository:{self.repository_id}"

    @property
    def prefix(self) -> str:
        return ":".join((IDENTITY_SCHEMA, _component(self.tenant), self.host, self.instance_id, "repository",
                         self.repository_id))

    def provenance(self) -> dict:
        """What to record next to a translated key (the projection id is provenance, never identity)."""
        return {"identity_schema": self.identity_schema, "compatibility_revision": COMPATIBILITY_REVISION,
                "tenant": self.tenant, "connector_id": self.connector_id, "source_instance": self.source_instance,
                "repository_native_id": self.repository_id, "repository_key": self.prefix}


def canonical_key(binding: GitHubBinding, token: str, *, located_in: str | None = None) -> str:
    """The github-source-v1 key of a TIDE token. ``located_in`` is required for issues and pull requests:
    the repository token the fact version places them in (it must be the binding's repository)."""
    identity = EntityId.parse(binding.tenant, token)
    if identity.source != SourceInstance("github", binding.instance_id):
        raise UntranslatableIdentity("The token belongs to another source instance than the binding.")
    kind = identity.kind
    if kind is EntityKind.REPOSITORY:
        if identity.native_id != binding.repository_id:
            raise UntranslatableIdentity("The repository is not the bound repository.")
        return binding.prefix
    if kind is EntityKind.COMMIT:
        if identity.repository_id != binding.repository_id:
            raise UntranslatableIdentity("The commit belongs to another repository than the binding.")
        return f"{binding.prefix}:commit:{_component(identity.native_id)}"
    if kind in (EntityKind.ISSUE, EntityKind.PULL_REQUEST):
        if located_in is None:
            raise UntranslatableIdentity("Issue tokens carry no repository: pass the fact's repository.")
        if located_in != binding.repository_token:
            raise UntranslatableIdentity("The fact places the issue in another repository than the binding.")
        if not _NATIVE.fullmatch(identity.native_id):
            raise UntranslatableIdentity("Only provider-native issue ids translate.")
        return f"{binding.prefix}:{kind.value}:id-{identity.native_id}"
    if kind is EntityKind.ACCOUNT:
        if not _NATIVE.fullmatch(identity.native_id):
            raise UntranslatableIdentity("Only provider-native account ids translate.")
        return f"{binding.prefix}:account:{identity.native_id}"
    raise UntranslatableIdentity(f"No github-source-v1 counterpart for {kind.value!r} identities.")


def temporal_token(binding: GitHubBinding, key: str) -> str:
    """The TIDE token of a github-source-v1 key of the bound repository (the inverse of ``canonical_key``)."""
    if not isinstance(key, str) or not (key == binding.prefix or key.startswith(binding.prefix + ":")):
        raise UntranslatableIdentity("The key does not belong to the bound repository.")
    if key == binding.prefix:
        return binding.repository_token
    kind, _, native = key[len(binding.prefix) + 1:].partition(":")
    if not native or ":" in native:
        raise UntranslatableIdentity("Malformed resource key.")
    base = f"github:{binding.instance_id}"
    if kind == "commit":
        sha = unquote(native)
        if _component(sha) != native or ":" in sha:
            raise UntranslatableIdentity("Non-canonical commit component.")
        return f"{base}:commit:{binding.repository_id}:{sha}"
    if kind in ("issue", "pull_request"):
        if native.startswith("number-"):
            raise UntranslatableIdentity("Issue numbers are repository-local and change on transfer; TIDE keys "
                                         "issues by native id only.")
        if not native.startswith("id-") or not _NATIVE.fullmatch(native[3:]):
            raise UntranslatableIdentity("Malformed issue identity.")
        return f"{base}:{kind}:{native[3:]}"
    if kind == "account":
        if not _NATIVE.fullmatch(native):
            raise UntranslatableIdentity("Malformed account identity.")
        return f"{base}:account:{native}"
    raise UntranslatableIdentity(f"No temporal relation holds {kind!r} resources.")
