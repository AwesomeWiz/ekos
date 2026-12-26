"""Disabled-by-default conversational experiment using current GitHub grants."""
from api.search import knowledge_scope
from schemas.chat import ChatResponse, ChatSource
from services.knowledge_runtime import get_chroma_service
from services.source_access import authorized_github_scopes

WITHHELD = {
    "missing": "The information was not found in the retrieved context.",
    "clarify": "Please specify the exact entity and, if needed, its repository.",
    "conflict": "The authorized records disagree on the requested value.",
    "unavailable": "The controlled evidence catalog is unavailable or exceeds its limit.",
    "temporal": "This question requires a supported typed temporal query. No certified historical result is available here.",
}


def controlled_catalog(db, user):
    # Lazy imports keep the unflagged application entry point unchanged.
    from intelligence.entity_conversation import MAX_RECORDS, Record
    from tide.model import AuthorizationContext, Principal

    scopes = authorized_github_scopes(db, user)
    scope_filter = knowledge_scope(db, user, github_scopes=scopes, sources=("github",))
    if scope_filter is None:
        return ChatResponse(answer=WITHHELD["missing"])
    if len(scopes) > 8 or sum(len(s.resources) for s in scopes) > 4096:
        return ChatResponse(answer=WITHHELD["unavailable"])
    principal = Principal(user.organization_id, user.id)
    # Correlation label for R2/R5 only. Real authority comes from the current grants.
    auth = AuthorizationContext(principal, 0)
    eligible = frozenset(key for scope in scopes for key in scope.resources)
    bindings = {(scope.identity.connector_id, scope.projection): (scope, frozenset(scope.resources))
                for scope in scopes}

    def policy(context, resources, facts):
        if context != auth or facts or not resources <= eligible:
            return False
        db.rollback()
        return authorized_github_scopes(db, user) == scopes

    try:
        if not policy(auth, frozenset(), frozenset()):
            return ChatResponse(answer=WITHHELD["missing"])
        rows = get_chroma_service().collection.get(where=scope_filter, limit=MAX_RECORDS + 1,
                                                   include=["documents", "metadatas"])
        if len(rows["ids"]) > MAX_RECORDS:
            return ChatResponse(answer=WITHHELD["unavailable"])
        records, by_id = [], {}
        for identifier, text, meta in zip(rows["ids"], rows["documents"], rows["metadatas"], strict=True):
            bound = bindings.get((meta.get("connector_id"), meta.get("projection_id")))
            if bound is None:
                return ChatResponse(answer=WITHHELD["unavailable"])
            scope, resources = bound
            if (meta.get("resource_key") not in resources
                    or any(meta.get(key) != value for key, value in scope.identity.properties().items())):
                return ChatResponse(answer=WITHHELD["unavailable"])
            fields = dict(meta)
            if meta.get("entity_type") == "commit":
                fields["sha"] = meta.get("entity_id")
            record = Record(identifier, meta["resource_key"], scope.projection, scope.identity.source_instance,
                            meta["repository"], meta["entity_type"], meta["title"], text, fields)
            records.append(record)
            by_id[identifier] = record
        return records, by_id, auth, policy
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):
        return ChatResponse(answer=WITHHELD["unavailable"])


def controlled_chat(request, db, user):
    from intelligence.entity_conversation import answer_turn

    catalog = controlled_catalog(db, user)
    if isinstance(catalog, ChatResponse):
        return catalog
    records, by_id, auth, policy = catalog
    try:
        answer = answer_turn(request.message, records, auth, policy, previous=request.previous_message, size=request.detail)
        if not policy(auth, frozenset(), frozenset()):
            return ChatResponse(answer=WITHHELD["missing"])
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):
        return ChatResponse(answer=WITHHELD["unavailable"])
    if answer.status not in {"answer", "extract"}:
        return ChatResponse(answer=WITHHELD[answer.status])
    sources = []
    for identifier in answer.documents:
        record = by_id[identifier]
        sources.append(ChatSource(title=record.title, source="github", entity_type=record.kind,
                                  author=record.metadata.get("author"), authored_at=record.metadata.get("authored_at"),
                                  committed_at=record.metadata.get("committed_at"), state=record.metadata.get("state"),
                                  repository=record.repository, url=record.metadata.get("url"), snippet=record.text[:500]))
    return ChatResponse(answer=answer.text, sources=sources, cited_evidence=True)
