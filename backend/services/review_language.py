"""Bounded wording normalization for the controlled local V3 catalog only."""
import re
from datetime import datetime

from intelligence.entity_conversation import _parse, normalized
from intelligence.knowledge import Kind


def near(a, b):
    if abs(len(a)-len(b)) > 1 or min(len(a), len(b)) < 4:
        return False
    if len(a) < len(b):
        a, b = b, a
    i = next((j for j in range(len(b)) if a[j] != b[j]), len(b))
    if len(a) > len(b):
        return a[i+1:] == b[i:]
    return a[i+1:] == b[i+1:] or (a[i:i+2][::-1] == b[i:i+2] and a[i+2:] == b[i+2:])


class Identifier(ValueError):
    pass


class Clarification(ValueError):
    pass


def component(name, rows):
    if not re.fullmatch(r"[a-z ]{3,48}", name) or re.fullmatch("[a-f]{7,}", name):
        return name
    if name in ("that", "it", "that component", "the previous component"):
        return name
    commits = [r for r in rows if r.kind == "commit"]
    if any(name in r.aliases() or name in map(normalized, r.metadata.get("aliases", [])) for r in commits):
        return name
    term = name.replace(" ", "")
    matches = [r for r in commits if near(term, normalized(r.title).replace(" ", ""))
               or (len(term) >= 4 and normalized(r.title).startswith(term))]
    if len(matches) > 1:
        raise Clarification
    return matches[0].title if matches else name


def wording(text, rows):
    q = " ".join(text.casefold().split()).rstrip(" .?!")
    if q in ("describe the architecture", "explain the architecture", "how do these components relate",
             "summarize the available documentation", "what does this project contain", "describe the project"):
        return "describe architecture"
    if q == "tell me about controlled review / relay":
        return "describe architecture"
    if re.fullmatch(r"(?:tell me about|describe|explain) (?:the )?(?:component|service|review)", q):
        raise Clarification
    if re.search(r"[/@:_-]", q) or re.search(r"\w\.\w", q):
        raise Identifier
    if re.search(r"[/@:_#\d.-]", q):
        return re.sub(r"\bpr (?=#?\d)", "pull request ", q)
    q = re.sub(r"^who (?:authroed|authored|wrote|implemented|created|developed|built) (?:the )?(.+?) component$", r"who authored \1", q)
    q = re.sub(r"^(?:who (?:built|developed|created)|who is the author of|who was the author of) ", "who authored ", q)
    q = re.sub(r"^who (?:authroed|autored|worte) ", "who authored ", q)
    q = re.sub(r"^who (?:commited|comitted) ", "who committed ", q)
    q = re.sub(r"^whoauthored", "who authored ", q)
    q = re.sub(r"^who (?:was|is) the committer of ", "who committed ", q)
    q = re.sub(r"^(.+?) was (authored|committed) by whom$", r"who \2 \1", q)
    q = re.sub(r"^how does (.+?) work$", r"describe \1", q)
    q = re.sub(r"^tell me about ", "describe ", q)
    q = re.sub(r"^explain what (.+?) changed$", r"describe \1", q)
    q = re.sub(r"^(?:give me the )?(author|committer) and (?:timestamp|date) (?:of|for) (.+)$",
               lambda m: "who " + ("authored" if m[1]=="author" else "committed") + " " + m[2] + " and when", q)
    multi = re.fullmatch(r"who (authored|committed) (.+?) and when", q)
    if multi:
        name = component(multi[2], rows)
        return f"who {multi[1]} {name} and when was {name} {multi[1]}"
    if " and " in q:
        return q
    parsed = _parse(q)
    if parsed:
        name = parsed[0]
        start = q.index(" ", 4) + 1 if q.startswith(("who authored ", "who wrote ", "who committed ", "who implemented ")) else q.find(name, 5)
        if start >= 0:
            return q[:start] + component(name, rows) + q[start+len(name):]
    if q.startswith(("describe ", "explain ", "summarize ")):
        op, name = q.split(" ", 1)
        return op + " " + component(name, rows)
    return q


def prepare(bound, message, previous):
    bound.check()
    rows = [i.restore() for i in bound.items if i.kind == Kind.METADATA]
    question = wording(message, rows)
    prior = None
    if previous:
        try:
            prior = wording(previous, rows).split(" and when was ")[0]
        except Clarification:
            pass
        if prior and prior.startswith("describe "):
            prior = "who authored " + prior[9:]
        if question in ("describe this component", "describe this commit", "describe this service"):
            question = "describe it"
    return question, prior


def readable(text):
    def sentence(m):
        field, title, value, ref = m.groups()
        if field in ("authored at", "committed at"):
            try:
                stamp = datetime.fromisoformat(value)
                if stamp.utcoffset() is None:
                    return m[0]
                zone = "UTC" if not stamp.utcoffset() else stamp.strftime("%z")
                value = stamp.strftime("%d %B %Y at %H:%M:%S") + " " + zone
                return f"{title} was {field.split()[0]} on {value}. {ref}"
            except ValueError:
                return m[0]
        if field == "state":
            return f"{title} is {value}. {ref}"
        verb = {"author":"authored", "committer":"committed", "creator":"opened"}[field]
        return f"{value} {verb} {title}. {ref}"
    return re.sub(r"^The recorded (author|committer|creator|state|authored at|committed at) for (.+?) is (.+?)\. (\[S\d+\])$",
                  sentence, text, flags=re.M)
