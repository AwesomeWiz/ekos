"""Disposable UI smoke with random credentials and one synthetic projection."""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx

ROOT = Path(__file__).resolve().parents[3]
from playwright.sync_api import sync_playwright

def socket_on_loopback():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    return server

def run(output, executable, workflows=False):
    with tempfile.TemporaryDirectory(prefix="conversation-v2-ui-", ignore_cleanup_errors=True) as scratch:
        scratch = Path(scratch)
        frontend_socket = socket_on_loopback()
        front_port = frontend_socket.getsockname()[1]
        frontend_socket.close()
        backend_socket = socket_on_loopback()
        api_port = backend_socket.getsockname()[1]
        origin = f"http://127.0.0.1:{front_port}"
        api = f"http://127.0.0.1:{api_port}"
        os.environ.update(POSTGRES_URL=f"sqlite:///{(scratch/'fixture.db').as_posix()}",
                          CHROMA_PATH=str(scratch/"chroma"), JWT_SECRET=secrets.token_urlsafe(48),
                          AEKOS_ENVIRONMENT="development", AEKOS_DEMO_MODE="true",
                          AEKOS_CONTROLLED_CONVERSATION="true", CORS_ORIGINS=json.dumps([origin]),
                          VITE_API_BASE_URL=api, GITHUB_TOKEN="", GITHUB_CONNECTOR_ID="",
                          GITHUB_OWNER="", GITHUB_REPO="")
        sys.path.insert(0, str(ROOT/"backend"))
        if workflows:
            os.environ["AEKOS_KNOWLEDGE_V3"]="true"
        import uvicorn
        from auth.security import hash_password
        from main import app, init_db
        from models.base import SessionLocal
        from models.organization import Organization
        from models.role import Role
        from models.user import User
        from services.indexing_service import index_github_data
        from services.source_access import now_us
        from tests.source_fixtures import add_connector, enroll, publish_demo_grant, source_data

        class FixtureEmbeddings:
            def embed_many(self, texts):
                return [[1.0, 0.0] for _ in texts]

        init_db()
        password = secrets.token_urlsafe(28)
        email = "controlled-reader@example.com"
        with SessionLocal() as db:
            tenant = Organization(name="Synthetic browser tenant")
            db.add(tenant)
            db.flush()
            role = db.query(Role).filter_by(role_name="Developer").one()
            reader = User(full_name="Controlled Reader", email=email, password_hash=hash_password(password),
                          status=True, organization_id=tenant.id, role_id=role.id)
            db.add(reader)
            db.commit()
            if workflows:
                from benchmarks.task3.workflows import provider,CASES
                from benchmarks.task3.instrument import measure_requests
                from tide.model import Principal,AuthorizationContext
                auth=AuthorizationContext(Principal(tenant.id,reader.id),1)
                view=app.state.knowledge_snapshot=provider(auth)
                spans=measure_requests(app)
                timings=[]
                acquire=view.acquire
                def measured(principal):
                    start=time.perf_counter()
                    try:
                        return acquire(principal)
                    finally:
                        timings.append((time.perf_counter()-start)*1000)
                view.acquire=measured
            else:
                connector = add_connector(db, tenant.id, "fixture/relay")
                data = source_data("fixture/relay")
                data["commits"][0].update(message="Relay Scheduler", author="fictional-author", committer="fictional-committer")
                index_github_data(data, tenant.id, connector.id, embeddings=FixtureEmbeddings())
                scope = enroll(db, reader, connector, data)
                connector_id, reader_id = connector.id, reader.id
        backend = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", access_log=False, log_level="error"))
        thread = threading.Thread(target=backend.run, kwargs={"sockets":[backend_socket]}, daemon=True)
        thread.start()
        vite = subprocess.Popen(["node","node_modules/vite/bin/vite.js","--host","127.0.0.1",
                                 "--port",str(front_port),"--strictPort"], cwd=ROOT/"frontend",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(30):
                try:
                    status = httpx.get(origin + "/login", timeout=1, trust_env=False).status_code
                    if status == 200:
                        break
                except httpx.RequestError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Disposable frontend did not bind")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=str(executable)) if executable else pw.chromium.launch()
                page = browser.new_page()
                assert thread.is_alive()
                page.goto(origin+"/login", wait_until="domcontentloaded", timeout=20000)
                page.get_by_label("Email", exact=True).fill(email)
                page.get_by_label("Password", exact=True).fill(password)
                login_start=time.perf_counter()
                with page.expect_response(lambda response: response.url == api+"/api/login"
                                          and response.request.method == "POST", timeout=12000) as login:
                    page.get_by_role("button",name="Sign in",exact=True).click()
                if login.value.status != 200:
                    raise RuntimeError(f"Fixture login returned HTTP {login.value.status}")
                login_ms=(time.perf_counter()-login_start)*1000
                page.wait_for_url("**/connectors", timeout=12000)
                page.get_by_role("link",name="New chat",exact=True).click()
                def ask(question, textbox, expected, sources):
                    field = page.get_by_role("textbox",name=textbox)
                    field.fill(question)
                    start=time.perf_counter()
                    with page.expect_response(lambda response: response.url == api+"/api/chat"
                                              and response.request.method=="POST", timeout=20000) as event:
                        field.press("Enter")
                    response = event.value
                    rendered = page.locator(".answer-copy").filter(has_text=expected).last
                    rendered.wait_for()
                    assert response.status == 200 and expected in rendered.inner_text()
                    assert len(response.json()["sources"]) == sources
                    if workflows:
                        return dict(total_ms=(time.perf_counter()-start)*1000,snapshot_ms=timings[-1],spans=spans[-1],
                                    status=response.status,sources=sources,answer=rendered.inner_text())
                    return dict(status=response.status, sources=sources, answer=rendered.inner_text())
                if workflows:
                    follow="Ask a follow-up..."
                    results=[ask("Who authored Relay?", "Ask EKOS anything...", "Dana", 1),
                             ask("Who committed that?",follow,"Kay",1)]
                    for q,words,n in CASES[:4]:
                        row=ask(q,follow,words[0],n)
                        assert all(w in row["answer"] for w in words)
                        results.append(row)
                    view.clock=lambda:1001
                    results.append(ask(CASES[0][0],follow,"not found",0))
                    browser.close()
                    with output.open("x",encoding="utf8") as report:
                        json.dump(dict(login_ms=login_ms,requests=results),report,indent=2)
                    return
                first = ask("Who authored Relay Scheduler?", "Ask EKOS anything...", "fictional-author", 1)
                target = page.get_by_role("link",name="[S1]",exact=True).get_attribute("href")
                assert target == "https://github.com/fixture/relay/commit/abc123"
                second = ask("Who committed that?", "Ask a follow-up...", "fictional-committer", 1)
                with SessionLocal() as db:
                    publish_demo_grant(db, connector_id, reader_id, scope.publication, [], now_us(), complete=False)
                revoked = ask("Who authored that?", "Ask a follow-up...", "not found", 0)
                browser.close()
                with output.open("x", encoding="utf8") as report:
                    json.dump(dict(fact=first, citation=target, followup=second, revoked=revoked), report, indent=2)
        finally:
            vite.terminate()
            vite.wait(timeout=10)
            backend.should_exit=True
            thread.join(timeout=10)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--workflows",action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path")
    run(args.output, args.executable, args.workflows)
