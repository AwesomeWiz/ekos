"""Internal qualified BGE retrieval on an explicitly versioned canonical index."""

from math import isfinite, sqrt
import re

import chromadb
from chromadb.errors import NotFoundError
from sqlalchemy.exc import SQLAlchemyError

from api.search import knowledge_scope
from adaptive_planner.contracts import Batch, Capability, Cost, Estimate, Intent, Modality, Reasoning, Route
from adaptive_planner.planner import Planner, Registry
from adaptive_planner.synthetic import ScriptedStrategy
from agent_runtime.contracts import Failure, Stop, Usage
from intelligence.inference import debit_model
from intelligence.live_text import GrantBoundLane
from model_runtime.contracts import Budget, Control, EmbeddingResult, InferenceError, Operation
from model_runtime.providers.embedding import BGEAdapter
from models.user import User
from services.fresh_query_service import FreshQueryService
from services.source_access import still_authorized
from vector_db.chroma_service import ChromaService


class ProjectionUnavailable(ValueError):
    """Index or embedding execution is unavailable."""


def _vector(vector, dimensions):
    if (len(vector) != dimensions or any(type(value) not in (int, float) or not isfinite(value) for value in vector)
            or abs(sqrt(sum(value * value for value in vector)) - 1.0) > 0.001):
        raise ValueError("Incompatible normalized embedding")
    return list(vector)


class QualifiedChroma(ChromaService):
    """New collection or exact compatible metadata. Never auto-migrate old data."""

    def __init__(self, path, model):
        if (model.identity.provider != "bge" or not re.fullmatch(r"[0-9a-f]{40}", model.identity.revision)
                or Operation.EMBED not in model.operations or model.embedding_dimensions != 768):
            raise ValueError("Pinned BGE profile required")
        self.path = str(path)
        self.model = model
        self.client = chromadb.PersistentClient(path=self.path)
        metadata = {"hnsw:space": "cosine", "embedding_identity": model.identity.name,
                    "embedding_revision": model.identity.revision, "embedding_dimensions": model.embedding_dimensions,
                    "embedding_normalization": "l2", "embedding_input": "raw-document-and-query-v1",
                    "embedding_context": model.context_tokens}
        try:
            self.collection = self.client.get_collection("enterprise_documents")
        except NotFoundError:
            self.collection = self.client.create_collection("enterprise_documents", metadata=metadata)
        if self.collection.metadata != metadata:
            raise ValueError("Embedding index requires isolated reconstruction")

    def add_document(self, document_id, text, embedding, metadata):
        return super().add_document(document_id, text, _vector(embedding, self.model.embedding_dimensions), metadata)


class QualifiedEmbeddings:
    """Use the R4 BGE port for existing canonical indexing, with no silent truncation."""

    def __init__(self, adapter: BGEAdapter):
        self.adapter = adapter

    def embed_many(self, texts):
        result = self.adapter.embed_documents(tuple(texts), Control(Budget(
            input_tokens=16384, output_bytes=200000, input_bytes=64000, max_batch=32,
            timeout_ms=60_000, max_calls=1)))
        if not isinstance(result, EmbeddingResult) or result.model != self.adapter.config.identity:
            raise ValueError("Qualified embedding failed")
        return [_vector(vector, self.adapter.config.embedding_dimensions) for vector in result.vectors]

    def embed(self, text):
        return self.embed_many([text])[0]


def compatible_index(chroma: QualifiedChroma, adapter: BGEAdapter) -> bool:
    return (adapter.config.identity == chroma.model.identity
            and adapter.config.embedding_dimensions == chroma.model.embedding_dimensions
            and adapter.config.context_tokens == chroma.model.context_tokens
            and Operation.EMBED in adapter.config.operations)


def scoped_candidates(chroma: QualifiedChroma, adapter: BGEAdapter, query, db, user, scope, control, *, top_k=3):
    """Filter canonical scope before ranking, and recheck it after embedding/read."""
    if not 1 <= top_k <= 10 or not compatible_index(chroma, adapter):
        raise ProjectionUnavailable("Retrieval authority or index unavailable")
    if not still_authorized(db, user, (scope,)):
        raise ValueError("Retrieval authority or index unavailable")
    where = knowledge_scope(db, user, github_scopes=(scope,), sources=["github"])
    if where is None:
        raise ValueError("Retrieval authority unavailable")
    result = adapter.embed_query(query, control)
    if not isinstance(result, EmbeddingResult) or result.model != chroma.model.identity or len(result.vectors) != 1:
        raise ProjectionUnavailable("Qualified query embedding failed")
    control.remaining()
    if not still_authorized(db, user, (scope,)):
        raise ValueError("Retrieval authority changed")
    try:
        vector = _vector(result.vectors[0], chroma.model.embedding_dimensions)
    except ValueError as error:
        raise ProjectionUnavailable("Qualified query embedding failed") from error
    raw = chroma.search(vector, top_k=top_k, where=where)
    control.remaining()
    if not still_authorized(db, user, (scope,)):
        raise ValueError("Retrieval authority changed")
    hits = []
    expected = {**scope.identity.properties(), "projection_id": scope.projection}
    for identifier, text, metadata, distance in zip(raw["ids"][0], raw["documents"][0],
                                                    raw["metadatas"][0], raw["distances"][0], strict=True):
        if (any(metadata.get(key) != value for key, value in expected.items())
                or metadata.get("resource_key") not in scope.resources):
            raise ValueError("Candidate escaped canonical scope")
        hits.append({"document_id": identifier, "text": text, "metadata": metadata, "distance": distance})
    return tuple(hits), result.usage


class ProjectionAuthority:
    """Bind a controlled source grant to the authenticated application principal."""

    def __init__(self, db, credentials, authorization, scope):
        self.db, self.credentials, self.authorization, self.scope = db, credentials, authorization, scope
        if (authorization.principal != FreshQueryService._principal(db, credentials)
                or authorization.principal.tenant != scope.identity.tenant):
            raise ValueError("Projection principal does not match application authority")
        self.current_user()

    def current_user(self):
        principal = self.authorization.principal
        if FreshQueryService._principal(self.db, self.credentials) != principal:
            raise ValueError("Projection principal unavailable")
        try:
            current = self.db.get(User, principal.principal_id)
            if (current is None or current.organization_id != principal.tenant
                    or not still_authorized(self.db, current, (self.scope,))):
                raise ValueError("Projection authority unavailable")
        except SQLAlchemyError:
            raise ValueError("Projection authority unavailable") from None
        return current

    def allows(self, authority, resources):
        if authority != self.authorization or not resources <= set(self.scope.resources):
            return False
        try:
            self.current_user()
        except ValueError:
            return False
        return True

    def fence(self, task):
        return self.allows(task.authority, frozenset())


def matches_vector_artifact(artifact, hit):
    source, metadata = artifact.base.source, hit["metadata"]
    return (artifact.payload == hit["text"] and artifact.source_instance == metadata["source_instance"]
            and source.source_id == metadata["resource_key"] and source.resource_id == metadata["resource_key"]
            and source.version == metadata["projection_id"] and artifact.base.strategy_id == "qualified-projection")


def projection_lane(query, artifacts, required_ids, lease, *, chroma, adapter, db, credentials, scope, policy):
    """Build the R8 vector-only lane from exact, reviewed artifact bindings."""
    if (query.requires_exact or query.capabilities != frozenset({Route.VECTOR})
            or query.intent is not Intent.SEMANTIC or query.reasoning is not Reasoning.LOOKUP
            or query.point is not None or any(need.modality is not Modality.TEXT for need in query.needs)
            or not query.scope <= set(scope.resources)):
        raise ValueError("Expected one authorized semantic projection lane")
    authority = ProjectionAuthority(db, credentials, query.authorization, scope)
    catalog = {item.base.evidence_id: item for item in artifacts}
    if len(catalog) != len(artifacts) or not required_ids <= catalog.keys():
        raise ValueError("Invalid reviewed artifact catalog")

    def factory(context):
        if context.task.authority != query.authorization:
            raise Stop(Failure.DENIED)
        context.authorize(query.scope)
        remaining = lease.input_tokens - context.nested.input_tokens
        try:
            current = authority.current_user()
            hits, usage = scoped_candidates(
                chroma, adapter, query.question, db, current, scope,
                Control(Budget(input_tokens=remaining, output_bytes=32000, max_calls=1,
                               timeout_ms=max(1, context.remaining_ms())), context.cancel))
        except (ValueError, RuntimeError, InferenceError):
            raise Stop(Failure.UNAVAILABLE) from None
        context.charge_nested(debit_model(usage, Usage(inferences=1, input_tokens=remaining)))
        selected = []
        for hit in hits:
            artifact = catalog.get(hit["document_id"])
            if artifact is None:
                continue
            if not matches_vector_artifact(artifact, hit):
                raise Stop(Failure.RESPONSE)
            resources = frozenset(item.resource_id for item in artifact.sources)
            if not resources <= set(scope.resources):
                raise Stop(Failure.DENIED)
            context.authorize(resources, artifact.base.dependencies)
            selected.append(artifact.base)
        capability = Capability("qualified-projection", Route.VECTOR, frozenset({Intent.SEMANTIC}),
                                modalities=frozenset({Modality.TEXT}))
        strategy = ScriptedStrategy(capability, Estimate(Cost(5, 10), 1000), lambda *_: Batch(tuple(selected)))

        def bound_policy(context, resources, facts):
            return authority.allows(context, resources) and policy(context, resources, facts)

        return Planner(Registry((strategy,)), bound_policy)

    return GrantBoundLane(query=query, lease=lease, artifacts=tuple(artifacts), required_ids=frozenset(required_ids),
                          model_backed=True, source_fence=authority.fence, _planner_factory=factory)
