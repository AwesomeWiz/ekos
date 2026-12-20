"""Jira Cloud issue adapter (REST v3) for one project scope.

Valid time comes from the source, never from the sync clock: the adapter rebuilds each issue's history
from its changelog. Starting from the current status, priority and project, it walks the histories
newest-first, reverting tracked fields to their ``from`` values. Each interval between tracked
transitions becomes one EFFECTIVE version ``[start, end)``; the first interval starts at the issue's
``created`` time. Version ids name both interval ends, so closing an interval later is a new version
rather than an in-place edit (L1).

If the changelog cannot be read completely the issue is ``Undecodable`` (dead-lettered, scope
decertified): an incomplete history would assert wrong values for earlier valid times.

Moves between projects: the issue is asserted by the scope of its CURRENT project, and the full history
(including intervals in the old project) is carried in the drafts. The ledger closes the old scope's open
version (proposal r1 §2.4 membership rule).

Vanished issues. Jira's published OpenAPI description of ``GET /rest/api/3/issue/{issueIdOrKey}``
documents 404 as "Returned if the issue is not found or the user does not have permission to view
it": a 404 cannot tell a deletion from a move into a project this credential cannot browse. ``locate``
and ``fetch`` therefore raise ``Unclassified`` on 404 (the scope stays uncertified until an operator
resolves it), except when a signed ``jira:issue_deleted`` webhook confirmed the deletion (record key
suffix ``#deleted``), where 404 is a confirmed deletion. ``history_since`` is an operator
attestation; by default certificates start at the scope's continuous observation period.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from ..events import VersionDraft
from ..issue_model import EntityId, Issue, IssuePriority, IssueStatus, IssueValue, RecordKind, ValueState
from ..model import SourceReference, TimeBasis
from .core import (
    NormalizedFact, NotFound, Page, PermanentError, Transport, Unclassified, Undecodable, check,
)

TRACKED = {"status": "status", "priority": "priority", "project": "project"}


def parse_time(value: str) -> datetime:
    # Jira: 2026-01-02T03:04:05.000+0000
    text = value.replace("Z", "+0000")
    if len(text) > 5 and text[-5] in "+-" and text[-3] != ":":
        text = text[:-2] + ":" + text[-2:]
    return datetime.fromisoformat(text)


@dataclass
class JiraIssueAdapter:
    transport: Transport
    tenant: str
    instance_id: str                 # canonical source instance id, e.g. "demo"
    project_id: str                  # Jira numeric project id
    project_key: str
    mapping_revision: str
    status_map: Mapping[str, IssueStatus]
    priority_map: Mapping[str, IssuePriority]
    base_url: str = "https://example.atlassian.net"
    headers: Mapping[str, str] = field(default_factory=dict)
    page_size: int = 50
    history_since: datetime | None = None  # operator attestation only (see module docstring)

    @property
    def source_instance(self) -> str:
        return f"jira:{self.instance_id}"

    @property
    def scope_id(self) -> str:
        return f"project-{self.project_id}"

    @property
    def project_token(self) -> str:
        return f"jira:{self.instance_id}:project:{self.project_id}"

    @property
    def partitions(self) -> tuple[tuple[str, str], ...]:
        return (("issue", self.project_token),)

    def relation_of(self, record_key: str) -> str:
        return "issue"

    # ------------------------------------------------------------ HTTP

    def _get(self, path: str, params: Mapping[str, str]) -> dict:
        return check(self.transport("GET", f"{self.base_url}{path}", dict(self.headers), dict(params))).body

    def _search(self, jql: str, start_at: int) -> dict:
        return self._get("/rest/api/3/search", {"jql": jql, "startAt": str(start_at), "maxResults": str(self.page_size),
                                                "expand": "changelog", "fields": "created,updated,status,priority,project"})

    def _histories(self, issue: dict) -> list[dict]:
        log = issue.get("changelog") or {"histories": [], "total": 0}
        histories = list(log.get("histories", []))
        total = log.get("total", len(histories))
        while len(histories) < total:
            page = self._get(f"/rest/api/3/issue/{issue['id']}/changelog",
                             {"startAt": str(len(histories)), "maxResults": "100"})
            values = page.get("values", [])
            if not values:
                raise PermanentError("Changelog ended before its stated total.")
            histories += values
        return histories

    # ------------------------------------------------------------ normalization

    def fact_id(self, issue_id: str) -> str:
        return f"jira:{self.instance_id}:issue:{issue_id}"

    def _value(self, raw: str | None, mapping: Mapping) -> IssueValue:
        if raw is None:
            return IssueValue(ValueState.MISSING)
        canonical = mapping.get(raw)
        return IssueValue(ValueState.KNOWN, raw, canonical) if canonical else IssueValue(ValueState.UNMAPPED, raw)

    def normalize(self, issue: dict) -> NormalizedFact | Undecodable:
        key = None
        try:
            key = self.fact_id(str(issue["id"]))
            fields = issue["fields"]
            current = {"status": (fields.get("status") or {}).get("id"),
                       "priority": (fields.get("priority") or {}).get("id"),
                       "project": (fields.get("project") or {}).get("id")}
            created = parse_time(fields["created"])
            histories = sorted(self._histories(issue), key=lambda h: (parse_time(h["created"]), str(h["id"])),
                               reverse=True)
            intervals = []  # (start, start_marker, end, end_marker, values)
            end, end_marker = None, "open"
            for history in histories:
                items = [i for i in history.get("items", []) if (i.get("fieldId") or i.get("field")) in TRACKED]
                if not items:
                    continue
                start = parse_time(history["created"])
                if end is None or start < end:
                    intervals.append((start, f"h{history['id']}", end, end_marker, dict(current)))
                for item in items:
                    current[TRACKED[item.get("fieldId") or item.get("field")]] = item.get("from")
                end, end_marker = start, f"h{history['id']}"
            if end is None or created < end:
                intervals.append((created, "c", end, end_marker, dict(current)))
            drafts = tuple(self._draft(str(issue["id"]), start, smark, stop, emark, values)
                           for start, smark, stop, emark, values in reversed(intervals))
            return NormalizedFact(key, "issue", drafts, str(fields.get("updated") or fields["created"]))
        except NotFound:
            raise
        except (KeyError, TypeError, ValueError, PermanentError) as error:
            return Undecodable(key, "issue" if key else None, f"{type(error).__name__}: {error}", issue)

    def _draft(self, issue_id, start, start_marker, end, end_marker, values) -> VersionDraft:
        project = None if values["project"] is None else EntityId.parse(
            self.tenant, f"jira:{self.instance_id}:project:{values['project']}")
        fields = Issue(EntityId.parse(self.tenant, self.fact_id(issue_id)), project, RecordKind.ISSUE,
                       self._value(values["status"], self.status_map), self._value(values["priority"], self.priority_map),
                       self.mapping_revision)
        resource = project.token if project is not None else f"jira:{self.instance_id}:unscoped"
        # The mapping revision is part of the version id: re-normalizing under a new mapping yields new
        # immutable versions (L1) instead of a rewrite of the stored ones.
        version = f"{start_marker}-{end_marker}~{self.mapping_revision}"
        return VersionDraft(version, fields, start, end, resource,
                            SourceReference(f"{self.source_instance}:issue:{issue_id}", version, resource),
                            TimeBasis.EFFECTIVE)

    # ------------------------------------------------------------ adapter contract

    def changes(self, cursor: str | None) -> Page:
        """Cursor = '<updated minute>|<startAt>'. JQL time has minute precision, so pages overlap and
        duplicates are skipped by event id; nothing is ever skipped."""
        since, start_at = (cursor.split("|") + ["0"])[:2] if cursor else ("1970-01-01 00:00", "0")
        jql = f'project = {self.project_id} AND updated >= "{since}" ORDER BY updated ASC, id ASC'
        page = self._search(jql, int(start_at))
        issues = page.get("issues", [])
        items = tuple(self.normalize(issue) for issue in issues)
        more = int(start_at) + len(issues) < page.get("total", 0)
        if more:
            next_cursor = f"{since}|{int(start_at) + len(issues)}"
        elif issues:
            last = parse_time(issues[-1]["fields"]["updated"])
            next_cursor = f"{last.strftime('%Y-%m-%d %H:%M')}|0"
        else:
            next_cursor = cursor
        return Page(items, next_cursor, more)

    def listing(self) -> Iterator[NormalizedFact | Undecodable]:
        start_at = 0
        jql = f"project = {self.project_id} ORDER BY id ASC"
        while True:
            page = self._search(jql, start_at)
            issues = page.get("issues", [])
            for issue in issues:
                yield self.normalize(issue)
            start_at += len(issues)
            if not issues or start_at >= page.get("total", 0):
                return

    def locate(self, record_key: str, locator: str | None = None) -> NormalizedFact:
        """The issue's complete changelog-reconstructed history wherever it lives now.

        A 404 is ``Unclassified`` (deleted, or moved out of this credential's reach); it is a confirmed
        deletion (``NotFound``) only for a record key carrying the ``#deleted`` webhook confirmation."""
        key, _, hint = record_key.partition("#")
        issue_id = key.rsplit(":", 1)[-1]
        try:
            issue = self._get(f"/rest/api/3/issue/{issue_id}",
                              {"expand": "changelog", "fields": "created,updated,status,priority,project"})
        except NotFound:
            if hint == "deleted":
                raise NotFound(f"{key}: deletion confirmed by a signed jira:issue_deleted webhook") from None
            raise Unclassified(f"{key}: HTTP 404 (not found, or not visible to this credential)") from None
        fact = self.normalize(issue)
        if isinstance(fact, Undecodable):
            raise PermanentError(fact.error)
        return fact

    def fetch(self, record_key: str) -> list[NormalizedFact]:
        fact = self.locate(record_key)
        current = fact.drafts[-1].fields.project_id if fact.drafts else None
        if current is None or current.token != self.project_token:
            # The issue now lives in another project: that scope asserts it. Here it is gone.
            return [NormalizedFact(fact.fact_id, "issue", (), f"moved:{fact.update_marker}")]
        return [fact]


def webhook_keys(adapter: JiraIssueAdapter):
    """Record keys touched by a Jira webhook payload (``jira:issue_*`` events). A signed
    ``jira:issue_deleted`` event marks its key ``#deleted``: together with a 404 on re-fetch it is a
    confirmed deletion."""
    def extract(payload: dict) -> list[str]:
        key = adapter.fact_id(str(payload["issue"]["id"]))
        return [key + "#deleted"] if payload.get("webhookEvent") == "jira:issue_deleted" else [key]
    return extract
