"""Start the existing FastAPI app briefly on ephemeral loopback using empty SQLite."""
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import threading
import time
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]


def main():
    assert __debug__
    from contextlib import chdir
    import uvicorn
    with tempfile.TemporaryDirectory(prefix="fi2-smoke-") as tmp, chdir(tmp):
        os.environ.update(POSTGRES_URL="sqlite:///"+(Path(tmp)/"empty.db").as_posix(),
                          AEKOS_ENVIRONMENT="development", AEKOS_DEMO_MODE="false",
                          AEKOS_KNOWLEDGE_V3="false", AEKOS_CONTROLLED_CONVERSATION="false",
                          CORS_ORIGINS='["http://127.0.0.1:5174"]', JWT_SECRET=secrets.token_hex(32))
        sys.path[:0] = [str(ROOT/"backend"), str(ROOT/"tide-research")]
        from main import app, engine
        from config.settings import settings
        from services.uploads import limits
        from document_extraction import pdf
        from sqlalchemy import inspect
        assert Path(pdf.__file__).resolve().is_relative_to(ROOT/"tide-research")
        assert "pdf" in limits()["types"]
        assert Path(engine.url.database).resolve() == Path(tmp)/"empty.db"
        assert not settings.AEKOS_DEMO_MODE and not settings.AEKOS_KNOWLEDGE_V3
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            base = "http://127.0.0.1:"+str(sock.getsockname()[1])
            server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
            worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
            worker.start()
            try:
                for _ in range(300):
                    if server.started or not worker.is_alive():
                        break
                    time.sleep(.05)
                assert server.started
                http = build_opener(ProxyHandler({}))
                with http.open(base+"/", timeout=5) as response:
                    assert json.load(response)["status"] == "online"
                origin = "http://127.0.0.1:5174"
                req = Request(base+"/api/chat", method="OPTIONS",
                              headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
                with http.open(req, timeout=5) as response:
                    assert response.headers["access-control-allow-origin"] == origin
                for path in ("workspace/operations", "workspace/attachment-limits", "graph"):
                    try:
                        http.open(base+"/api/"+path, timeout=5)
                    except HTTPError as error:
                        assert error.code in (401, 403)
                        error.close()
                    else:
                        raise AssertionError(path)
                print("loopback startup, CORS, unauthorized GET denials and extractor origin passed")
                print("disposable application tables:", ", ".join(inspect(engine).get_table_names()))
                print("private review binding present:", (ROOT/"backend/.local-workspace/review.json").is_file())
                print("local account snapshot present:", (ROOT/"backend/.local-workspace/account.db").is_file())
            finally:
                server.should_exit = True
                worker.join(15)
                engine.dispose()
                assert not worker.is_alive()


if __name__ == "__main__":
    main()
