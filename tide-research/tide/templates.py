"""Versioned binding for TIDE's supported structured query templates."""

from collections.abc import Mapping
from typing import Literal

from .issue_model import CountOpenHighPriorityQuery, IssueQuery, IssueResolversQuery, OpenHighPriorityQuery
from .model import ServiceOwnersQuery

BoundQuery = ServiceOwnersQuery | IssueQuery

_TEMPLATES = {
    ServiceOwnersQuery.template: (ServiceOwnersQuery, "service_id"),
    OpenHighPriorityQuery.template: (OpenHighPriorityQuery, "project_id"),
    CountOpenHighPriorityQuery.template: (CountOpenHighPriorityQuery, "project_id"),
    IssueResolversQuery.template: (IssueResolversQuery, "issue_id"),
}

class QueryBindingError(ValueError):
    def __init__(self, code: Literal["invalid_query", "unsupported"], message: str) -> None:
        super().__init__(message)
        self.code = code


def bind_query(payload: object) -> BoundQuery:
    """Validate a decoded JSON object and bind a known template version."""
    if not isinstance(payload, Mapping) or set(payload) != {"template", "template_version", "params"}:
        raise QueryBindingError("invalid_query", "Expected template, template_version and params.")

    template = payload["template"]
    version = payload["template_version"]
    params = payload["params"]
    if not isinstance(template, str) or not template.strip() or type(version) is not int or version < 1:
        raise QueryBindingError("invalid_query", "Expected a template name and a positive integer version.")
    registered = _TEMPLATES.get(template)
    if registered is None or version != registered[0].version:
        raise QueryBindingError("unsupported", "This query template or version is unsupported.")
    query_type, parameter = registered
    if not isinstance(params, Mapping) or set(params) != {parameter}:
        raise QueryBindingError("invalid_query", f"Expected exactly one {parameter} parameter.")
    try:
        return query_type(params[parameter])
    except ValueError:
        raise QueryBindingError("invalid_query", f"{parameter} must be a valid canonical identifier.") from None
