from dataclasses import replace
from config.settings import settings
from models.user import User
from tests.test_controlled_conversation import login


def test_workflow_route(client,db,monkeypatch):
    from benchmarks.task3.workflows import CASES, provider
    from tide.model import AuthorizationContext,Principal
    user=db.query(User).filter_by(email="arnold@aekos.com").one()
    p=provider(AuthorizationContext(Principal(user.organization_id,user.id),1))
    monkeypatch.setattr(settings,"AEKOS_KNOWLEDGE_V3",True)
    monkeypatch.setattr(client.app.state,"knowledge_snapshot",p,raising=False)
    headers=login(client)
    def ask(q,who=headers):
        return client.post("/api/chat",headers=who,json={"message":q}).json()
    for q,expected,n in CASES:
        data=ask(q)
        assert len(data["sources"])==n
        assert all(word in data["answer"] for word in expected)
        assert "operators" not in data
    assert not ask(CASES[0][0],login(client,"admin@aekos.com","admin123"))["sources"]
    p.issued=replace(p.issued,publication="replacement")
    assert not ask(CASES[0][0])["sources"]
