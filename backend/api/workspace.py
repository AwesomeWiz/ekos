"""Request-local tools for the controlled application. No publication or grant writes."""
import asyncio
from difflib import SequenceMatcher
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
from starlette.requests import ClientDisconnect
from services.uploads import Intake, limits

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from auth.dependencies import require_admin, require_knowledge_read, require_permission
from config.settings import settings
from models.base import get_db
from schemas.chat import ChatResponse

router = APIRouter(prefix="/workspace")
slots = threading.BoundedSemaphore(settings.ATTACHMENT_CONCURRENCY)


class Lookup(BaseModel):
    query: str = Field(min_length=2, max_length=64)


def controlled():
    if not (settings.AEKOS_ENVIRONMENT == "development" and settings.AEKOS_DEMO_MODE
            and settings.AEKOS_CONTROLLED_CONVERSATION and not settings.AEKOS_KNOWLEDGE_V3):
        raise HTTPException(503, "Controlled workspace unavailable")


@router.post("/suggest")
def suggest(body: Lookup, request:Request, user=Depends(require_knowledge_read), db=Depends(get_db)):
    from intelligence.eligible_snapshot import EligibleIndex
    from intelligence.entity_conversation import normalized
    from services.controlled_conversation import controlled_catalog, WITHHELD
    if getattr(request.app.state, "local_review", False):
        from services.local_review import acquire, metadata
        snapshot = acquire(request, user)
        catalog = metadata(snapshot), {}, snapshot.observation.context, lambda *_: snapshot.current()
    else:
        controlled()
        catalog = controlled_catalog(db, user)
    if isinstance(catalog, ChatResponse):
        if catalog.answer == WITHHELD["missing"]:
            return []
        raise HTTPException(503)
    records, _, auth, policy = catalog
    current = lambda: policy(auth, frozenset(), frozenset())
    try:
        index = EligibleIndex(records, current, len(records))
        query = normalized(body.query)
        if len(query) < 2:
            return []
        ranked = {}
        for (_, alias), ids in index.postings.items():
            if query in alias:
                score = 3 if query == alias else 2 if alias.startswith(query) else 1
            else:
                score = max((SequenceMatcher(None, query, word).ratio()
                             for word in alias[:120].split() if abs(len(word)-len(query)) <= 2), default=0)
                if score < .72:
                    continue
            for key in ids:
                r = index.rows[key]
                identity = (r.source_instance, r.projection, r.resource)
                if identity not in ranked or score > ranked[identity][0]:
                    ranked[identity] = (score, r)
        rows = sorted(ranked.values(), key=lambda pair: (-pair[0], pair[1].title, pair[1].document_id))
        result = [dict(id=r.document_id, title=r.title[:160], repository=r.repository, kind=r.kind)
                  for _, r in rows[:8]]
        return result if current() else []
    except (ValueError, PermissionError, RuntimeError, KeyError):
        raise HTTPException(503) from None


@router.get("/operations")
def operations(request: Request, admin=Depends(require_admin), db=Depends(get_db)):
    db.execute(text("SELECT 1"))
    # Report only the current principal's admissible route, never a global grant count.
    # This advisory result cannot be used as an authorization token or evidence of indexing.
    from services.source_access import authorized_github_scopes

    review = getattr(request.app.state, "local_review", False)
    try:
        require_knowledge_read(require_permission("connectors", "read")(admin, db))
    except HTTPException as exc:
        if exc.status_code not in (403, 503):
            raise
        admitted = False
    else:
        admitted = True
    github, chat = "closed", "closed"
    if admitted:
        snapshot = getattr(request.app.state, "knowledge_snapshot", None)
        if review:
            github = "fixture-only"
        else:
            github = "scope-present" if authorized_github_scopes(db, admin) else "no-current-scope"
        if settings.AEKOS_KNOWLEDGE_V3:
            from intelligence.eligible_snapshot import FixtureProvider

            if isinstance(snapshot, FixtureProvider):
                chat = "v3-fixture"
            elif snapshot is None:
                chat = "v3-unbound"
            else:
                chat = "v3-provider-unverified"
        elif not review:
            chat = "controlled" if settings.AEKOS_CONTROLLED_CONVERSATION else "legacy"
    return dict(github_scope=github, chat_path=chat,
                database="reachable", backend="reachable", model=settings.LLM_MODEL,
                embeddings=settings.EMBEDDING_MODEL, environment=settings.AEKOS_ENVIRONMENT,
                pdf_package=find_spec("document_extraction") is not None,
                controlled=chat == "controlled")


@router.get("/attachment-limits")
def attachment_limits(user=Depends(require_knowledge_read)):
    return limits()


def process(payload, timeout):
    worker = Path(__file__).resolve().parents[1]/"services"/"attachment_worker.py"
    try:
        result = subprocess.run([sys.executable, str(worker)], input=json.dumps(payload).encode(),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, check=True)
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise HTTPException(408) from None
    except (ValueError, subprocess.CalledProcessError):
        raise HTTPException(422) from None


async def upload(request, user, mode):
    snapshot = None
    if mode == "chat" and getattr(request.app.state, "local_review", False):
        from services.local_review import acquire
        snapshot = acquire(request, user)
    else:
        controlled()
    if not user.organization_id or not user.status:
        raise HTTPException(403)
    if not slots.acquire(False):
        raise HTTPException(429)
    try:
        policy = limits()
        if mode == "library":
            policy["types"] = {k:v for k,v in policy["types"].items() if k in ("txt","md","pdf","csv")}
        with TemporaryDirectory(prefix="ekos-upload-") as folder:
            async with asyncio.timeout(policy["uploadSeconds"]):
                body = await Intake(folder, policy).receive(request)
            if snapshot and not snapshot.current():
                raise HTTPException(403)
            result = await run_in_threadpool(process, [user.organization_id, user.id, mode, body, policy],
                                             policy["workSeconds"])
    except (TimeoutError, ClientDisconnect):
        raise HTTPException(408) from None
    except OSError:
        raise HTTPException(503) from None
    finally:
        slots.release()
    if snapshot:
        if not snapshot.current():
            raise HTTPException(403)
        result["answer"] = "Local file inspection · " + result["answer"]
    return result


@router.post("/attachments")
async def attachments(request: Request, user=Depends(require_knowledge_read)):
    return await upload(request, user, "chat")


@router.post("/validate")
async def validate(request: Request, admin=Depends(require_admin), user=Depends(require_knowledge_read)):
    return await upload(request, admin, "library")
