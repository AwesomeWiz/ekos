"""Optional read-only graph context using the existing Neo4j connection service."""

import logging
import re
from services.source_access import authorized_github_scopes

from config.settings import settings
from graph.neo4j_service import Neo4jService

logger = logging.getLogger(__name__)


def is_contributor_question(question: str) -> bool:
    return bool(re.search(r"\b(contribut\w*|committers?)\b", question, re.IGNORECASE)
                and not re.search(r"\b(jira|confluence|slack)\b", question, re.IGNORECASE))


def permitted_github_repositories(db, user, question: str):
    scopes = authorized_github_scopes(db, user)
    explicit = {match.casefold() for match in re.findall(r"(?<![\w./-])[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?![\w./-])", question)}
    if explicit:
        if len(explicit) != 1:
            return ()
        matches = tuple(scope for scope in scopes if scope.identity.alias.casefold() in explicit)
        return matches if len({s.identity.repository_id for s in matches}) == 1 else ()
    named = [scope for scope in scopes
             if re.search(rf"(?<![\w.-]){re.escape(scope.identity.alias)}(?![\w.-])",
                          question, re.IGNORECASE)]
    if not named:
        named = [scope for scope in scopes
                 if re.search(rf"(?<![\w.-]){re.escape(scope.identity.alias.split('/')[-1])}(?![\w.-])",
                              question, re.IGNORECASE)]
    if named:
        if len({(s.identity.alias.casefold(), s.identity.repository_id) for s in named}) != 1:
            return ()
        return tuple(named)
    if re.search(r"\b(?:to|in|for)\s+(?:the\s+)?[\w./-]+\s+repository\b", question, re.IGNORECASE):
        return ()
    return scopes


def retrieve_graph_context(question: str, search_results: list[dict], *, scopes=(), contributor=False) -> list[dict]:
    # Only trusted caller-provided scopes can authorize graph data. Search metadata narrows scope.
    if not contributor:
        matched = {(result["metadata"].get("projection_id"), result["metadata"].get("connector_id"))
                   for result in search_results if result["metadata"].get("source") == "github"}
        scopes = tuple(scope for scope in scopes if (scope.projection, scope.identity.connector_id) in matched)
    if not scopes:
        return []
    stop_words = {"who", "what", "which", "the", "and", "for", "are", "was", "with", "from", "repository", "contributed", "contributors", "commits"}
    terms = list(dict.fromkeys(term.lower() for term in re.findall(r"[A-Za-z0-9_-]{3,}", question)
                               if term.lower() not in stop_words))[:8]
    service = None
    try:
        # Preserve the teammate service's defaults unless backend .env explicitly overrides them.
        config = {argument: getattr(settings, field) for argument, field in (
            ("uri", "NEO4J_URI"), ("username", "NEO4J_USERNAME"), ("password", "NEO4J_PASSWORD")
        ) if field in settings.model_fields_set}
        service = Neo4jService(**config, connection_timeout=2.0)
        if contributor:
            context = service.get_github_contributors(scopes, limit=6)
        else:
            context = service.get_github_relationships(scopes, terms, limit=6)
        return context
    except Exception as error:
        logger.warning("Optional Neo4j context unavailable (%s); continuing with Chroma only", type(error).__name__)
        return []
    finally:
        if service is not None:
            try:
                service.close()
            except Exception as error:
                logger.warning("Neo4j connection cleanup failed (%s)", type(error).__name__)
