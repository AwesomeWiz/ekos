"""GitHub repository adapter (REST v3): issues, pull requests, closing commits, commits and authors.

One scope per repository. Partitions: ``("issue", <repository token>)`` plus the whole ``resolves``,
``commit_with_author`` and ``author`` relations (so one GitHub instance scope per tenant asserts those,
until the template registry v1 defines narrower partitions).

Valid time is reconstructed from source-stated times only:

* issue / pull request state and priority label: walked back from the current state through the issue
  events (``closed``, ``reopened``, ``labeled``, ``unlabeled``), from ``created_at``;
* ``resolves``: a ``closed`` event that names a ``commit_id`` opens a resolution episode at the event
  time, ended by the next ``reopened`` event (GITHUB_CLOSED_COMMIT attribution);
* ``commit_with_author``: from the commit's committer date; author = the stable GitHub account id
  (``None`` if GitHub could not link the commit to an account; the evaluator then abstains);
* ``author``: from the account's ``created_at``.

An event type that changes tracked state but is not understood (e.g. ``transferred``) makes the issue
``Undecodable``: guessing its history could produce a wrong exact answer.

Source binding and vanished records (Phase 2 ingestion, documented provider behaviour only):

* The scope is bound to the NATIVE repository id. Every read first resolves ``owner/name`` and
  refuses (``BindingMismatch``) when it names another repository, e.g. one deleted and recreated
  under the same name. A rename keeps the native id; GitHub redirects the old name (followed only
  within the configured API origin), and the current ``full_name`` is used from then on.
* ``locate`` classifies an issue or pull request the listing no longer contains, by the number
  recorded as its locator. GitHub documents: 410 Gone = deleted from a repository the caller can
  read (deletion); 301 Moved Permanently = transferred; 404 = transferred to, or deleted from, a
  repository the caller cannot read. GitHub does not document whether a transferred issue keeps
  its id or its history, so a transfer (301, or the issue now under another repository) and a 404
  are left unclassified: the scope stays uncertified until an operator resolves the record.
* Commits and accounts live in whole-relation partitions, where nothing can move between
  partitions; the listing stays authoritative for them (``Unlocatable``).
* ``history_since`` is an operator attestation; by default certificates start at the scope's
  continuous observation period (see ``connectors.core``).
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urljoin, urlparse

from ..events import VersionDraft
from ..issue_model import (
    Author, CommitWithAuthor, EntityId, Issue, IssuePriority, IssueStatus, IssueValue, RecordKind,
    ResolutionAttribution, Resolves, ValueState,
)
from ..model import SourceReference, TimeBasis
from .core import (
    BindingMismatch, NormalizedFact, NotFound, Page, PermanentError, Response, TransferredOut, Transport,
    Unclassified, Undecodable, Unlocatable, check,
)

REDIRECTS = (301, 302, 307, 308)

UNDERSTOOD = {"closed", "reopened", "labeled", "unlabeled"}
STATE_CHANGING_UNKNOWN = {"transferred", "converted_to_discussion"}


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _next_link(headers: Mapping[str, str]) -> str | None:
    link = {k.lower(): v for k, v in headers.items()}.get("link", "")
    for part in link.split(","):
        if 'rel="next"' in part:
            return part[part.index("<") + 1:part.index(">")]
    return None


@dataclass
class GitHubRepositoryAdapter:
    transport: Transport
    tenant: str
    instance_id: str                       # canonical instance id, e.g. "demo"
    owner: str
    name: str
    repository_id: str                     # numeric repository id
    mapping_revision: str
    status_map: Mapping[str, IssueStatus]  # {"open": OPEN, "closed": CLOSED}
    priority_labels: Mapping[str, IssuePriority] = field(default_factory=dict)  # label name -> priority
    base_url: str = "https://api.github.com"
    headers: Mapping[str, str] = field(default_factory=dict)
    history_since: datetime | None = None  # operator attestation only (see module docstring)
    _accounts: dict = field(default_factory=dict, repr=False)
    _full_name: str | None = field(default=None, repr=False)

    @property
    def source_instance(self) -> str:
        return f"github:{self.instance_id}"

    @property
    def scope_id(self) -> str:
        return f"repository-{self.repository_id}"

    @property
    def repository_token(self) -> str:
        return f"github:{self.instance_id}:repository:{self.repository_id}"

    @property
    def partitions(self) -> tuple[tuple[str, str], ...]:
        return (("issue", self.repository_token), ("resolves", "*"), ("commit_with_author", "*"), ("author", "*"))

    def relation_of(self, record_key: str) -> str:
        kind = record_key.split(":")[2]
        return {"issue": "issue", "pull_request": "issue", "resolves": "resolves", "commit": "commit_with_author",
                "account": "author"}[kind]

    # ------------------------------------------------------------ HTTP

    def _send(self, url: str, params: Mapping[str, str] | None = None, *, follow: bool = True) -> Response:
        """One GET. Redirects are followed only within the configured API origin, so credentials in
        ``headers`` are never sent to a host taken from a response."""
        url = url if url.startswith("http") else f"{self.base_url}{url}"
        origin = urlparse(self.base_url)
        for _ in range(3):
            response = self.transport("GET", url, {"accept": "application/vnd.github+json", **self.headers},
                                      dict(params or {}))
            location = {k.lower(): v for k, v in response.headers.items()}.get("location")
            if not follow or response.status not in REDIRECTS or not location:
                return response
            target = urlparse(urljoin(url, location))
            if (target.scheme, target.netloc) != (origin.scheme, origin.netloc):
                raise PermanentError("Redirect outside the configured GitHub API origin.")
            url = target.geturl()
        raise PermanentError("Too many redirects.")

    def _get(self, url: str, params: Mapping[str, str] | None = None):
        response = check(self._send(url, params))
        return response.body, _next_link(response.headers)

    # ------------------------------------------------------------ source binding

    @property
    def repo_path(self) -> str:
        return f"/repos/{self._full_name or f'{self.owner}/{self.name}'}"

    def verify_binding(self) -> str:
        """Resolve the configured alias and require the bound native repository id."""
        body = check(self._send(f"/repos/{self.owner}/{self.name}")).body
        if not isinstance(body, dict) or str(body.get("id")) != str(self.repository_id):
            raise BindingMismatch(f"{self.owner}/{self.name} no longer names repository {self.repository_id}.")
        full_name = body.get("full_name")
        if not isinstance(full_name, str) or full_name.count("/") != 1:
            raise PermanentError("Repository response without a full name.")
        self._full_name = full_name
        return full_name

    def _all(self, url: str, params: Mapping[str, str]) -> list:
        items, next_url, first = [], url, True
        while next_url:
            body, next_url = self._get(next_url, params if first else None)
            first = False
            items += body
        return items

    # ------------------------------------------------------------ identities

    def _id(self, kind: str, native: str) -> EntityId:
        return EntityId.parse(self.tenant, f"github:{self.instance_id}:{kind}:{native}")

    def _source(self, key: str, version: str) -> SourceReference:
        return SourceReference(f"{self.source_instance}:{key}", version, self.repository_token)

    # ------------------------------------------------------------ issues

    def _priority(self, labels: set[str]) -> IssueValue:
        if not self.priority_labels:
            return IssueValue(ValueState.UNSUPPORTED, "no configured priority source")
        hits = sorted(labels & set(self.priority_labels))
        if not hits:
            return IssueValue(ValueState.MISSING)
        if len(hits) > 1:
            return IssueValue(ValueState.UNKNOWN, "conflicting priority labels")
        return IssueValue(ValueState.KNOWN, hits[0], self.priority_labels[hits[0]])

    def _status(self, raw: str) -> IssueValue:
        value = self.status_map.get(raw)
        return IssueValue(ValueState.KNOWN, raw, value) if value else IssueValue(ValueState.UNMAPPED, raw)

    def normalize_issue(self, issue: dict, events: list[dict]) -> list[NormalizedFact | Undecodable]:
        is_pr = "pull_request" in issue
        kind = "pull_request" if is_pr else "issue"
        key = None
        try:
            identity = self._id(kind, str(issue["id"]))
            key = identity.token
            state, labels = issue["state"], {label["name"] for label in issue.get("labels", [])}
            created = parse_time(issue["created_at"])
            ordered = sorted(events, key=lambda e: (parse_time(e["created_at"]), int(e["id"])))
            if any(e["event"] in STATE_CHANGING_UNKNOWN for e in ordered):
                raise PermanentError("issue history contains an event that cannot be interpreted")
            relevant = [e for e in ordered if e["event"] in UNDERSTOOD]
            intervals, end, end_marker = [], None, "open"
            for event in reversed(relevant):
                start = parse_time(event["created_at"])
                if end is None or start < end:
                    intervals.append((start, f"e{event['id']}", end, end_marker, state, frozenset(labels)))
                if event["event"] == "closed":
                    state = "open"
                elif event["event"] == "reopened":
                    state = "closed"
                elif event["event"] == "labeled":
                    labels.discard(event["label"]["name"])
                elif event["event"] == "unlabeled":
                    labels.add(event["label"]["name"])
                end, end_marker = start, f"e{event['id']}"
            if end is None or created < end:
                intervals.append((created, "c", end, end_marker, state, frozenset(labels)))
            repo = self._id("repository", self.repository_id)
            drafts = []
            for start, smark, stop, emark, st, labs in reversed(intervals):
                version = f"{smark}-{emark}~{self.mapping_revision}"   # mapping-qualified, as in jira.py
                fields = Issue(identity, repo, RecordKind.PULL_REQUEST if is_pr else RecordKind.ISSUE, self._status(st),
                               IssueValue(ValueState.MISSING) if is_pr else self._priority(set(labs)),
                               self.mapping_revision)
                drafts.append(VersionDraft(version, fields, start, stop, self.repository_token,
                                           self._source(key, version), TimeBasis.EFFECTIVE))
            locator = str(int(issue["number"]))
            out: list[NormalizedFact | Undecodable] = [NormalizedFact(key, "issue", tuple(drafts), issue["updated_at"],
                                                                      locator)]
            if not is_pr:
                out += self._resolutions(identity, ordered, locator)
            return out
        except (KeyError, TypeError, ValueError, PermanentError) as error:
            return [Undecodable(key, "issue" if key else None, f"{type(error).__name__}: {error}", issue)]

    def _resolutions(self, issue_id: EntityId, ordered: list[dict], locator: str | None = None) -> list[NormalizedFact]:
        facts = []
        for index, event in enumerate(ordered):
            if event["event"] != "closed" or not event.get("commit_id"):
                continue
            reopen = next((e for e in ordered[index + 1:] if e["event"] == "reopened"), None)
            commit = self._id("commit", f"{self.repository_id}:{event['commit_id']}")
            fact_id = f"github:{self.instance_id}:resolves:{event['id']}"
            version = "open" if reopen is None else f"until-e{reopen['id']}"
            draft = VersionDraft(version, Resolves(issue_id, commit, ResolutionAttribution.GITHUB_CLOSED_COMMIT),
                                 parse_time(event["created_at"]), None if reopen is None else parse_time(reopen["created_at"]),
                                 self.repository_token, self._source(fact_id, version), TimeBasis.EFFECTIVE)
            facts.append(NormalizedFact(fact_id, "resolves", (draft,), event["created_at"], locator))
        return facts

    def _events(self, number) -> list[dict]:
        return self._all(f"{self.repo_path}/issues/{number}/events", {"per_page": "100"})

    # ------------------------------------------------------------ commits and authors

    def _account(self, account_id: str) -> dict:
        if account_id not in self._accounts:
            self._accounts[account_id] = self._get(f"/user/{account_id}")[0]
        return self._accounts[account_id]

    def normalize_commit(self, commit: dict) -> list[NormalizedFact | Undecodable]:
        key = None
        try:
            identity = self._id("commit", f"{self.repository_id}:{commit['sha']}")
            key = identity.token
            committed = parse_time(commit["commit"]["committer"]["date"])
            author = commit.get("author")
            author_id = self._id("account", str(author["id"])) if author and author.get("id") is not None else None
            out: list[NormalizedFact | Undecodable] = [NormalizedFact(key, "commit_with_author", (VersionDraft(
                "1", CommitWithAuthor(identity, author_id), committed, None, self.repository_token,
                self._source(key, "1"), TimeBasis.EFFECTIVE),), commit["sha"])]
            if author_id is not None:
                account = self._account(str(author["id"]))
                out.append(NormalizedFact(author_id.token, "author", (VersionDraft(
                    "1", Author(author_id), parse_time(account["created_at"]), None, self.repository_token,
                    self._source(author_id.token, "1"), TimeBasis.EFFECTIVE),), "1"))
            return out
        except (KeyError, TypeError, ValueError) as error:
            return [Undecodable(key, "commit_with_author" if key else None, f"{type(error).__name__}: {error}", commit)]

    # ------------------------------------------------------------ adapter contract

    def changes(self, cursor: str | None) -> Page:
        """Cursor = '<issues since ISO>|<commits since ISO>'. ``since`` is inclusive: overlap is deduped."""
        issues_since, commits_since = (cursor or "1970-01-01T00:00:00Z|1970-01-01T00:00:00Z").split("|")
        self.verify_binding()
        issues = self._all(f"{self.repo_path}/issues",
                           {"state": "all", "sort": "updated", "direction": "asc", "since": issues_since,
                            "per_page": "100"})
        commits = self._all(f"{self.repo_path}/commits", {"since": commits_since, "per_page": "100"})
        items: list = []
        for issue in issues:
            items += self.normalize_issue(issue, self._events(issue["number"]))
        for commit in sorted(commits, key=lambda c: c["commit"]["committer"]["date"]):
            items += self.normalize_commit(commit)
        new_issues = max([issues_since] + [i["updated_at"] for i in issues])
        new_commits = max([commits_since] + [c["commit"]["committer"]["date"] for c in commits])
        return Page(tuple(items), f"{new_issues}|{new_commits}", False)

    def listing(self) -> Iterator[NormalizedFact | Undecodable]:
        seen: set[str] = set()
        self.verify_binding()
        for issue in self._all(f"{self.repo_path}/issues", {"state": "all", "per_page": "100"}):
            yield from self.normalize_issue(issue, self._events(issue["number"]))
        for commit in self._all(f"{self.repo_path}/commits", {"per_page": "100"}):
            for item in self.normalize_commit(commit):
                if isinstance(item, NormalizedFact) and item.relation == "author":
                    if item.fact_id in seen:
                        continue
                    seen.add(item.fact_id)
                yield item

    def fetch(self, record_key: str) -> list[NormalizedFact]:
        kind = record_key.split(":")[2]
        if kind not in ("issue", "pull_request"):
            raise PermanentError(f"Refresh of {kind} records is done by reconciliation.")
        # GitHub addresses issues by number; webhook extraction passes '<token>#<number>'.
        token, _, number = record_key.partition("#")
        self.verify_binding()
        response = self._send(f"{self.repo_path}/issues/{number}", follow=False)
        if response.status == 410:
            raise NotFound(f"{token}: deleted (HTTP 410)")
        if response.status == 404:
            raise Unclassified(f"{token}: HTTP 404 (deleted or transferred out of reach)")
        if response.status in REDIRECTS:
            raise TransferredOut(f"{token}: transferred (HTTP {response.status})")
        issue = check(response).body
        self._require_here(issue, token)
        items = self.normalize_issue(issue, self._events(number))
        bad = [i for i in items if isinstance(i, Undecodable)]
        if bad:
            raise PermanentError(bad[0].error)
        return items

    def _require_here(self, issue: dict, token: str) -> None:
        """The response is this record, in this repository (a transport may have followed a transfer)."""
        url = str(issue.get("repository_url") or "")
        if url and not url.lower().endswith(self.repo_path.lower()):
            raise TransferredOut(f"{token}: now in another repository")
        if str(issue.get("id")) != token.rsplit(":", 1)[-1]:
            raise Unclassified(f"{token}: the recorded number now names another record")

    def locate(self, record_key: str, locator: str | None = None) -> NormalizedFact:
        """Classify a record the listing no longer contains (see the module docstring)."""
        kind = record_key.split(":")[2]
        if kind in ("commit", "account"):
            raise Unlocatable(f"{kind} records live in whole-relation partitions")
        if locator is None:
            raise Unclassified(f"{record_key}: no locator recorded")
        if kind == "resolves":
            self.verify_binding()
            response = self._send(f"{self.repo_path}/issues/{locator}", follow=False)
            if response.status == 410:
                raise NotFound(f"{record_key}: its issue was deleted (HTTP 410)")
            if response.status == 404:
                raise Unclassified(f"{record_key}: HTTP 404 for its issue")
            if response.status in REDIRECTS:
                raise TransferredOut(f"{record_key}: its issue was transferred")
            issue = check(response).body
            items = self.normalize_issue(issue, self._events(locator))
            match = [i for i in items if isinstance(i, NormalizedFact) and i.fact_id == record_key]
            if any(isinstance(i, Undecodable) for i in items):
                raise PermanentError(f"{record_key}: its issue history cannot be interpreted")
            if not match:
                raise NotFound(f"{record_key}: no longer derived from its issue")
            return match[0]
        items = self.fetch(f"{record_key}#{locator}")
        return next(i for i in items if i.fact_id == record_key)


def webhook_keys(adapter: GitHubRepositoryAdapter):
    """Record keys for ``issues`` / ``pull_request`` webhook payloads (refreshed by number)."""
    def extract(payload: dict) -> list[str]:
        if "issue" in payload:
            item, kind = payload["issue"], ("pull_request" if "pull_request" in payload["issue"] else "issue")
        else:
            item, kind = payload["pull_request"], "pull_request"
        return [f"github:{adapter.instance_id}:{kind}:{item['id']}#{item['number']}"]
    return extract
