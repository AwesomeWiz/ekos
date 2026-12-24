"""Actual authenticated route, synthetic authority only."""
from dataclasses import replace

import pytest
from config.settings import settings
from models.user import User
from tests.test_controlled_conversation import login


def test_authorized_pdf_chat(client, db, monkeypatch):
    pytest.importorskip("reportlab")
    store_type = pytest.importorskip("document_extraction").DocumentStore
    from benchmarks.task2.fixtures import issue,pdf_bytes
    from tide.model import AuthorizationContext,Principal
    user = db.query(User).filter_by(email="arnold@aekos.com").one()
    auth = AuthorizationContext(Principal(user.organization_id,user.id),1)
    monkeypatch.setattr(settings,"AEKOS_KNOWLEDGE_V3",True)
    store = store_type(":memory:")
    try:
        provider = issue(store,auth,{"metrics":pdf_bytes()})
        # The test SQLite store belongs to the setup thread. Use an immutable fixture
        # observation on the request thread and rotate it explicitly below.
        current = [provider.issued]
        provider.revision_current = lambda: current[0]==provider.issued
        provider.authority = lambda p: current[0] if p==auth.principal else None
        monkeypatch.setattr(client.app.state,"knowledge_snapshot",provider,raising=False)
        headers = login(client)
        def chat(question, identity=headers):
            response = client.post("/api/chat",headers=identity,json={"message":question})
            assert response.status_code==200
            return response.json()
        q = "Sum cost in metrics page 1 table 1"
        result = chat(q)
        assert "31.5 USD" in result["answer"] and len(result["sources"])==3
        assert all("page 1" in s["title"] and "column 2" in s["title"] for s in result["sources"])
        assert "10.50" not in str(result) and "east" not in str(result)
        assert "Relay manual" in chat("Read metrics page 1")["answer"]
        assert "Relay → Queue" in chat("Connections in metrics page 2")["answer"]
        assert not chat("Who owned service A as of 2024-01-01T00:00:00Z at epoch 2")["sources"]
        assert not chat(q,login(client,"admin@aekos.com","admin123"))["sources"]
        current[0] = replace(current[0],publication="changed")
        assert not chat(q)["sources"]
    finally:
        store.close()
