"""Disposable synthetic controls, using the normal auth dependency."""
import base64
from uuid import uuid4

import pytest
from config.settings import settings
from tests.test_controlled_conversation import corpus, login
from tests.source_fixtures import enroll, publish_demo_grant
from services.source_access import now_us


def test_mentions_follow_grants(corpus, db, client):
    reader, connector, data, headers = corpus
    def lookup():
        return client.post("/api/workspace/suggest", json={"query":"Relly"}, headers=headers).json()
    assert lookup() == []
    scope = enroll(db, reader, connector, data)
    assert any(r["title"]=="Packet Relay" for r in lookup())
    publish_demo_grant(db, connector.id, reader.id, scope.publication, [], now_us(), complete=False)
    assert lookup() == []


def payload(name, data):
    return dict(question="Relay", conversation=str(uuid4()),
                files=[dict(name=name, data=base64.b64encode(data).decode())])


def test_private_controls(corpus, client, monkeypatch):
    headers = corpus[-1]
    path = "/api/workspace/attachments"
    good = payload("demo.csv", b"Project,Units\nRelay,42")
    assert client.post(path,json=good).status_code in (401,403)
    assert client.get("/api/workspace/operations",headers=headers).status_code == 403
    assert client.post("/api/workspace/validate",json=good,headers=headers).status_code == 403
    result = client.post(path,json=good,headers=headers).json()
    assert result["sources"][0]["snippet"] == "Relay | 42"
    assert result["sources"][0]["locator"] == "row-2"
    for body in [dict(good,files=good["files"]*2),payload("../x.txt",b"abc"),payload("x.png",b"abc"),
                 payload("broken.pdf",b"%PDF-bad"),payload("large.txt",b"a"*524289),
                 dict(good,files=[],revision=result["inventory"][0]["revision"],conversation=str(uuid4()))]:
        assert client.post(path,json=body,headers=headers).status_code==422
    monkeypatch.setattr(settings,"AEKOS_DEMO_MODE",False)
    assert client.post(path,json=good,headers=headers).status_code==503


def test_pdf_locations(corpus,client):
    pytest.importorskip("document_extraction")
    pytest.importorskip("reportlab")
    from benchmarks.task2.fixtures import pdf_bytes
    result = client.post("/api/workspace/attachments",json=payload("manual.pdf",pdf_bytes()),headers=corpus[-1])
    assert result.status_code==200
    assert "page 1" in result.json()["sources"][0]["title"]
