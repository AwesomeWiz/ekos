"""Internal single-principal pilot. Use a dedicated tenant ledger and an endpoint-bound
end-user GET transport. Each run replaces the entire pilot tenant policy.
"""
from dataclasses import dataclass
import re
from urllib.parse import urlsplit

import httpx

from knowledge.source_identity import SourceIdentity, repository_alias
from tide.certified_acl import Certificate, EffectiveACL, publication_predecessor, publish
from tide.issue_model import EntityId, EntityKind, SourceInstance
from tide.model import Principal, validate_identifier
from tide.policy import ReadRule, TenantPolicy


@dataclass(frozen=True)
class GitHubRepository:
    identity: SourceIdentity

    def observe(self, get, account):
        # The transport exclusively owns a single user's credential for api.github.com.
        user = get("/user", {})
        repository = get("/repos/" + repository_alias(self.identity.alias), {})
        if (type(user["id"]) is not int or str(user["id"]) != account
                or SourceIdentity.from_repository(self.identity.tenant, self.identity.connector_id,
                                                  repository).repository_id != self.identity.repository_id):
            return False
        return repository["permissions"]["pull"] is True

    @property
    def binding(self):
        repo = self.identity.resource("repository")
        return self.identity.tenant, self.identity.source_instance, repo, repo


@dataclass(frozen=True)
class JiraIssue:
    tenant: str
    instance: str
    project_id: str
    issue_id: str

    def __post_init__(self):
        if any(not re.fullmatch(r"[1-9][0-9]*", v) for v in (self.project_id, self.issue_id)):
            raise ValueError("Expected numeric Jira IDs")

    def observe(self, get, account):
        user = get("/rest/api/3/myself", {})
        if user["active"] is not True or user["accountId"] != account:
            return False
        issue = get("/rest/api/3/issue/" + self.issue_id, {"fields": "project"})
        return issue["id"] == self.issue_id and issue["fields"]["project"]["id"] == self.project_id

    @property
    def binding(self):
        source = SourceInstance("jira", self.instance)
        scope = EntityId(self.tenant, source, EntityKind.PROJECT, self.project_id)
        issue = EntityId(self.tenant, source, EntityKind.ISSUE, self.issue_id)
        return self.tenant, "jira:" + self.instance, scope.token, issue.token


class AccountReader:
    """Construct only from the trusted connector registry and delegated end-user credential."""
    def __init__(self, target, account, origin, authorization, *, transport=None):
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or parsed.netloc != parsed.hostname or parsed.path
                or parsed.query or parsed.fragment or not parsed.hostname):
            raise ValueError("Invalid credential origin")
        if type(target) is GitHubRepository:
            if origin != "https://api.github.com":
                raise ValueError("Invalid GitHub origin")
        elif type(target) is not JiraIssue or not re.fullmatch(r"[a-z0-9-]+\.atlassian\.net", parsed.hostname):
            raise ValueError("Unsupported Jira Cloud origin")
        self.binding = target.binding
        self.account = account
        self._client = httpx.Client(base_url=origin, headers={"Authorization": authorization},
                                    follow_redirects=False, trust_env=False, timeout=10, transport=transport)

    def read(self, path, params):
        if not path.startswith("/") or path.startswith("//") or any(c in path for c in "\\?#"):
            raise ValueError("Invalid provider path")
        try:
            response = self._client.get(path, params=params)
            if response.status_code != 200 or "next" in response.links or "Content-Range" in response.headers:
                raise OSError("Permission observation unavailable")
            value = response.json()
            if type(value) is not dict:
                raise ValueError("Expected a singleton resource")
            return value
        except httpx.HTTPError:
            raise OSError("Permission observation unavailable") from None

    def close(self):
        self._client.close()


def observe_resource(target, principal: Principal, account: str, reader, *, event_id, observed_us, ttl_us):
    """Observe one exact object. reader is a trusted same-origin, GET-only transport pinned
    to the target connector and account. It returns a full singleton JSON object from
    HTTP 200 or raises OSError. Redirects, lists and partial responses are unsupported.
    observed_us is sampled before the first read. No query or content version is certified.
    """
    if type(target) not in (GitHubRepository, JiraIssue):
        raise ValueError("Unknown provider")
    tenant, source, scope, resource = target.binding
    if tenant != principal.tenant or type(ttl_us) is not int or not 0 < ttl_us <= 30_000_000:
        raise ValueError("Invalid observation binding or lifetime")
    validate_identifier(account)
    try:
        allowed = (reader.binding == target.binding and reader.account == account
                   and target.observe(reader.read, account))
    except (OSError, KeyError, TypeError, ValueError):
        allowed = False
    cert = Certificate(tenant, source, scope, event_id, (resource,), ((principal.principal_id, account),),
                       observed_us, observed_us + ttl_us, allowed, allowed, allowed)
    rules = frozenset({ReadRule(resource, principal.principal_id, False, True)}) if allowed else frozenset()
    return EffectiveACL("controlled-provider-pilot", source, TenantPolicy(tenant, frozenset(), rules), (cert,))


def synchronize(maintenance, target, principal, account, reader, *, event_id, clock_us, ttl_us):
    """Full replacement for an isolated pilot tenant. Hints trigger a fresh read.
    Retry an already observed event by replaying publish with its original fence and ACL.
    """
    expected, authority = publication_predecessor(maintenance, principal.tenant)
    acl = observe_resource(target, principal, account, reader, event_id=event_id,
                           observed_us=clock_us(), ttl_us=ttl_us)
    return publish(maintenance, expected, event_id, acl, expected_authority=authority)
