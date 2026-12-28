"""Thin API adapter for the existing teammate-built GitHubConnector."""

from datetime import datetime, timezone
import logging
import uuid

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from config.settings import settings
from connectors.github.connector import GitHubConnector
from models.connector import Connector
from services.indexing_service import index_github_data
from services.indexing_service import github_documents
from knowledge.source_identity import SourceIdentity, configured_alias, repository_alias, projection_id
from knowledge.normalizers import normalize_github_data
from graph.github_ingestion import GitHubNeo4jIngestion
from graph.neo4j_service import Neo4jService
from services.source_access import begin_publication, binding_snapshot, finish_publication
from models.source_projection import GitHubProjection

logger = logging.getLogger(__name__)


def _configured_connector(connector: Connector) -> GitHubConnector:
    if connector.type.lower() != "github":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This action is available for GitHub connectors only.")
    try:
        alias = configured_alias(connector.configuration.api_url if connector.configuration else "")
    except ValueError as error:
        raise HTTPException(status_code=409, detail="Configure a GitHub HTTPS repository URL.") from error
    token = connector.configuration.encrypted_token
    if (not token and settings.GITHUB_TOKEN and settings.GITHUB_OWNER and settings.GITHUB_REPO
            and settings.AEKOS_DEMO_MODE and settings.AEKOS_ENVIRONMENT == "development"
            and settings.GITHUB_CONNECTOR_ID == connector.id):
        if alias == repository_alias(f"{settings.GITHUB_OWNER}/{settings.GITHUB_REPO}"):
            token = settings.GITHUB_TOKEN
    if not token:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Configure connector credentials or explicitly bind the demo backend credential.",
        )
    owner, repo = connector.configuration.api_url.rstrip("/").rsplit("/", 2)[-2:]
    return GitHubConnector(token, owner, repo)


def _github_failure(db: Session, connector: Connector, error: Exception, publication=None) -> None:
    db.rollback()
    current = db.get(GitHubProjection, connector.id)
    if publication is not None and (current is None or current.publication_id != publication):
        raise HTTPException(status_code=409, detail="GitHub sync was superseded.") from error
    connector.status = "error"
    query = db.query(GitHubProjection).filter_by(connector_id=connector.id)
    if publication is not None:
        query = query.filter_by(publication_id=publication)
    query.update({"ready": False, "publication_id": str(uuid.uuid4())})
    db.commit()
    if isinstance(error, httpx.HTTPStatusError):
        detail = f"GitHub returned HTTP {error.response.status_code}. Check the server token and repository access."
    elif isinstance(error, httpx.RequestError):
        detail = "GitHub could not be reached. Please try again."
    else:
        detail = "GitHub returned an unexpected response. Please try again."
    raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail) from error


def test_github_connection(db: Session, connector: Connector) -> dict:
    github = _configured_connector(connector)
    try:
        account = github.test_connection()
        account_name = account["login"]
    except Exception as error:
        _github_failure(db, connector, error)
    connector.status = "connected"
    db.commit()
    return {"status": "connected", "connector": "GitHub", "account": account_name}


def sync_github_connector(db: Session, connector: Connector) -> dict:
    binding = binding_snapshot(connector)
    connector_id, tenant = binding[:2]
    connector_name = connector.name
    github = _configured_connector(connector)
    if not connector.organization_id:
        raise HTTPException(status_code=409, detail="Organization required for source indexing.")
    configured = configured_alias(connector.configuration.api_url)
    try:
        publication, previous_native = begin_publication(db, connector, configured, expected_binding=binding)
    except Exception as error:
        db.rollback()
        raise HTTPException(status_code=503, detail="GitHub projection publication unavailable.") from error
    try:
        result = github.sync()
        repository = result["repository"]
        repository_name = repository["full_name"]
        identity = SourceIdentity.from_repository(tenant, connector_id, repository)
        if (previous_native is not None and previous_native != identity.repository_id
                or repository_alias(repository_name) != configured and previous_native != identity.repository_id):
            raise ValueError("Fetched repository differs from the configured binding")
        default_branch = repository["default_branch"]
        branch_count = len(result["branches"])
        commit_count = len(result["commits"])
        issue_count = len(result["issues"])
    except Exception as error:
        _github_failure(db, connector, error, publication)
    synced_at = datetime.now(timezone.utc)
    try:
        # Record provider success only if this sync still owns the publication.
        updated = db.query(GitHubProjection).filter_by(connector_id=connector_id,
            publication_id=publication, ready=False).update({"ready": False})
        if updated != 1:
            raise ValueError("Projection publication superseded")
        db.expire_all()
        current = db.get(Connector, connector_id)
        if not current or binding_snapshot(current) != binding:
            raise ValueError("Connector changed during publication")
        current.status = "synced"
        current.configuration.last_sync = synced_at
        db.commit()
        projection = projection_id(identity, result, connector_name)
        records = normalize_github_data(result, identity, projection)
        documents = github_documents(result, tenant, connector_id, connector_name)
        graph = Neo4jService(connection_timeout=2.0)
        try:
            graph_nodes = GitHubNeo4jIngestion(graph).ingest(result, identity, projection)
        finally:
            graph.close()
        indexing = index_github_data(result, tenant, connector_id, connector_name)
        verify_indexed_documents(documents, projection, indexing)
        resources = {doc.metadata["resource_key"] for doc in documents}
        resources.update(node.properties["resource_key"] for node in records["entities"])
        resources.update(edge.properties["resource_key"] for edge in records["relationships"])
        finish_publication(db, identity, projection, publication, configured, resources)
    except Exception as error:
        db.rollback()
        logger.warning("GitHub projection failed for connector %s (%s)", connector_id, type(error).__name__)
        indexing = {"status": "error", "documents_indexed": 0, "chroma_total": None,
                    "error": "GitHub synced, but knowledge projection was not published. Check graph/vector storage and retry Sync."}
        graph_nodes = 0
    return {
        "status": "success", "connector": "GitHub", "repository": repository_name,
        "default_branch": default_branch, "branches": branch_count,
        "commits": commit_count, "issues": issue_count, "synced_at": synced_at, "indexing": indexing,
        "graph_nodes_updated": graph_nodes,
    }


def verify_indexed_documents(documents, projection, indexing):
    """Verify the exact staged vector manifest before publishing any read scope."""
    from services.knowledge_runtime import get_chroma_service

    expected = {doc.id: doc for doc in documents}
    if (not expected or len(expected) != len(documents)
            or indexing["status"] != "indexed" or indexing["documents_indexed"] != len(expected)
            or indexing["chroma_total"] != len(expected)):
        raise ValueError("Incomplete GitHub index")
    collection = get_chroma_service().collection
    for offset in range(0, len(documents), 32):
        pending = {doc.id for doc in documents[offset:offset + 32]}
        result = collection.get(ids=sorted(pending), where={"projection_id": projection},
                                include=["documents", "metadatas"])
        for key, text, fields in zip(result["ids"], result["documents"], result["metadatas"], strict=True):
            if key not in pending or text != expected[key].text or fields != expected[key].metadata:
                raise ValueError("GitHub document mismatch")
            pending.remove(key)
        if pending:
            raise ValueError("Missing GitHub document")
