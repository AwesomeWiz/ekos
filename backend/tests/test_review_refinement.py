"""Normal FastAPI login and authorization against the disposable test database."""
from types import SimpleNamespace
import pytest
import secrets
from auth.security import hash_password
from sqlalchemy.orm import sessionmaker

from config.settings import settings
from models.user import User
from services import local_review
from tests.test_controlled_conversation import login


def test_review_turns(client, db, monkeypatch):
    headers = login(client)
    profile = client.get("/api/profile", headers=headers).json()
    user = db.get(User, profile["id"])
    monkeypatch.setattr(settings, "AEKOS_KNOWLEDGE_V3", True)
    monkeypatch.setattr(local_review, "SessionLocal", sessionmaker(bind=db.bind))
    app = SimpleNamespace(state=SimpleNamespace())
    for invalid in ("", "different-organization"):
        with pytest.raises(RuntimeError):
            local_review.install(app, principal_id=user.id, organization_id=invalid)
    local_review.install(app, principal_id=user.id, organization_id=user.organization_id)
    provider = app.state.knowledge_snapshot
    monkeypatch.setattr(client.app.state, "knowledge_snapshot", provider, raising=False)
    monkeypatch.setattr(client.app.state, "local_review", True, raising=False)

    def ask(question, identity=headers, **kwargs):
        result = client.post("/api/chat", headers=identity, json=dict(message=question, **kwargs))
        assert result.status_code == 200
        return result.json()

    for term in ("Relay", "Realy", "Reelay", "Rely", "Relax", "Re lay"):
        answer = ask("Who built "+term+"?")
        assert answer["answer"] == "Dana authored Relay. [S1]"
        assert answer["sources"][0]["locator"] == "a"
    assert "Kay committed Relay" in ask("Who committed that?", previous_message="Who built Realy?")["answer"]
    for question, person, stamp in (("Who authored Relay and when?", "Dana", "09:00:00"),
                                    ("Committer and timestamp of Console", "Ira", "10:00:00")):
        text = ask(question)["answer"]
        assert person in text and stamp+" UTC" in text
    assert "Which component" in ask("Who authored Audi?")["answer"]
    for term in ("@Relay", "API-123", "1"*39+"2", "/relay", "v1.0", "unknown"):
        assert not ask("Who authored "+term)["sources"]
    assert "worker" in ask("Describe the architecture")["answer"]
    graph = client.get("/api/graph", headers=headers).json()
    assert len(graph["nodes"]) == 5
    for node in graph["nodes"]:
        question = f"Tell me about {node['label']}."
        assert ask(question, review_entity=node["id"])["sources"]
        assert not ask(question, review_entity="other")["sources"]
    password = secrets.token_urlsafe(24)
    outsider = User(full_name="Other reader", email="other-reader@example.com", role_id=user.role_id,
                    organization_id=user.organization_id, password_hash=hash_password(password))
    db.add(outsider)
    db.commit()
    other = login(client, outsider.email, password)
    assert not ask("Who authored Realy?", other)["sources"]
    assert client.get("/api/graph", headers=other).status_code == 403
    monkeypatch.setattr(provider, "clock", lambda: provider.issued.expires_us)
    assert not ask("Who authored Realy?")["sources"]
