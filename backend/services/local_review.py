"""Controlled fixture adapter for the explicit loopback review launcher."""
from time import time_ns
from uuid import uuid4

from fastapi import HTTPException

from intelligence.eligible_snapshot import FixtureProvider, Observation, manifest
from intelligence.entity_conversation import Record
from intelligence.knowledge import Item, Kind
from models.base import SessionLocal
from models.user import User
from tide.model import AuthorizationContext, Principal

LABEL = "Controlled review / Relay"


def clock():
    return time_ns() // 1000


def permits(user):
    return bool(user and user.status and user.organization_id and user.role and
                any(p.resource == "connectors" and p.action == "read" for p in user.role.permissions))


def install(app, *, principal_id, organization_id):
    from benchmarks.task3.workflows import catalog

    with SessionLocal() as db:
        from config.settings import settings
        if not (settings.AEKOS_ENVIRONMENT == "development" and settings.AEKOS_DEMO_MODE
                and settings.AEKOS_KNOWLEDGE_V3 and principal_id and organization_id):
            raise RuntimeError("Explicit controlled review configuration required")
        user = db.get(User, principal_id)
        if not permits(user) or user.organization_id != organization_id:
            raise RuntimeError("Expected an eligible review account in the approved organization")
        principal = Principal(user.organization_id, user.id)

    auth = AuthorizationContext(principal, 1)
    publication, generation = uuid4().hex, uuid4().hex
    originals = [item.restore() for item in catalog(auth)]
    additions = [
        Record("overview", "overview", "projection", "fixture", LABEL, "document",
               "Architecture overview", "In this controlled project, Console submits jobs to Relay. Relay routes each job to a worker. Console depends on Relay for dispatch and displays the returned status.", {}),
        Record("client", "client", "projection", "fixture", LABEL, "document",
               "Console guide", "Console is the client. It submits jobs to Relay and displays the returned status.", {}),
        Record("retries", "retries", "projection", "fixture", LABEL, "document",
               "Relay retry policy", "The open proposal adds retries for dispatch. This review does not establish that retries shipped.", {}),
        Record("diagnostics", "diagnostics", "projection", "fixture", LABEL, "document",
               "Console diagnostics", "The closed proposal concerns client diagnostics. Closure alone does not demonstrate deployment.", {}),
        Record("audit", "audit", "projection", "fixture", LABEL, "commit", "Audit", "Records events.", {"author":"Ira"}),
        Record("audio", "audio", "projection", "fixture", LABEL, "commit", "Audio", "Plays alerts.", {"author":"Mira"}),
        Record("p17", "p17", "projection", "fixture", LABEL, "pull_request",
               "Relay retry policy", "Adds retries for dispatch.", {"number":17,"creator":"Ira","state":"open"}),
        Record("p21", "p21", "projection", "fixture", LABEL, "pull_request",
               "Console diagnostics", "Adds client diagnostics.", {"number":21,"creator":"Noor","state":"closed"}),
    ]
    from dataclasses import replace
    rows = []
    for row in originals + additions:
        metadata = dict(row.metadata)
        if row.document_id == "c":
            row = replace(row, text="Relay routes jobs from Console to workers. It returns a dispatch status to the client.")
        if row.document_id == "a":
            metadata.update(authored_at="2026-01-01T09:00:00Z", committed_at="2026-01-01T10:00:00Z",
                            sha="1"*40, aliases=["Relly"])
        elif row.document_id == "b":
            metadata.update(author="Mira", committer="Ira", authored_at="2026-01-02T09:00:00Z",
                            committed_at="2026-01-02T10:00:00Z", sha="2"*40, aliases=["Consol"])
        elif row.document_id == "e":
            metadata.update(author="Noor", committer="Kay", authored_at="2026-01-03T09:00:00Z",
                            committed_at="2026-01-03T10:00:00Z", sha="3"*40)
        rows.append(replace(row, repository=LABEL, metadata=metadata))

    items = tuple(Item.capture(row, auth, publication, generation) for row in rows)
    resources = frozenset(item.source for item in items)
    observation = Observation(auth, publication, generation, clock()+4*3600*1_000_000, True,
                              resources, tuple((source, ()) for source in resources),
                              frozenset(item.locator for item in items), "projection",
                              item_digests=manifest(items))

    def authority(candidate):
        if candidate != principal:
            return None
        with SessionLocal() as db:
            user = db.get(User, candidate.principal_id)
            if permits(user) and user.organization_id == candidate.tenant:
                return observation
        return None

    app.state.knowledge_snapshot = FixtureProvider(observation, items, authority, clock, lambda: True)
    app.state.local_review = True
    print("V3 review snapshot ready for one eligible account. Controlled fixtures only. Four-hour window.",
          flush=True)


def active(request):
    return getattr(request.app.state, "local_review", False) is True


def acquire(request, user):
    try:
        return request.app.state.knowledge_snapshot.acquire(Principal(user.organization_id, user.id))
    except (PermissionError, AttributeError, ValueError):
        raise HTTPException(403, "Controlled review evidence unavailable") from None


def metadata(snapshot):
    return tuple(item.restore() for item in snapshot.items if item.kind == Kind.METADATA)


def graph(snapshot):
    rows = {row.document_id: row for row in metadata(snapshot)}
    kinds = {"commit": "Commit", "pull_request": "PullRequest", "issue": "Issue"}
    nodes = [{"id":"review", "label":LABEL, "type":"Repository"}]
    edges = []
    for key in ("a", "b", "p17", "p21"):
        row = rows[key]
        nodes.append(dict(id=key, label=row.title, type=kinds[row.kind], description=row.text if row.kind != "commit" else row.title))
        edges.append(dict(source=key, target="review", relationship="BELONGS_TO"))
    for row in rows.values():
        for parent in row.metadata.get("depends_on", []):
            if parent in rows and any(node["id"] == parent for node in nodes) and any(node["id"] == row.document_id for node in nodes):
                edges.append(dict(source=row.document_id,target=parent,relationship="DEPENDS_ON"))
    snapshot.check()
    return dict(nodes=nodes,edges=edges)


def search(snapshot, query, limit):
    from intelligence.entity_conversation import normalized
    terms = set(normalized(query).split())
    matches = []
    rows = metadata(snapshot)
    for row in rows:
        score = len(terms.intersection(normalized(row.title+" "+row.text).split()))
        if score:
            matches.append((score, row))
    results = [dict(document_id=row.document_id,text=row.text,distance=1/(1+score),
                    metadata=dict(title=row.title,source="controlled fixture",entity_type=row.kind))
               for score,row in sorted(matches,key=lambda pair:(-pair[0],pair[1].document_id))[:limit]]
    snapshot.check()
    return dict(query=query,results=results,document_count=len(rows))
