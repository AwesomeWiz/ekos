"""Index compatibility and scope checks use real temporary Chroma, no model download."""

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from fastapi.security import HTTPAuthorizationCredentials

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tide-research"))

from adaptive_planner.contracts import AnswerKind, Budget as RetrievalBudget, Cost, Evidence, Intent, Modality, Need, Query, Reasoning, Route
from agent_runtime.contracts import Limits, Task, Usage
from intelligence.entry import Mode, Ports, Question, execute
from intelligence.inference import DraftReview
from intelligence.live_text import run_buffered_question
from model_runtime.contracts import Budget, Control, Device, GenerationResult, Metrics, ModelConfig, ModelId, Operation, Usage as ModelUsage
from model_runtime.providers.embedding import BGEAdapter
from multimodal_reasoning.contracts import Artifact, Claim, Field, Kind, Observation, Page, Request, Requirement, Trust
from models.source_projection import GitHubProjectionGrant
from models.user import User
from services.indexing_service import github_documents, index_github_data
from services.qualified_retrieval import QualifiedChroma, QualifiedEmbeddings, projection_lane, scoped_candidates
from services.source_access import now_us, withdraw_publication
from tests.source_fixtures import add_connector, enroll, source_data
from tide.model import AuthorizationContext, Principal, SnapshotPoint, SourceReference
from vector_db.chroma_service import ChromaService


MODEL = ModelConfig(ModelId("bge", "BAAI/bge-base-en-v1.5", "a"*40),
                    frozenset({Operation.EMBED}), 512, frozenset({Device.CPU}), embedding_dimensions=768)


class Embedder:
    def __init__(self):
        self.calls = 0

    def embed(self, _):
        self.calls += 1
        return [1.0] + [0.0]*767

    def embed_many(self, texts):
        return [self.embed(text) for text in texts]


def test_legacy_index_and_wrong_revision_refused_without_mutation(tmp_path):
    old = ChromaService(str(tmp_path / "old"))
    old.add_document("legacy", "fixture", [1.0, 0.0], {"source": "github"})
    with pytest.raises(ValueError, match="reconstruction"):
        QualifiedChroma(tmp_path / "old", MODEL)
    assert old.count() == 1
    fresh = QualifiedChroma(tmp_path / "qualified", MODEL)
    with pytest.raises(ValueError, match="reconstruction"):
        QualifiedChroma(tmp_path / "qualified", replace(MODEL, identity=replace(MODEL.identity, revision="b"*40)))
    for vector in ([1.0, 0.0], [0.0]*768, [float("nan")]*768):
        with pytest.raises(ValueError, match="embedding"):
            fresh.add_document("bad", "fixture", vector, {"source": "github"})
    assert fresh.count() == 0


def _credentials(client, email="arnold@aekos.com", password="password123"):
    response = client.post("/api/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=response.json()["access_token"])


def test_scope_prefilter_and_revocation_before_embedding(db, client, tmp_path):
    user = db.query(User).filter_by(email="arnold@aekos.com").one()
    connector = add_connector(db, user.organization_id)
    data = source_data()
    scope = enroll(db, user, connector, data)
    implementation = Embedder()
    adapter = BGEAdapter(MODEL, implementation, len, device=Device.CPU, observed_context=512)
    chroma = QualifiedChroma(tmp_path / "qualified", MODEL)
    embeddings = QualifiedEmbeddings(adapter)
    index_github_data(data, user.organization_id, connector.id, chroma=chroma, embeddings=embeddings)
    index_github_data(data, "foreign", "foreign", chroma=chroma, embeddings=embeddings)
    hits, _ = scoped_candidates(chroma, adapter, "fixture", db, user, scope, Control(Budget(output_bytes=32000)))
    assert len(hits) == 3
    assert all(hit["metadata"]["organization_id"] == user.organization_id for hit in hits)
    query = Query("projection", "fixture", Intent.SEMANTIC, AnswerKind.EVIDENCE,
                  AuthorizationContext(Principal(user.organization_id, user.id), 1), frozenset(scope.resources),
                  frozenset({Route.VECTOR}), RetrievalBudget(Cost(100, 1000), 1, 1),
                  needs=frozenset({Need("fixture", Modality.TEXT)}))
    ungranted = db.query(User).filter_by(email="admin@aekos.com").one()
    assert ungranted.organization_id == user.organization_id and ungranted.id != user.id
    credentials = _credentials(client)
    ungranted_credentials = _credentials(client, "admin@aekos.com", "admin123")
    calls = implementation.calls
    for principal in (Principal(ungranted.organization_id, ungranted.id), Principal("foreign", user.id)):
        mismatched = replace(query, authorization=AuthorizationContext(principal, 1))
        with pytest.raises(ValueError, match="principal"):
            projection_lane(mismatched, (), frozenset(), Usage(), chroma=chroma, adapter=adapter,
                            db=db, credentials=credentials, scope=scope, policy=lambda *_: True)
    with pytest.raises(ValueError, match="authority unavailable"):
        projection_lane(replace(query, authorization=AuthorizationContext(Principal(ungranted.organization_id, ungranted.id), 1)),
                        (), frozenset(), Usage(), chroma=chroma, adapter=adapter,
                        db=db, credentials=ungranted_credentials, scope=scope, policy=lambda *_: True)
    assert implementation.calls == calls
    for unsupported in (replace(query, needs=frozenset({Need("fixture", Modality.IMAGE)})),
                        replace(query, point=SnapshotPoint(datetime.now(timezone.utc), 1)),
                        replace(query, reasoning=Reasoning.MULTI_HOP)):
        with pytest.raises(ValueError, match="semantic projection"):
            projection_lane(unsupported, (), frozenset(), Usage(), chroma=chroma, adapter=adapter,
                            db=db, credentials=credentials, scope=scope, policy=lambda *_: True)
    incompatible = BGEAdapter(replace(MODEL, context_tokens=256), implementation, len, device=Device.CPU,
                              observed_context=512)
    with pytest.raises(ValueError, match="index unavailable"):
        scoped_candidates(chroma, incompatible, "fixture", db, user, scope, Control(Budget(output_bytes=32000)))
    grant = db.get(GitHubProjectionGrant, (connector.id, user.id))
    grant.expires_us = now_us() - 1
    db.commit()
    with pytest.raises(ValueError, match="authority unavailable"):
        projection_lane(query, (), frozenset(), Usage(), chroma=chroma, adapter=adapter,
                        db=db, credentials=credentials, scope=scope, policy=lambda *_: True)
    assert withdraw_publication(db, connector.id, scope.publication)
    calls = implementation.calls
    with pytest.raises(ValueError, match="authority"):
        scoped_candidates(chroma, adapter, "fixture", db, user, scope, Control(Budget(output_bytes=32000)))
    assert implementation.calls == calls


@pytest.mark.parametrize("revoke_at", ["before_model", "during_model", "never"])
def test_source_grant_fences_r8_draft_and_handoff(db, client, tmp_path, revoke_at):
    user = db.query(User).filter_by(email="arnold@aekos.com").one()
    credentials = _credentials(client)
    connector = add_connector(db, user.organization_id)
    data = source_data()
    data["readme"] = {"name": "README.md", "path": "README.md", "encoding": "utf-8",
                      "content": "CANARY_PRIVATE controlled service revision rev-7"}
    scope = enroll(db, user, connector, data)

    class RankEmbedder(Embedder):
        def embed(self, text):
            self.calls += 1
            return ([1.0, 0.0] if "CANARY" in text else [0.0, 1.0]) + [0.0]*766

    implementation = RankEmbedder()
    adapter = BGEAdapter(MODEL, implementation, len, device=Device.CPU, observed_context=512)
    chroma = QualifiedChroma(tmp_path / "qualified", MODEL)
    index_github_data(data, user.organization_id, connector.id, chroma=chroma, embeddings=QualifiedEmbeddings(adapter))
    reviewed = next(doc for doc in github_documents(data, user.organization_id, connector.id)
                    if doc.metadata["entity_type"] == "readme")
    auth = AuthorizationContext(Principal(user.organization_id, user.id), 1)
    resources = frozenset(scope.resources)
    need = Need("revision", Modality.TEXT)
    field = Field("synthetic-service", "revision")
    source = SourceReference(reviewed.metadata["resource_key"], scope.projection, reviewed.metadata["resource_key"])
    artifact = Artifact(Evidence(reviewed.id, need, reviewed.text, source, "readme:chunk:0", "qualified-projection", auth),
                        Kind.TEXT, Page(1), reviewed.text, source_instance=scope.identity.source_instance,
                        trust=Trust.REVIEWED, extraction_method="controlled fixture", observations=(Observation(field, "rev-7"),))
    query = Query("grant-fence", "CANARY revision?", Intent.SEMANTIC, AnswerKind.EVIDENCE, auth, resources,
                  frozenset({Route.VECTOR}), RetrievalBudget(Cost(100, 1000), 1, 1), needs=frozenset({need}))
    # Deliberately stale independent R8 policy. The canonical source grant must still be checked.
    def policy(context, keys, facts):
        return context == auth and keys <= resources and not facts

    lane = projection_lane(query, (artifact,), frozenset({reviewed.id}),
                           Usage(cpu_ms=100, retrievals=1, inferences=1, input_tokens=512,
                                 evidence_items=20, evidence_bytes=16000), chroma=chroma, adapter=adapter,
                           db=db, credentials=credentials, scope=scope, policy=policy)
    task = Task("grant-fence", "controlled-agent", auth, resources, frozenset({"read", "verify", "model"}),
                frozenset({"read", "verify", "model"}), frozenset({Modality.TEXT}),
                Limits(Usage(cpu_ms=200, retrievals=1, inferences=2, input_tokens=2300, output_tokens=64,
                             context_bytes=40000, evidence_items=30, evidence_bytes=32000), 30000), question=query.question)
    inputs = Question(Request(query, (Requirement(need, frozenset({Kind.TEXT})),),
                              (Claim("revision-answer", frozenset({need}), field),)), (lane,))
    baseline_calls = implementation.calls
    fences_after_retrieval = 0

    def stale_fence(_):
        nonlocal fences_after_retrieval
        if implementation.calls > baseline_calls:
            fences_after_retrieval += 1
        if revoke_at == "before_model" and fences_after_retrieval == 2:
            assert withdraw_publication(db, connector.id, scope.publication)
        return True

    model = ModelConfig(ModelId("ollama", "fixture-local", "a"*64), frozenset({Operation.STRUCTURED}),
                        2048, frozenset({Device.CPU}))

    class RecordingProvider:
        profile = SimpleNamespace(model=model)

        def __init__(self):
            self.calls = 0

        def generate(self, request, control):
            self.calls += 1
            assert any("CANARY_PRIVATE" in msg.text for msg in request.messages)
            if revoke_at == "during_model":
                assert withdraw_publication(db, connector.id, scope.publication)
            return GenerationResult(model.identity, '{"candidate":"rev-7"}', {"candidate": "rev-7"},
                                    ModelUsage(100, 8, 1, "provider_reported"), Metrics(1))

    provider = RecordingProvider()
    ports = Ports(policy, lambda _: 1, stale_fence)
    draft_lease = Usage(inferences=1, input_tokens=1600, output_tokens=64, context_bytes=8000)
    if revoke_at == "never":
        # The frozen generic R8 entry cannot run an application lane without its bound grant fence.
        bare = execute(task, replace(inputs, draft=DraftReview(provider, model, draft_lease, repairs=0)),
                       replace(ports, mode=Mode.LOCAL))
        assert bare.result.value is None and provider.calls == 0 and implementation.calls == baseline_calls
    outcome = run_buffered_question(task, inputs, ports, provider, draft_lease)
    assert implementation.calls > baseline_calls
    assert provider.calls == (0 if revoke_at == "before_model" else 1)
    if revoke_at == "never":
        assert outcome.result.value and any(item.value == "rev-7" for item in outcome.result.value.findings)
    else:
        assert outcome.result.value is None
