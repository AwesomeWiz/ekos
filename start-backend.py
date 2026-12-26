"""Start productization with the local account snapshot and existing store settings."""
import json
import os
from pathlib import Path
import sqlite3
import sys

from dotenv import dotenv_values
import uvicorn


def local_binding():
    path = Path(__file__).resolve().parent / "backend" / ".local-workspace" / "review.json"
    if not path.is_file():
        raise SystemExit("No approved local review binding. See docs/local-v3-review.md.")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and all(isinstance(data.get(k), str) and data[k].strip()
                                          for k in ("principal", "organization")):
            return data
    except (OSError, ValueError):
        pass
    raise SystemExit("Invalid local review configuration.")


def configure(review=False):
    workspace = Path(__file__).resolve().parent
    original = Path(local_binding().get("runtime_root", workspace)).resolve()
    database = workspace / "backend" / ".local-workspace" / "account.db"
    if not database.is_file():
        raise SystemExit("Local account snapshot is missing.")
    for path in (original / ".env", original / "backend" / ".env"):
        for key, value in dotenv_values(path).items():
            if value is not None:
                os.environ[key] = value
    chroma = Path(os.environ.get("CHROMA_PATH", "data/chroma"))
    if not chroma.is_absolute():
        chroma = original / "backend" / chroma
    os.environ.update(
        POSTGRES_URL=f"sqlite:///{database.as_posix()}",
        CHROMA_PATH=str(chroma),
        CORS_ORIGINS=json.dumps(["http://127.0.0.1:5174"]),
    )
    if review:
        from secrets import token_urlsafe
        os.environ.update(
            POSTGRES_URL=f"sqlite:///file:{database.as_posix()}?mode=ro&uri=true",
            AEKOS_ENVIRONMENT="development",
            AEKOS_DEMO_MODE="true",
            AEKOS_KNOWLEDGE_V3="true",
            AEKOS_CONTROLLED_CONVERSATION="false",
            JWT_SECRET=token_urlsafe(48),
        )
    return database


def readiness(database, probe=False):
    from config.settings import settings

    admitted = settings.AEKOS_DEMO_MODE and settings.AEKOS_ENVIRONMENT == "development"
    print(f"Knowledge admission: {'controlled' if admitted else 'closed'}", flush=True)
    print(f"V3 flag: {settings.AEKOS_KNOWLEDGE_V3}; controlled conversation flag: {settings.AEKOS_CONTROLLED_CONVERSATION}", flush=True)
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        for table in ("github_source_projections", "github_source_projection_grants"):
            count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"{table}: {count}", flush=True)
    chroma = Path(settings.CHROMA_PATH) / "chroma.sqlite3"
    try:
        with sqlite3.connect(chroma.as_uri() + "?mode=ro", uri=True) as db:
            for name, dimension in db.execute("SELECT name, dimension FROM collections"):
                print(f"Chroma collection {name}: dimension {dimension}", flush=True)
    except sqlite3.Error as error:
        print(f"Chroma catalog unavailable ({type(error).__name__})", flush=True)
    if not probe:
        return
    from neo4j import GraphDatabase
    import httpx

    try:
        with GraphDatabase.driver(settings.NEO4J_URI,
                                  auth=(settings.NEO4J_USERNAME, settings.NEO4J_PASSWORD),
                                  connection_timeout=3) as driver:
            driver.verify_connectivity()
            rows, summary, _ = driver.execute_query("RETURN 1 AS ok", routing_="r")
            print(f"Neo4j read: {rows[0]['ok'] == 1}; database: {summary.database}")
    except Exception as error:
        print(f"Neo4j probe failed ({type(error).__name__})")
    try:
        response = httpx.post(settings.OLLAMA_URL.rstrip("/") + "/api/generate",
                              json={"model": settings.LLM_MODEL, "prompt": "Reply with the word READY.",
                                    "stream": False, "options": {"num_predict": 128}}, timeout=90)
        response.raise_for_status()
        result = response.json()
        print(f"Ollama inference: done={result.get('done')}, generated={result.get('eval_count')}, answer_present={bool(result.get('response', '').strip())}")
    except Exception as error:
        print(f"Ollama probe failed ({type(error).__name__})")


def main():
    args = set(sys.argv[1:])
    if args - {"--review-v3", "--check"}:
        raise SystemExit("Supported options: --review-v3 and --check")
    review = "--review-v3" in args
    database = configure(review)
    probe = "--check" in args
    readiness(database, probe)
    from main import app
    if review:
        from services.local_review import install
        binding = local_binding()
        install(app, principal_id=binding["principal"], organization_id=binding["organization"])
    else:
        print("Trusted review snapshot: unavailable in standard mode", flush=True)
    if probe:
        return
    uvicorn.run(app, host="127.0.0.1", port=8002)


if __name__ == "__main__":
    main()
