"""Development only. No provider registered by default. No demo grants."""
import json

from intelligence.eligible_snapshot import FixtureProvider
from intelligence.knowledge import Kind
from intelligence.native_turn import native_turn
from schemas.chat import ChatResponse, ChatSource
from services.controlled_conversation import WITHHELD
from intelligence.knowledge_execution import execute
from tide.model import Principal


def respond(request, user, snapshot, *, review=False):
    denied = ChatResponse(answer=WITHHELD["missing"])
    if snapshot is None or not user.status:
        return denied
    try:
        principal = Principal(user.organization_id, user.id)
        if isinstance(snapshot, FixtureProvider):
            from enterprise_workflows.knowledge import COMMAND, investigate
            bound = snapshot.acquire(principal)
            if COMMAND.fullmatch(request.message):
                result = investigate(bound,request.message,snapshot.geometry,detail=request.detail)
            else:
                message, previous = request.message, request.previous_message
                if review:
                    if entity := getattr(request, "review_entity", None):
                        from services.local_review import graph
                        node = next((n for n in graph(bound)["nodes"] if n["id"] == entity), None)
                        if not node or message != f"Tell me about {node['label']}.":
                            return denied
                        previous = None
                    from services.review_language import Clarification, Identifier, prepare, readable
                    try:
                        message, previous = prepare(bound, message, previous)
                    except Identifier:
                        bound.check()
                        return ChatResponse(answer="I could not verify that exact identifier. Try the full commit SHA or the component name.")
                    except Clarification:
                        bound.check()
                        return ChatResponse(answer="Which component do you mean? Please give its exact name.")
                try:
                    result = native_turn(bound, message, snapshot.geometry, previous=previous, detail=request.detail)
                except ValueError as error:
                    if not review:
                        raise
                    bound.check()
                    reason = {"clarify": "Please name the component and the fact you need.",
                              "missing": "I could not find enough accessible evidence for that question.",
                              "unsupported": "This review supports component descriptions, commit details and pull request questions."}
                    return ChatResponse(answer=reason.get(str(error), "I could not verify this answer from the current review evidence."))
            records = {i.locator:i for i in bound.items}
            sources = []
            for key in result.locators:
                item = records[key]
                if item.kind == Kind.METADATA:
                    row = item.restore()
                    sources.append(ChatSource(title=row.title,entity_type=row.kind,snippet=row.text[:500],
                                              repository=row.repository, locator=item.locator,
                                              author=row.metadata.get("author"), authored_at=row.metadata.get("authored_at"),
                                              committed_at=row.metadata.get("committed_at"), state=row.metadata.get("state")))
                    continue
                evidence = json.loads(item.payload)["evidence"]
                path = evidence["path"]
                title = f"{item.subject} · page {evidence['page']}"
                if item.kind == Kind.CELL:
                    title += f" · table {path[3]+1} · row {path[5]+1} · column {path[6]+1}"
                sources.append(ChatSource(title=title,entity_type=item.resource_type,
                                          snippet="Authorized reference only"))
            response = ChatResponse(answer=readable(result.text) if review and not COMMAND.fullmatch(request.message) else result.text,sources=sources,cited_evidence=True)
            bound.check()
            return response
        auth, items = snapshot(principal)
        if auth.principal != principal or not isinstance(items, tuple):
            return denied
        resources = frozenset(item.source.resource_id for item in items)

        def current(context, keys, facts):
            return (context == auth and not facts and keys <= resources
                    and snapshot(principal) == (auth, items))

        answer = execute(request.message, items, auth, current,
                         previous=request.previous_message, size=request.detail)
        if not current(auth, resources, frozenset()):
            return denied
        if answer.status not in ("answer", "extract"):
            return ChatResponse(answer=WITHHELD[answer.status])
        catalog = {item.locator:item for item in items}
        sources = []
        for identifier in answer.documents:
            row = catalog[identifier].restore()
            sources.append(ChatSource(title=row.title, entity_type=row.kind, repository=row.repository,
                                      snippet=row.text[:500], url=row.metadata.get("url")))
        response = ChatResponse(answer=answer.text, sources=sources, cited_evidence=True)
        return response if current(auth, resources, frozenset()) else denied
    except PermissionError:
        if review and isinstance(snapshot, FixtureProvider):
            if snapshot.clock() >= snapshot.issued.expires_us:
                return ChatResponse(answer="The controlled review has expired. Contact the review owner.")
            return ChatResponse(answer="Review access is unavailable for this session.")
        return denied
    except (AttributeError, KeyError, IndexError, OverflowError, TypeError, ValueError, RuntimeError, OSError):
        return denied
