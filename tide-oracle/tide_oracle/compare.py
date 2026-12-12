"""Canonical comparison of oracle output against another result source.

Equality is canonical JSON equality, the same test the AT01 comparator applies:
key order is irrelevant, list order and JSON types (``1`` vs ``true``) are not.
When two values differ, `differences` explains where, so that a mismatch can be
reported as a semantic question instead of being "fixed" on either side.
"""

from dataclasses import dataclass

from .canonical import canonical_json


@dataclass(frozen=True, slots=True)
class Difference:
    checkpoint_id: str
    path: str
    ours: object
    theirs: object


def canonically_equal(left: object, right: object) -> bool:
    return canonical_json(left) == canonical_json(right)


def _diff(path: str, ours: object, theirs: object, out: list[tuple[str, object, object]]) -> None:
    if canonically_equal(ours, theirs):
        return
    if isinstance(ours, dict) and isinstance(theirs, dict):
        for key in sorted(set(ours) | set(theirs)):
            _diff(f"{path}.{key}", ours.get(key, "<absent>"), theirs.get(key, "<absent>"), out)
        return
    if isinstance(ours, list) and isinstance(theirs, list) and len(ours) == len(theirs):
        for index, (left, right) in enumerate(zip(ours, theirs)):
            _diff(f"{path}[{index}]", left, right, out)
        return
    out.append((path, ours, theirs))


def differences(checkpoint_id: str, ours: object, theirs: object) -> list[Difference]:
    found: list[tuple[str, object, object]] = []
    _diff("$", ours, theirs, found)
    return [Difference(checkpoint_id, path, left, right) for path, left, right in found]


def compare_documents(ours: dict[str, object], theirs: dict[str, object]) -> list[Difference]:
    """Compare two `{checkpoint_id: value}` documents. Missing ids are differences too."""
    result: list[Difference] = []
    for checkpoint_id in sorted(set(ours) | set(theirs)):
        if checkpoint_id not in ours or checkpoint_id not in theirs:
            result.append(Difference(checkpoint_id, "$", ours.get(checkpoint_id, "<absent>"),
                                     theirs.get(checkpoint_id, "<absent>")))
            continue
        result.extend(differences(checkpoint_id, ours[checkpoint_id], theirs[checkpoint_id]))
    return result
