"""Opaque identifiers, principals and source-qualified entity tokens.

Independent implementation of the identity grammar used by AT01 packet v1:

* Opaque identifiers (tenants, principals, fact ids, versions, resources, service
  and owner ids) are compared by exact string equality. Spelling and case are
  preserved.
* Entity tokens are ``system:instance:kind:native`` or, for commits,
  ``system:instance:commit:repository:native``. Their canonical form is the
  re-joined token, so parsing and formatting round-trip exactly.
"""

from dataclasses import dataclass

from .errors import OracleInputError

SYSTEMS = frozenset({"jira", "github"})
KINDS = frozenset({"project", "repository", "issue", "pull_request", "commit", "account"})
# Source-system restrictions for scope and code identities (research decision M1.3-01).
_REQUIRED_SYSTEM = {"project": "jira", "repository": "github", "commit": "github"}


def require_identifier(value: object, path: str) -> str:
    """Return `value` if it is a usable opaque identifier.

    Provisional rule P-01: identifiers must be non-empty strings without
    surrounding whitespace or ASCII control characters, so that two spellings
    that look identical cannot denote different principals or resources.
    """
    if type(value) is not str or not value:
        raise OracleInputError(path, "expected a non-empty string identifier")
    if value.strip() != value:
        raise OracleInputError(path, "identifier has surrounding whitespace")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise OracleInputError(path, "identifier contains a control character")
    return value


def _token_component(value: str, path: str) -> str:
    if not value:
        raise OracleInputError(path, "entity token has an empty component")
    if any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value):
        raise OracleInputError(path, "entity token component contains whitespace or a control character")
    return value


@dataclass(frozen=True, slots=True)
class Principal:
    tenant: str
    principal_id: str


@dataclass(frozen=True, slots=True)
class EntityToken:
    """A source-qualified native identity. Tenant scoping is carried separately."""

    system: str
    instance: str
    kind: str
    native: str
    repository: str | None = None

    @classmethod
    def parse(cls, value: object, path: str) -> "EntityToken":
        token = require_identifier(value, path)
        parts = token.split(":")
        if len(parts) < 4:
            raise OracleInputError(path, "expected system:instance:kind:native")
        system, instance, kind = parts[0], parts[1], parts[2]
        if system not in SYSTEMS:
            raise OracleInputError(path, f"unsupported source system {system!r}")
        if kind not in KINDS:
            raise OracleInputError(path, f"unsupported entity kind {kind!r}")
        required = _REQUIRED_SYSTEM.get(kind)
        if required is not None and system != required:
            raise OracleInputError(path, f"a {kind} identity requires a {required} source")
        _token_component(instance, path)
        rest = parts[3:]
        if kind == "commit":
            if len(rest) != 2:
                raise OracleInputError(path, "a commit token needs repository and native components")
            return cls(system, instance, kind, _token_component(rest[1], path), _token_component(rest[0], path))
        if len(rest) != 1:
            raise OracleInputError(path, "only commit tokens carry a repository qualifier")
        return cls(system, instance, kind, _token_component(rest[0], path))

    @property
    def source_instance(self) -> tuple[str, str]:
        return self.system, self.instance

    @property
    def token(self) -> str:
        qualifiers = (self.repository, self.native) if self.repository is not None else (self.native,)
        return ":".join((self.system, self.instance, self.kind, *qualifiers))

    def require_kind(self, path: str, *kinds: str) -> "EntityToken":
        if self.kind not in kinds:
            raise OracleInputError(path, f"expected an entity of kind {' or '.join(kinds)}, got {self.kind}")
        return self
