import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from auth.dependencies import require_knowledge_read
from config.settings import settings
from models.base import get_db
from models.connector import Connector
from models.user import User
from models.permission import Permission
from schemas.search import SearchRequest, SearchResponse, SearchStatus
from services.knowledge_runtime import get_chroma_service
from services.semantic_search_service import SemanticSearchService
from services.source_access import authorized_github_scopes, still_authorized

router = APIRouter(prefix="/search", tags=["Semantic search"])
logger = logging.getLogger(__name__)


def knowledge_scope(db: Session, user: User, *, github_scopes=None, sources=None) -> dict | None:
    user = db.get(User, user.id)
    if (not user or not user.status or not user.organization_id
            or not db.query(Permission.id).filter_by(role_id=user.role_id,
                resource="connectors", action="read").first()):
        return None
    connectors = db.query(Connector.id, Connector.type).filter(
        Connector.organization_id == user.organization_id,
        func.lower(Connector.type).in_(["github", "jira", "confluence", "slack"])
    ).all()
    if github_scopes is None:
        github_scopes = authorized_github_scopes(db, user)
    requested = set(sources or ("github", "jira", "confluence", "slack"))
    legacy = [row for row in connectors if row.type.lower() in requested - {"github"}]
    github_scopes = tuple(scope for scope in github_scopes if "github" in requested)
    if not legacy and not github_scopes:
        return None
    alternatives = []
    for source in sorted({row.type.lower() for row in legacy}):
        alternatives.append({"$and": [{"connector_id": {"$in": sorted(row.id for row in legacy if row.type.lower() == source)}},
                                      {"source": {"$in": [source]}}]})
    if not github_scopes and len(alternatives) == 1:
        return {"$and": [{"organization_id": user.organization_id}, *alternatives[0]["$and"]]}
    for scope in github_scopes:
        alternatives.append({"$and": [
            {"source": "github"}, {"identity_schema": "github-source-v1"},
            {"connector_id": scope.identity.connector_id}, {"source_instance": scope.identity.source_instance},
            {"repository_key": scope.identity.resource("repository")}, {"projection_id": scope.projection},
            {"resource_key": {"$in": list(scope.resources)}},
        ]})
    return {"$and": [{"organization_id": user.organization_id},
                     alternatives[0] if len(alternatives) == 1 else {"$or": alternatives}]}


def search_unavailable(error: Exception):
    logger.exception("Knowledge retrieval unavailable (%s)", type(error).__name__)
    raise HTTPException(status_code=503, detail="Knowledge search is unavailable. Check the backend Chroma/model setup and try again.") from error


def retrieve_knowledge(query: str, top_k: int, db: Session, user: User, *, github_scopes=None) -> dict:
    """Shared retrieval path for search and chat, preserving the existing tenant scope."""
    if github_scopes is None:
        github_scopes = authorized_github_scopes(db, user)
    elif not still_authorized(db, user, github_scopes):
        return {"query": query, "results": [], "document_count": 0}
    sources = [name for name in ("github", "jira", "confluence", "slack")
               if re.search(rf"\b{name}\b", query, re.IGNORECASE)]
    if not sources and re.search(r"\b(contribut\w*|committers?)\b", query, re.IGNORECASE) and re.search(r"\brepository\b", query, re.IGNORECASE):
        sources = ["github"]
    scope = knowledge_scope(db, user, github_scopes=github_scopes, sources=sources)
    if scope is None:
        return {"query": query, "results": [], "document_count": 0}
    original_scope = knowledge_scope(db, user, github_scopes=github_scopes, sources=sources)
    if len(sources) == 1:
        kind = {"jira": ("issues?", "Issue"), "slack": ("users?", "User"),
                "confluence": ("pages?", "Page")}.get(sources[0])
        if kind and re.search(rf"\b{kind[0]}\b", query, re.IGNORECASE):
            scope["$and"].append({"entity_type": {"$in": [kind[1], kind[1].lower()]}})
    try:
        result = SemanticSearchService().search(query, top_k, where=scope)
        if (not still_authorized(db, user, github_scopes)
                or original_scope != knowledge_scope(db, user, github_scopes=github_scopes, sources=sources)):
            return {"query": query, "results": [], "document_count": 0}
        return result
    except Exception as error:
        search_unavailable(error)


@router.post("", response_model=SearchResponse)
def semantic_search(request: SearchRequest, http: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_knowledge_read)):
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Enter a non-empty search query.")
    if getattr(http.app.state, "local_review", False):
        from services.local_review import acquire, search
        return search(acquire(http, user), query, request.top_k)
    return retrieve_knowledge(query, request.top_k, db, user)


@router.get("/status", response_model=SearchStatus)
def search_status(http: Request, db: Session = Depends(get_db), user: User = Depends(require_knowledge_read)):
    if getattr(http.app.state, "local_review", False):
        from services.local_review import acquire, metadata
        snapshot = acquire(http, user)
        count = len(metadata(snapshot))
        snapshot.check()
        return {"collection":"controlled review", "document_count":count, "embedding_model":"lexical fixture search"}
    github_scopes = authorized_github_scopes(db, user)
    scope = knowledge_scope(db, user, github_scopes=github_scopes)
    try:
        count = get_chroma_service().count(scope) if scope is not None else 0
        if (not still_authorized(db, user, github_scopes)
                or scope != knowledge_scope(db, user, github_scopes=github_scopes)):
            count = 0
    except Exception as error:
        search_unavailable(error)
    return {"collection": "enterprise_documents", "document_count": count, "embedding_model": settings.EMBEDDING_MODEL}
