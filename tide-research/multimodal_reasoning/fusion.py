"""Validate evidence, retain lineage, and select bounded representative context."""

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from adaptive_planner.contracts import Cost
from model_runtime.contracts import ImageInput
from model_runtime.validation import validate_png
from tide.issue_model import EntityId
from tide.model import SourceReference, TimeBasis, validate_identifier

from .contracts import (
    MODALITY, Artifact, Calculate, Cells, ChartLocation, Compare, Diagram, DiagramLocation, Field, Kind, Link, Media,
    Page, Path, Quantity, Relation, Request, Table, Trust,
)
from .structured import Unverifiable, bounded_number, validate_table


class Mode(StrEnum):
    CONCAT = "concat"
    RELEVANCE = "relevance"
    DEDUP = "dedup"
    COVERAGE = "coverage"
    FULL = "full"


_WORDS = re.compile(r"[\w-]+")
_STOP = frozenset("a an and are as at be by can did do does for from how i in is it of on or the to was what when where which who with".split())


def _words(text):
    return set(_WORDS.findall(text.casefold())) - _STOP


def valid_scalar(value):
    return type(value) in {str, bool, date, Quantity} or bounded_number(value)


def _positive(value):
    return type(value) is int and value > 0


def check_locator(location) -> None:
    match location:
        case Page(number, span, box):
            valid = _positive(number)
            if span is not None:
                valid &= len(span) == 2 and all(type(x) is int for x in span) and 0 <= span[0] < span[1]
            if box is not None:
                valid &= (len(box) == 4 and all(isinstance(n, Decimal) and n.is_finite() and 0 <= n <= 1 for n in box)
                          and box[0] < box[2] and box[1] < box[3])
        case Cells(sheet, row, column):
            valid = bool(sheet.strip()) and (row is None or _positive(row)) and (column is None or bool(column.strip()))
        case ChartLocation(page, element, series):
            valid = _positive(page) and bool(element.strip()) and (series is None or bool(series.strip()))
        case DiagramLocation(page, element):
            valid = _positive(page) and bool(element.strip())
        case Media(start, end, keyframe, region):
            valid = type(start) is int and type(end) is int and 0 <= start < end
            valid &= keyframe is None or (type(keyframe) is int and start <= keyframe < end)
            if region is not None:
                check_locator(region)
                valid &= isinstance(region, Page)
        case _:
            valid = False
    if not valid:
        raise Unverifiable("invalid_locator")


def normalize(item: Artifact) -> Artifact:
    """Check shapes and locators while retaining the original immutable envelope."""
    if item.version != "r5-evidence-v1" or MODALITY[item.kind] is not item.base.need.modality:
        raise Unverifiable("incompatible_evidence_contract")
    validate_identifier(item.source_instance)
    validate_identifier(item.base.evidence_id)
    validate_identifier(item.extraction_method)
    if (not isinstance(item.time_basis, TimeBasis) or not isinstance(item.trust, Trust)
            or (item.derivative is not None and not isinstance(item.derivative, SourceReference))
            or len(item.roots) > 32 or any(not isinstance(root, SourceReference) for root in item.roots)):
        raise Unverifiable("invalid_provenance")
    if item.extraction_confidence is not None and (
        not isinstance(item.extraction_confidence, Decimal) or not item.extraction_confidence.is_finite()
        or not 0 <= item.extraction_confidence <= 1
    ):
        raise Unverifiable("invalid_extraction_signal")
    check_locator(item.locator)
    data = item.payload
    if item.kind in {Kind.TEXT, Kind.AUDIO_TRANSCRIPT, Kind.VIDEO_TRANSCRIPT}:
        expected = Page if item.kind is Kind.TEXT else Media
        if not isinstance(data, str) or not data.strip() or len(data) > 32_768 or not isinstance(item.locator, expected):
            raise Unverifiable("invalid_text_or_transcript")
    elif item.kind in {Kind.IMAGE, Kind.KEYFRAME}:
        expected = Page if item.kind is Kind.IMAGE else Media
        if (not isinstance(data, ImageInput) or data.source not in {item.base.source, item.derivative}
                or not isinstance(item.locator, expected)
                or (item.kind is Kind.KEYFRAME and item.locator.keyframe_ms is None)):
            raise Unverifiable("invalid_image_reference")
        validate_png(data, 2_000_000)
    elif item.kind in {Kind.TABLE, Kind.CHART}:
        expected = Cells if item.kind is Kind.TABLE else ChartLocation
        if not isinstance(data, Table) or not isinstance(item.locator, expected):
            raise Unverifiable("invalid_structured_source")
        if isinstance(item.locator, Cells) and data.sheet != item.locator.sheet:
            raise Unverifiable("mismatched_sheet")
        validate_table(data)
    elif item.kind is Kind.DIAGRAM:
        if (not isinstance(data, Diagram) or not isinstance(item.locator, DiagramLocation)
                or len(data.nodes) > 256 or len(data.edges) > 512):
            raise Unverifiable("invalid_diagram")
        identities = {node for node, _ in data.nodes}
        tenant = item.base.authorization.principal.tenant
        if (len(identities) != len(data.nodes) or any(not isinstance(node, EntityId) or node.tenant != tenant for node in identities)
                or any(edge.start not in identities or edge.end not in identities or type(edge.explicit) is not bool for edge in data.edges)):
            raise Unverifiable("invalid_diagram_binding")
        for location in [loc for _, loc in data.nodes] + [edge.locator for edge in data.edges]:
            if not isinstance(location, DiagramLocation):
                raise Unverifiable("invalid_diagram_locator")
            check_locator(location)
        for edge in data.edges:
            validate_identifier(edge.relation)
    if context_bytes(item) > 2_000_000:
        raise Unverifiable("evidence_payload_limit")
    if len(item.observations) > 32 or any(
        not valid_scalar(obs.value) or (isinstance(obs.value, str) and len(obs.value) > 4096)
        or (isinstance(obs.field.subject, EntityId) and obs.field.subject.tenant != item.base.authorization.principal.tenant)
        for obs in item.observations
    ):
        raise Unverifiable("invalid_observation")
    return item


def context_bytes(item: Artifact) -> int:
    data = item.payload
    if isinstance(data, str):
        return len(data.encode("utf-8"))
    if isinstance(data, ImageInput):
        return len(data.png)
    if isinstance(data, Table):
        return 64 * len(data.columns) + sum(
            len(row.row_id.encode()) + 16 + sum(len(str(value).encode()) for value in row.values)
            for row in data.rows
        )
    return 96 * (len(data.nodes) + len(data.edges))


def _fingerprint(item):
    payload = item.payload
    if isinstance(payload, ImageInput):
        content = hashlib.sha256(payload.png).hexdigest()
    elif isinstance(payload, Table):
        content = (payload.sheet, payload.columns, tuple((r.row_id, r.source_row, r.values) for r in payload.rows), payload.complete)
    else:
        content = payload
    # Compare representations with the same semantics, time and trust class.
    return item.base.need, item.base.point, item.kind, item.trust, item.observations, content


def relevance(request: Request, item: Artifact, semantic_rank: int = 0) -> int:
    words = _words(item.payload) if isinstance(item.payload, str) else set()
    requested = _words(request.query.question)
    lexical = min(450, 90 * len(words & requested))
    entities = 150 if any(entity.native_id.casefold() in words for entity in request.query.entities) else 0
    binding = 0
    for claim in request.claims:
        if item.base.need not in claim.needs:
            continue
        target = claim.proposition
        key = target.field if isinstance(target, Compare) else target
        if ((isinstance(key, Field) and any(obs.field == key for obs in item.observations))
                or (isinstance(target, Calculate) and isinstance(item.payload, Table))
                or (isinstance(target, Path) and isinstance(item.payload, Diagram))
                or isinstance(item.payload, ImageInput)):
            binding = 550
    # Semantic rank is optional and ordinal. Provider-local relevance/confidence is never a factual probability.
    return min(1000, lexical + entities + binding + min(150, max(0, semantic_rank)))


def lineage_groups(items: tuple[Artifact, ...]) -> dict[tuple, tuple | None]:
    """Connected components of the original-source incidence graph."""
    parents = list(range(len(items)))
    sizes = [1] * len(items)
    first = list(parents)
    original = {}

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for index, item in enumerate(items):
        for source in item.lineage:
            # Original source identity is canonical across versions within the verified tenant.
            key = (item.base.authorization.principal.tenant, source.source_id)
            prior = original.get(key)
            if prior is None:
                original[key] = index
            else:
                left, right = find(index), find(prior)
                if left != right:
                    if sizes[left] < sizes[right]:
                        left, right = right, left
                    parents[right] = left
                    sizes[left] += sizes[right]
                    first[left] = min(first[left], first[right])
    return {item.key: items[first[find(i)]].key if item.lineage else None for i, item in enumerate(items)}


@dataclass(frozen=True)
class Fusion:
    selected: tuple[Artifact, ...]
    relevant: tuple[Artifact, ...]
    groups: dict[tuple, tuple | None]
    conflicting_needs: frozenset
    links: tuple[Link, ...]
    decisions: tuple[tuple[tuple, str], ...]
    duplicates: int


def fuse(request: Request, items: tuple[Artifact, ...], mode: Mode, ranks=None) -> Fusion:
    ordered = tuple(sorted(items, key=lambda item: item.key))
    groups = lineage_groups(ordered)
    scores = {item.key: relevance(request, item, (ranks or {}).get(item.key, 0)) for item in ordered}
    relevant = tuple(item for item in ordered if scores[item.key] > 0)
    pool = list(ordered if mode is Mode.CONCAT else relevant)
    candidates = tuple(pool)
    versions = {}
    for item in relevant:
        sources = item.sources
        for source in sources:
            key = source.source_id, item.base.point
            versions.setdefault(key, []).append((source.version, item.base.need))
    conflicting = frozenset(need for rows in versions.values() if len({version for version, _ in rows}) > 1 for _, need in rows)
    links = []
    decisions = [(item.key, "irrelevant") for item in ordered if mode is not Mode.CONCAT and scores[item.key] == 0]
    duplicates = 0
    seen = {}
    duplicate_key = {}
    represented = {}
    for item in candidates:
        fp = groups[item.key], _fingerprint(item)
        prior = seen.setdefault(fp, item.key) if fp[0] is not None else item.key
        if prior != item.key:
            duplicate_key[item.key] = prior
            links.append(Link(Relation.DUPLICATES, item.key, prior))
        if fp[0] is not None and item.observations:
            # Another representation can repeat the same assertions while still
            # providing genuinely required modality coverage.
            equivalent = fp[0], item.base.point, item.trust, item.observations
            earlier = represented.setdefault(equivalent, item.key)
            if earlier != item.key and prior == item.key:
                links.append(Link(Relation.DUPLICATES, item.key, earlier))
    chosen = []
    covered = set()
    used_groups = set()
    total_bytes = 0
    resources = Cost()
    sizes = {item.key: context_bytes(item) for item in candidates}
    required = {entry.need for entry in request.requirements if entry.required}
    while pool and len(chosen) < request.max_items:
        def rank(item):
            if mode is Mode.CONCAT:
                return 0, item.key
            group = groups[item.key]
            coverage = 700 if mode in {Mode.COVERAGE, Mode.FULL} and item.base.need in required - covered else 0
            novelty = 120 if mode is Mode.FULL and group is not None and group not in used_groups else 0
            penalty = (sizes[item.key] // 128 + item.estimate.tokens // 16 + 100 * item.estimate.inferences
                       + item.estimate.cpu_ms // 10 + item.estimate.elapsed_ms // 20) if mode is Mode.FULL else 0
            return -(scores[item.key] + coverage + novelty - penalty), item.key
        item = min(pool, key=rank)
        pool.remove(item)
        proposed = resources + item.estimate
        if item.key in duplicate_key and any(
            duplicate_key.get(selected.key, selected.key) == duplicate_key[item.key] for selected in chosen
        ):
            if mode in {Mode.DEDUP, Mode.FULL}:
                decisions.append((item.key, "redundant_lineage"))
                continue
            duplicates += 1
        if total_bytes + sizes[item.key] > request.max_context_bytes or not proposed.fits(request.query.budget.limit):
            decisions.append((item.key, "context_or_cost"))
            continue
        decisions.append((item.key, "selected"))
        chosen.append(item)
        covered.add(item.base.need)
        used_groups.add(groups[item.key])
        total_bytes += sizes[item.key]
        resources = proposed
    decisions.extend((item.key, "item_limit") for item in pool)
    return Fusion(tuple(chosen), relevant, groups, conflicting, tuple(links), tuple(decisions), duplicates)
