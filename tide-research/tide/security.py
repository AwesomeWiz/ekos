"""Public structured result projection. Never serialize internal ACL or cache records."""

import json

from .evaluator import ExactResult
from .issue_evaluator import IssueCountResult, IssueListResult, IssueResolverResult
from .model import EvaluationFailure


def citations(witnesses):
    sources = {(source.source_id, source.version) for witness in witnesses
               for source in (witness.source, *witness.additional_sources)}
    return [{"id": source, "version": version} for source, version in sorted(sources)]


def seal(result) -> bytes:
    if isinstance(result, EvaluationFailure):
        payload = {"status": result.status}
    elif isinstance(result, ExactResult):
        payload = {"status": "exact", "rows": [
            {"owner_id": row.owner_id, "sources": citations(row.witnesses)} for row in result.rows]}
    elif isinstance(result, (IssueListResult, IssueCountResult)):
        rows = result.evidence if isinstance(result, IssueCountResult) else result.rows
        payload = {"status": "exact", "rows": [
            {"issue_id": row.issue_id.token, "sources": citations(row.witnesses)} for row in rows]}
        if isinstance(result, IssueCountResult):
            payload["visible_count"] = result.visible_count
    elif isinstance(result, IssueResolverResult):
        payload = {"status": "exact", "rows": [
            {"commit_id": row.commit_id.token, "author_id": row.author_id.token,
             "sources": citations(atom for path in row.witnesses for atom in path)} for row in result.rows]}
    else:
        raise TypeError("Unsupported evaluation result")
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
