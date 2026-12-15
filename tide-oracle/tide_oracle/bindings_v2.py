"""Resource bindings for the draft C-08 v2 policy model (D4.2b, in-process only).

Source: the ``resource_bindings`` row of the unratified C-08 v2 proposal
(antony-phase-2@43fe798): "Per tenant, immutable fact_id and fact_version.
Include required_resource_ids and source_versions, each with source_id, version
and required_resource_ids", and "Reject ... missing bindings".

The rule tying bindings to facts is the PROVISIONAL "must agree" rule approved
for D4.2b (it refuses input; it gives nothing a new meaning):

* every fact version of the view's tenant that evaluation can reach (the
  materialized versions: base facts not replaced by an event, event images and
  extra facts) has exactly one binding, keyed by ``(fact_id, fact_version)``;
* the union of the binding's resource ids equals the v1 ``required_resources``
  of that version (fact, primary source, additional resources, additional
  sources);
* the binding's ``(source_id, version)`` set equals the version's primary and
  additional sources.

Under this rule a binding never changes a decision, so the existing visibility
code authorizes v2 facts unchanged.

UNRESOLVED and therefore not given any meaning here: whether bindings may
replace the v1 resource fields, whether a binding names its own tenant (the
proposal's field list has no ``tenant_id``; bindings are read as belonging to
the view's tenant), whether an empty ``required_resource_ids`` list is meant to
be legal (accepted here because only the union is checked), whether bindings
for versions absent from the checkpoint are allowed (accepted and unused), and
whether a binding may be reissued for the same version.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .acl import required_resources
from .errors import OracleInputError
from .policy_v2 import _array, _object, _opaque, _unique
from .schema import FactRecord

BINDING_KEYS = frozenset({"fact_id", "fact_version", "required_resource_ids", "source_versions"})
SOURCE_BINDING_KEYS = frozenset({"source_id", "version", "required_resource_ids"})


@dataclass(frozen=True, slots=True, order=True)
class SourceBinding:
    source_id: str
    version: str
    required_resource_ids: frozenset[str]

    @property
    def key(self) -> tuple[str, str]:
        return (self.source_id, self.version)


@dataclass(frozen=True, slots=True)
class ResourceBinding:
    fact_id: str
    fact_version: str
    required_resource_ids: frozenset[str]
    source_versions: tuple[SourceBinding, ...]  # sorted by (source_id, version)

    @property
    def key(self) -> tuple[str, str]:
        return (self.fact_id, self.fact_version)

    @property
    def all_resources(self) -> frozenset[str]:
        return self.required_resource_ids.union(*(source.required_resource_ids for source in self.source_versions))

    @property
    def source_keys(self) -> frozenset[tuple[str, str]]:
        return frozenset(source.key for source in self.source_versions)


@dataclass(frozen=True, slots=True)
class BindingSet:
    tenant_id: str
    bindings: Mapping[tuple[str, str], ResourceBinding]  # read-only view, keyed by (fact_id, fact_version)

    def get(self, fact_id: str, version: str) -> ResourceBinding | None:
        return self.bindings.get((fact_id, version))


class BindingMismatch(OracleInputError):
    """A fact version has no binding, or its binding disagrees with the fact. Messages never echo identifiers."""


def _resource_ids(value: object, path: str) -> frozenset[str]:
    items = [_opaque(item, f"{path}[{i}]") for i, item in enumerate(_array(value, path))]
    return frozenset(_unique(items, path, "resource id"))


def parse_source_binding(value: object, path: str) -> SourceBinding:
    data = _object(value, path, SOURCE_BINDING_KEYS)
    return SourceBinding(_opaque(data["source_id"], f"{path}.source_id"), _opaque(data["version"], f"{path}.version"),
                         _resource_ids(data["required_resource_ids"], f"{path}.required_resource_ids"))


def parse_resource_binding(value: object, path: str) -> ResourceBinding:
    data = _object(value, path, BINDING_KEYS)
    sources = [parse_source_binding(item, f"{path}.source_versions[{i}]")
               for i, item in enumerate(_array(data["source_versions"], f"{path}.source_versions"))]
    _unique([source.key for source in sources], f"{path}.source_versions", "source version (source_id, version)")
    return ResourceBinding(_opaque(data["fact_id"], f"{path}.fact_id"),
                           _opaque(data["fact_version"], f"{path}.fact_version"),
                           _resource_ids(data["required_resource_ids"], f"{path}.required_resource_ids"),
                           tuple(sorted(sources, key=lambda source: source.key)))


def parse_resource_bindings(value: object, tenant_id: str, path: str = "resource_bindings") -> BindingSet:
    """Parse a binding array for one tenant. A repeated ``(fact_id, fact_version)`` is rejected."""
    tenant_id = _opaque(tenant_id, f"{path}.tenant")
    bindings = [parse_resource_binding(item, f"{path}[{i}]") for i, item in enumerate(_array(value, path))]
    _unique([binding.key for binding in bindings], path, "binding (fact_id, fact_version)")
    return BindingSet(tenant_id, MappingProxyType({binding.key: binding for binding in bindings}))


def _source_keys(fact: FactRecord) -> frozenset[tuple[str, str]]:
    return frozenset((source.source_id, source.version) for source in (fact.source, *fact.additional_sources))


def check_bindings(bindings: BindingSet, facts: Iterable[FactRecord], path: str = "resource_bindings") -> None:
    """Apply the provisional "must agree" rule to every version of the bindings' tenant. Other tenants' versions
    are never authorized (tenant equality comes first), so they need no binding."""
    for fact in facts:
        if fact.tenant != bindings.tenant_id:
            continue
        binding = bindings.get(fact.fact_id, fact.version)
        if binding is None:
            raise BindingMismatch(path, "a fact version of the tenant has no binding")
        if binding.all_resources != required_resources(fact):
            raise BindingMismatch(path, "a binding's resources disagree with its fact version")
        if binding.source_keys != _source_keys(fact):
            raise BindingMismatch(path, "a binding's source versions disagree with its fact version")
