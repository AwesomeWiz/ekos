"""Controlled natural-language binding against a complete, eligible record slice."""
from dataclasses import dataclass, field
import re
import unicodedata

from adaptive_planner.contracts import AnswerKind, Batch, Budget, Capability, Cost, Estimate, Evidence, Intent, Modality, Need, Query, Route
from adaptive_planner.planner import Registry
from adaptive_planner.synthetic import ScriptedStrategy
from intelligence.conversation import execute_turn
from multimodal_reasoning.contracts import Artifact, Claim, Field, Kind, Observation, Page, Request, Requirement, Status, Trust
from tide.model import SourceReference


FIELDS = (
    (r"who (?:authored|wrote|implemented)\s+(.+)", "commit", "author"),
    (r"who committed\s+(.+)", "commit", "committer"),
    (r"when was (.+) authored", "commit", "authored_at"),
    (r"when was (.+) committed", "commit", "committed_at"),
    (r"(?:what is the (?:full )?sha of|which commit introduced)\s+(.+)", "commit", "sha"),
    (r"what is the state of pull request\s*#?(\d+)", "pull_request", "state"),
    (r"who (?:created|opened) pull request\s*#?(\d+)", "pull_request", "creator"),
)
TEMPORAL = re.compile(r"\b(?:as of|historical|at epoch|then known|after that event|on \d{4}-\d\d-\d\d)\b", re.I)
REFERENCE = {"that", "it", "that component", "the previous component"}
MAX_RECORDS = 256


def normalized(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


@dataclass(frozen=True, slots=True)
class Record:
    document_id: str
    resource: str
    projection: str
    source_instance: str
    repository: str
    kind: str
    title: str
    text: str = field(repr=False)
    metadata: dict = field(repr=False)

    def aliases(self):
        title = normalized(self.title)
        tokens = title.split()
        aliases = {title}
        if len(tokens) > 1:
            aliases.add("".join(token[0] for token in tokens))
        if self.kind == "commit" and self.metadata.get("sha"):
            aliases.add(normalized(self.metadata["sha"]))
        if self.kind == "pull_request" and type(self.metadata.get("number")) is int:
            aliases.add(str(self.metadata["number"]))
        return aliases - {""}


@dataclass(frozen=True, slots=True)
class Answer:
    status: str
    text: str = ""
    documents: tuple[str, ...] = ()
    routes: tuple[str, ...] = ()
    candidates: int = 0


def _parse(text):
    for pattern, kind, attribute in FIELDS:
        match = re.fullmatch(pattern, text.strip().rstrip(" ?.!"), flags=re.I)
        if match:
            return match[1], kind, attribute
    return None


def _resolve(records, subject, kind=None):
    name, separator, repository = subject.rpartition(" in ")
    matches = []
    for record in records:
        if kind and record.kind != kind:
            continue
        if separator and normalized(repository) != normalized(record.repository):
            continue
        if normalized(name if separator else subject) in record.aliases():
            matches.append(record)
    return matches


def _entity_keys(records):
    return {(r.source_instance, r.projection, r.resource) for r in records}


def _fact(records, binding, previous, auth, policy):
    subject, kind, attribute = binding
    if normalized(subject) in REFERENCE:
        antecedent = _parse(previous or "")
        if antecedent is None:
            return Answer("clarify")
        subject = antecedent[0]
    matches = _resolve(records, subject, kind)
    return verify_field(matches, attribute, auth, policy)


def verify_field(matches, attribute, auth, policy):
    keys = _entity_keys(matches)
    if len(keys) > 1:
        return Answer("clarify", routes=("entity",), candidates=len(keys))
    if not keys:
        return Answer("missing", routes=("entity",))
    values = {r.metadata.get(attribute) for r in matches if isinstance(r.metadata.get(attribute), (str, int))
              and r.metadata.get(attribute) != ""}
    if len(values) > 1:
        return Answer("conflict", routes=("entity",), candidates=len(keys))
    if not values:
        return Answer("missing", routes=("entity",), candidates=len(keys))
    record = next(r for r in matches if r.metadata.get(attribute) in values)
    value = next(iter(values))
    need = Need("metadata", Modality.TEXT)
    proposition = Field(normalized(record.title), attribute)
    source = SourceReference(record.source_instance, record.projection, record.resource)
    base = Evidence(record.document_id, need, str(value), source, record.document_id, "metadata", auth)
    artifact = Artifact(base, Kind.TEXT, Page(1), str(value), record.source_instance, Trust.NATIVE,
                        "provider metadata", observations=(Observation(proposition, value),))
    query = Query("metadata", "Resolve the matched provider metadata field", Intent.LOOKUP, AnswerKind.EVIDENCE,
                  auth, frozenset({record.resource}), frozenset({Route.LEXICAL}), Budget(Cost(50, 300, 0, 0), 1, 1),
                  needs=frozenset({need}))
    request = Request(query, (Requirement(need, frozenset({Kind.TEXT})),),
                      (Claim("metadata", frozenset({need}), proposition),))
    registry = Registry((ScriptedStrategy(Capability("metadata", Route.LEXICAL, frozenset({Intent.LOOKUP}),
                frozenset({Modality.TEXT})), Estimate(Cost(1, 1), 900), lambda *_: Batch((base,))),))
    turn = execute_turn(request, registry, lambda _: (artifact,), policy)
    if turn.response.status is not Status.SUPPORTED:
        return Answer("missing", routes=("entity", "R2", "R5"), candidates=1)
    finding, = turn.response.findings
    return Answer("answer", f"The recorded {attribute.replace('_', ' ')} for {' '.join(record.title.split())} is {' '.join(str(finding.value).split())}.",
                  (record.document_id,), ("entity", "R2", "R5"), 1)


def lexical_order(question, records):
    """Bounded lexical rank for already eligible records."""
    terms = set(normalized(question).split())
    return sorted(records, key=lambda r: (-len(terms & set(normalized(r.title + " " + r.text).split())), r.document_id))


def _extract(records, question, previous, size):
    match = re.fullmatch(r"(?:explain|summarize|describe)\s+(.+?)(?:\s+in more detail)?", question.rstrip(" ?.!"), re.I)
    if match is None:
        return Answer("missing")
    subject = re.sub(r" and its design$", "", match[1], flags=re.I)
    if normalized(subject) in REFERENCE:
        prior = _parse(previous or "")
        if prior is None:
            return Answer("clarify")
        subject = prior[0]
    anchors = _resolve(records, subject, "commit")
    if len(_entity_keys(anchors)) > 1:
        return Answer("clarify", routes=("entity",))
    # Only exact title prefixes reached by the requested subject. A matching
    # source-instance anchor constrains related documents when available.
    prefix = normalized(subject).split()
    boundary = {(r.source_instance, r.projection) for r in anchors}
    candidates = [r for r in records if r.kind in {"document", "readme"}
                  and prefix and normalized(r.title).split()[:len(prefix)] == prefix
                  and (not boundary or (r.source_instance, r.projection) in boundary)]
    if len({(r.source_instance, r.projection) for r in candidates}) > 1:
        return Answer("clarify", routes=("entity", "lexical"))
    chosen = []
    seen = set()
    budget = {"concise": 300, "standard": 600, "detailed": 1200}[size]
    for record in lexical_order(question, candidates):
        if record.resource in seen:
            continue
        seen.add(record.resource)
        excerpt = " ".join(record.text.split())[:min(400, budget)]
        if not excerpt:
            continue
        chosen.append((record, excerpt))
        budget -= len(excerpt)
        if not budget or len(chosen) >= {"concise": 1, "standard": 2, "detailed": 4}[size]:
            break
    if not chosen:
        return Answer("missing", routes=("entity", "lexical"))
    text = "Documentation excerpts\n\n" + "\n\n".join(
        f'[S{i}] “{excerpt}”' for i, (_, excerpt) in enumerate(chosen, 1))
    return Answer("extract", text, tuple(r.document_id for r, _ in chosen), ("entity", "lexical", "extract"), len(candidates))


def answer_turn(question, records, auth, policy, *, previous=None, size="standard"):
    """Question and previous user text are hints; scope is never derived from them."""
    if TEMPORAL.search(question):
        return Answer("temporal")
    if len(records) > MAX_RECORDS:
        return Answer("unavailable")
    if not records:
        return Answer("missing")
    scopes = frozenset(r.resource for r in records)
    if policy(auth, scopes, frozenset()) is not True:
        return Answer("missing")
    clauses = re.split(r"\s+(?:and|;)\s+(?=who |what |when |which )", question, flags=re.I)
    bindings = [_parse(clause) for clause in clauses]
    if len(bindings) > 3:
        return Answer("clarify")
    if all(bindings):
        facts = [_fact(records, binding, previous, auth, policy) for binding in bindings]
        if any(a.status != "answer" for a in facts):
            result = next(a for a in facts if a.status != "answer")
        else:
            documents = tuple(dict.fromkeys(doc for fact in facts for doc in fact.documents))
            text = "\n\n".join(f"{a.text} [S{documents.index(a.documents[0]) + 1}]" for a in facts)
            result = Answer("answer", text, documents, tuple(dict.fromkeys(r for a in facts for r in a.routes)),
                            sum(a.candidates for a in facts))
    else:
        result = _extract(records, question, previous, size)
    return result if policy(auth, scopes, frozenset()) is True else Answer("missing")
