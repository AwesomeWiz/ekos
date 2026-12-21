"""Typed document evidence interface, ``document-evidence-v1`` (spec: docs/document-evidence-interface-v1.md).

Identities, all deterministic and immutable:

* ``DocumentRef``: tenant, source instance, source-native document id, and optionally the canonical
  resource key of Abhishikth's source identity schema. ``parent_resource`` is the ACL resource of the
  document; every derivative's resource is ``<parent_resource>#<locator>``.
* Revision id: ``rev-<32 hex>``, digest of the document identity, the revision sequence and the SHA-256
  of the original bytes. The bytes are kept unchanged; a new upload of different bytes is a new revision.
* Extraction id: ``ext-<32 hex>``, digest of the revision id and the extractor identity. Re-running the
  same extractor on the same revision gives the same id and the same items (idempotent).
* Evidence locator: ``loc-<32 hex>``, digest of the extraction id, the evidence kind and its structural
  path (page, then table/row/column or block/image/drawing ordinal). It does not depend on coordinates,
  so it is stable for a revision and extractor; it changes with either.

Coordinates are PDF points (1/72 inch) with the origin at the top-left of the page, stored as integer
centipoints so that serialization is exact. Extracted images are bytes and pixel facts only: nothing here
interprets what an image or a drawing region depicts.
"""

from dataclasses import asdict, dataclass, field
from decimal import Decimal
from enum import StrEnum
import hashlib
import json
from urllib.parse import quote

from tide.model import validate_identifier

INTERFACE_VERSION = "document-evidence-v1"
COORDINATES = "pdf-points-top-left"


class EvidenceKind(StrEnum):
    PAGE = "page"
    TEXT_BLOCK = "text_block"
    TABLE = "table"
    TABLE_CELL = "table_cell"
    IMAGE = "image"
    DRAWING_REGION = "drawing_region"   # vector-graphics region; geometric only, never interpreted


class DocumentState(StrEnum):
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"


class RevisionState(StrEnum):
    CURRENT = "current"
    SUPERSEDED = "superseded"
    WITHDRAWN = "withdrawn"


class ExtractionStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"     # some pages or items failed; every failure is listed
    FAILED = "failed"       # nothing extracted; the original bytes are still preserved


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode("ascii")).hexdigest()


def _component(value: str) -> str:
    validate_identifier(value)
    return quote(value, safe="")


@dataclass(frozen=True, slots=True)
class DocumentRef:
    tenant: str
    source_instance: str
    document_id: str
    canonical_key: str | None = None   # e.g. a github-source-v1 ``...:document:<native>`` key, when one exists

    def __post_init__(self):
        for value in (self.tenant, self.source_instance, self.document_id):
            validate_identifier(value)
        if self.canonical_key is not None:
            validate_identifier(self.canonical_key)

    @property
    def parent_resource(self) -> str:
        return f"document:{_component(self.source_instance)}:{_component(self.document_id)}"

    def revision_id(self, sequence: int, sha256: str) -> str:
        return "rev-" + digest([INTERFACE_VERSION, self.tenant, self.source_instance, self.document_id,
                                sequence, sha256])[:32]


@dataclass(frozen=True, slots=True)
class ExtractorIdentity:
    name: str
    version: str
    libraries: tuple[tuple[str, str], ...]
    settings: tuple[tuple[str, str], ...]

    @property
    def digest(self) -> str:
        return digest([self.name, self.version, [list(p) for p in self.libraries], [list(p) for p in self.settings]])

    def to_json(self) -> dict:
        return {"name": self.name, "version": self.version, "libraries": dict(self.libraries),
                "settings": dict(self.settings), "digest": self.digest}


def extraction_id(revision_id: str, extractor: ExtractorIdentity) -> str:
    return "ext-" + digest([INTERFACE_VERSION, revision_id, extractor.digest])[:32]


def locator_id(extraction: str, kind: EvidenceKind, path: tuple) -> str:
    return "loc-" + digest([INTERFACE_VERSION, extraction, kind.value, list(path)])[:32]


@dataclass(frozen=True, slots=True)
class Region:
    """Box on one page, integer centipoints, origin top-left; ``page_width``/``page_height`` likewise."""

    page: int
    x0: int
    top: int
    x1: int
    bottom: int
    page_width: int
    page_height: int

    def __post_init__(self):
        if not (self.page >= 1 and 0 <= self.x0 <= self.x1 <= self.page_width
                and 0 <= self.top <= self.bottom <= self.page_height):
            raise ValueError("A region must lie on its page.")

    def normalized(self) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        """left, top, right, bottom in [0, 1], six decimals (R5 ``Page.box``)."""
        q = Decimal("0.000001")
        w, h = Decimal(self.page_width), Decimal(self.page_height)
        return tuple((Decimal(v) / d).quantize(q) for v, d in
                     ((self.x0, w), (self.top, h), (self.x1, w), (self.bottom, h)))

    def pixels(self, dpi: int) -> tuple[int, int, int, int]:
        """Enclosing pixel box at ``dpi`` (x, y, right, bottom), for pixel-top-left delivery locators."""
        scale = Decimal(dpi) / Decimal(7200)
        lo = lambda v: int((Decimal(v) * scale).to_integral_value(rounding="ROUND_FLOOR"))   # noqa: E731
        hi = lambda v: int((Decimal(v) * scale).to_integral_value(rounding="ROUND_CEILING"))  # noqa: E731
        return lo(self.x0), lo(self.top), max(hi(self.x1), lo(self.x0) + 1), max(hi(self.bottom), lo(self.top) + 1)

    def to_json(self) -> dict:
        return {"coordinates": COORDINATES, "unit": "centipoint", **asdict(self)}


@dataclass(frozen=True, slots=True)
class ContentFailure:
    page: int | None
    code: str      # unreadable | encrypted | too_large | page_limit | page_error | image_unsupported | image_too_large | item_limit
    detail: str


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    """One extracted evidence unit. ``content`` is JSON-safe; image bytes live in the blob ``blob_sha256``."""

    locator: str
    kind: EvidenceKind
    page: int | None
    path: tuple
    parent: str | None            # structural parent locator (page for blocks, tables, images; table for cells)
    region: Region | None
    content: dict = field(repr=False)
    derivative_sha256: str        # SHA-256 of derivative_bytes(kind, content, blob)
    blob_sha256: str | None = None

    def to_json(self) -> dict:
        return {"locator": self.locator, "kind": self.kind.value, "page": self.page, "path": list(self.path),
                "parent": self.parent, "region": None if self.region is None else self.region.to_json(),
                "content": self.content, "derivative_sha256": self.derivative_sha256,
                "blob_sha256": self.blob_sha256}


def derivative_bytes(kind: EvidenceKind, content: dict, blob: bytes | None) -> bytes:
    """The deliverable representation whose SHA-256 is ``derivative_sha256``: an image's bytes, a text
    block's or cell's UTF-8 text, otherwise the canonical JSON of the content."""
    if blob is not None:
        return blob
    if kind is EvidenceKind.TEXT_BLOCK:
        return content["text"].encode("utf-8")
    if kind is EvidenceKind.TABLE_CELL:
        return content["text"].encode("utf-8")
    return canonical({"kind": kind.value, "content": content}).encode("ascii")


@dataclass(frozen=True, slots=True)
class AuthorizationBinding:
    """What an authorizer must allow, per read: the parent document AND the derivative (deny by default)."""

    tenant: str
    source_instance: str
    parent_resource: str
    derivative_resource: str


@dataclass(frozen=True, slots=True)
class EvidenceView:
    """An authorized read of one item: the complete ``document-evidence-v1`` record."""

    interface_version: str
    document: DocumentRef
    revision_id: str
    revision_sha256: str
    revision_sequence: int
    revision_state: RevisionState
    extraction_id: str
    extractor: ExtractorIdentity
    extraction_status: ExtractionStatus
    item: EvidenceItem
    authorization: AuthorizationBinding
    projection_version: str        # the interface version the record is projected in
    blob: bytes | None = field(default=None, repr=False)

    def to_json(self) -> dict:
        return {"interface_version": self.interface_version,
                "document": {"tenant": self.document.tenant, "source_instance": self.document.source_instance,
                             "document_id": self.document.document_id, "canonical_key": self.document.canonical_key,
                             "parent_resource": self.document.parent_resource},
                "revision": {"revision_id": self.revision_id, "sha256": self.revision_sha256,
                             "sequence": self.revision_sequence, "state": self.revision_state.value},
                "extraction": {"extraction_id": self.extraction_id, "status": self.extraction_status.value,
                               "extractor": self.extractor.to_json()},
                "evidence": self.item.to_json(),
                "authorization": asdict(self.authorization),
                "projection_version": self.projection_version,
                "lifecycle": {"document": DocumentState.ACTIVE.value, "revision": self.revision_state.value}}
