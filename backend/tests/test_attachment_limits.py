"""Multipart admission and cleanup on the same controlled route used by chat."""
import asyncio
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from starlette.requests import ClientDisconnect
from fastapi import HTTPException

from api import workspace
from config.settings import settings
from tests.test_controlled_conversation import corpus

PATH = "/api/workspace/attachments"


def send(client, headers, *files):
    return client.post(PATH, headers=headers, data={"conversation":str(uuid4()),"question":"Relay"},
                       files=[("files",(name,data)) for name,data in files])


def test_limits_and_intake(client, corpus, monkeypatch, tmp_path):
    headers = corpus[-1]
    monkeypatch.setattr(settings, "ATTACHMENT_TEXT_MB", 1)
    monkeypatch.setattr(settings, "ATTACHMENT_TOTAL_MB", 2)
    monkeypatch.setattr(workspace, "TemporaryDirectory",
                        __import__("functools").partial(workspace.TemporaryDirectory, dir=tmp_path))
    policy = client.get("/api/workspace/attachment-limits", headers=headers).json()
    assert policy["types"]["txt"] == 1048576 and policy["count"] == 10
    assert send(client, {}, ("x.txt",b"Relay")).status_code in (401,403)
    assert send(client, headers, ("x.txt",b"X"*1048577)).status_code == 413
    assert send(client, headers, *[(str(n)+".txt", b"X") for n in range(11)]).status_code == 413
    assert send(client, headers, *[(str(n)+".txt", b"X"*800000) for n in range(3)]).status_code == 413
    assert send(client, headers, ("fake.pdf",b"%PDF-invalid")).status_code == 422
    assert send(client, headers, ("fake.png",b"not a picture")).status_code == 422
    assert send(client, headers, ("x.docx",b"PK")).status_code == 422
    assert send(client, headers, ("x.txt",b"Relay"),("y.txt",b"Relay")).status_code == 422
    actual = send(client, headers, ("report.txt",b"Relay\n"*120000),("data.csv",b"Relay,42"))
    assert actual.status_code == 200 and len(actual.json()["sources"]) == 5
    assert not list(tmp_path.glob("ekos-upload-*"))


def test_image_inspection(client, corpus, monkeypatch):
    headers = corpus[-1]
    files = []
    for fmt in ("PNG","JPEG","WEBP"):
        content = BytesIO()
        Image.new("RGB",(60,40),"green").save(content,fmt)
        files.append(("photo."+fmt.lower(),content.getvalue()))
    result = send(client,headers,*files)
    assert result.status_code == 200
    assert not result.json()["sources"] and "preview only" in result.json()["answer"]
    monkeypatch.setattr(settings,"ATTACHMENT_PIXELS",2000)
    assert send(client,headers,files[0]).status_code == 422


def test_interrupted_stream_releases_folder_and_slot(tmp_path,monkeypatch):
    class Request:
        headers = {"content-type":"multipart/form-data; boundary=stop"}
        app = type("App",(),{"state":object()})
        async def stream(self):
            yield b'--stop\r\nContent-Disposition: form-data; name="files"; filename="a.txt"\r\n\r\nRelay'
            raise ClientDisconnect()
    monkeypatch.setattr(settings,"AEKOS_CONTROLLED_CONVERSATION",True)
    monkeypatch.setattr(workspace, "TemporaryDirectory",
                        __import__("functools").partial(workspace.TemporaryDirectory, dir=tmp_path))
    user = type("TestUser",(),{"organization_id":"org","id":"principal","status":True})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(workspace.upload(Request(),user,"chat"))
    assert exc.value.status_code == 408 and not list(tmp_path.glob("ekos-upload-*"))
    assert workspace.slots.acquire(False)
    workspace.slots.release()
