"""The oracle's own registry of the four TIDE version-1 exact-query templates.

Template evaluation modules (service_owners, membership, resolvers) are added in
later stages. This registry is used now to bind and validate packet queries.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TemplateSpec:
    name: str
    version: int
    parameter: str
    # How the single parameter is interpreted:
    #   "opaque"  - an opaque identifier (service id)
    #   "scope"   - an entity token of kind project or repository
    #   "issue"   - an entity token of kind issue
    parameter_kind: str


TEMPLATES: dict[str, TemplateSpec] = {
    spec.name: spec
    for spec in (
        TemplateSpec("service_owners", 1, "service_id", "opaque"),
        TemplateSpec("open_high_priority", 1, "project_id", "scope"),
        TemplateSpec("count_open_high_priority", 1, "project_id", "scope"),
        TemplateSpec("issue_resolvers", 1, "issue_id", "issue"),
    )
}

MEMBERSHIP_TEMPLATES = frozenset({"open_high_priority", "count_open_high_priority"})
