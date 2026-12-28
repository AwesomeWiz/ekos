from config.settings import settings
from models.user import User
from tests.test_controlled_conversation import login
from intelligence.entity_conversation import Record
from intelligence.knowledge import Item
from tide.model import Principal, AuthorizationContext


def test_v3_authenticated_snapshot(client, db, monkeypatch):
    monkeypatch.setattr(settings, "AEKOS_KNOWLEDGE_V3", True)
    user = db.query(User).filter_by(email="arnold@aekos.com").one()
    auth = AuthorizationContext(Principal(user.organization_id, user.id), 7)
    headers = login(client)
    question = "Sum values of Relay and Parser"
    def ask(text, **kw):
        return client.post("/api/chat", headers=headers, json=dict(message=text, **kw)).json()
    assert not ask(question)["sources"]
    items = tuple(Item.capture(Record(name,name,"rev","fixture","org/project","commit",name,"sample",
                              dict(value=i, unit="ms", author="writer", committer="reader")),
                               auth,"pub","grant") for name,i in [("Relay",4),("Parser",7)])
    def snapshot(principal):
        if principal != auth.principal:
            raise PermissionError
        return auth, items
    monkeypatch.setattr(client.app.state, "knowledge_snapshot", snapshot, raising=False)
    # An arbitrary callable can no longer act as a provider.
    assert not ask(question)["sources"]
    from intelligence.eligible_snapshot import FixtureProvider, Observation, manifest
    resources = frozenset(item.source for item in items)
    obs = Observation(auth, "pub", "grant", 100, True, resources,
                      tuple((r, ()) for r in resources), frozenset(i.locator for i in items),
                      "rev", item_digests=manifest(items))
    provider = FixtureProvider(obs, items, lambda p: obs if p == auth.principal else None,
                               lambda: 1, lambda: True)
    monkeypatch.setattr(client.app.state, "knowledge_snapshot", provider)
    result = ask(question)
    assert "11 ms" in result["answer"] and len(result["sources"]) == 2
    assert "grant" not in str(result)
    assert "writer" in ask("Who authored Relay?")["answer"]
    assert "reader" in ask("Who committed that?", previous_message="Who authored Relay?")["answer"]
    assert not ask("Who owned it as of January?")["sources"]
    foreign = login(client,"admin@aekos.com","admin123")
    assert not client.post("/api/chat", headers=foreign, json=dict(message=question)).json()["sources"]
    calls = []
    def withdraw(principal):
        calls.append(principal)
        return obs if len(calls) < 4 else None
    provider.authority = withdraw
    assert not ask(question)["sources"]
    monkeypatch.setattr(settings, "AEKOS_ENVIRONMENT", "production")
    assert client.post("/api/chat", headers=headers, json=dict(message=question)).status_code == 503
