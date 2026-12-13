"""Validate complete replacements of certified fixed-point snapshots."""

from .issue_snapshot import IssueSnapshot
from .model import Snapshot


def index_snapshots(tenant: str, snapshots: tuple[Snapshot | IssueSnapshot, ...]) -> dict:
    views = {}
    for view in snapshots:
        key = (view.covered_query, view.point)
        if view.tenant != tenant or key in views:
            raise ValueError("Invalid or ambiguous snapshot scope")
        views[key] = view
    return views
