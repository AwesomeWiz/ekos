"""Projections of an authorized ``EvidenceView`` onto the two neighbouring contracts.

* ``delivery_locator``: the field values of ``tide.document_access.Locator`` (Antony's controlled delivery
  boundary). That boundary currently accepts kinds page/thumbnail/text; this adapter maps text blocks and table
  cells (as text) and refuses the rest until the kinds are extended there (coordination item, interface §8).
* ``r5_projection``: the locator, kind, payload and provenance fields of Abhishikth's R5 ``Artifact``. The
  ``Evidence`` base (need, strategy, authorization context) belongs to the retrieval layer and is not built here.

Neither adapter grants access: both take a view the store has already authorized, and production delivery still
requires the certified ACL pin and C-17 seal of ``document_access.document``.
"""

from decimal import Decimal
import hashlib

from .model import EvidenceKind, EvidenceView, derivative_bytes

DELIVERY_DPI = 144


class Unsupported(Exception):
    """The evidence kind has no representation in the target contract yet."""


def delivery_locator(view: EvidenceView, dpi: int = DELIVERY_DPI) -> tuple[dict, tuple[int, int, int, int]]:
    """``(Locator fields, (pages, width_px, height_px, length))`` for ``document_access.document``."""
    item = view.item
    if item.kind not in (EvidenceKind.TEXT_BLOCK, EvidenceKind.TABLE_CELL):
        raise Unsupported(f"document_access.Locator has no kind for {item.kind.value}")
    body = derivative_bytes(item.kind, item.content, view.blob)
    if not body:
        raise Unsupported("empty text cannot form a half-open delivery range")
    region = item.region
    width = -(-region.page_width * dpi // 7200)
    height = -(-region.page_height * dpi // 7200)
    x, y, right, bottom = region.pixels(dpi)
    fields = dict(tenant=view.document.tenant, source=view.document.source_instance, revision=view.revision_id,
                  extraction=view.extraction_id, parent=view.authorization.parent_resource,
                  parent_sha256=view.revision_sha256, derivative=view.authorization.derivative_resource,
                  derivative_sha256=hashlib.sha256(body).hexdigest(), kind="text", page=item.page,
                  coordinates="pixel-top-left", region=(x, y, min(right, width), min(bottom, height)),
                  offsets=(0, len(body)))
    return fields, (view.item.page, width, height, len(body))


def r5_projection(view: EvidenceView) -> dict:
    """R5 ``Artifact`` fields other than ``base``. Imports R5 contracts lazily (optional dependency)."""
    from multimodal_reasoning.contracts import Column, ColumnKind, Kind, Page, Row, Table, Trust
    from model_runtime.contracts import ImageInput, ImageKind
    from tide.model import SourceReference

    item = view.item
    source = SourceReference(view.document.source_instance, view.revision_id, view.authorization.parent_resource)
    derivative = SourceReference(view.document.source_instance, f"{view.revision_id}/{view.extraction_id}",
                                 view.authorization.derivative_resource)
    page = Page(item.page, None, item.region.normalized()) if item.region is not None else None
    common = dict(locator=page, source_instance=view.document.source_instance, trust=Trust.PROVISIONAL,
                  extraction_method=f"{view.extractor.name}/{view.extractor.version}", extraction_confidence=None,
                  derivative=derivative, roots=(source,), version="r5-evidence-v1")
    if item.kind in (EvidenceKind.TEXT_BLOCK, EvidenceKind.TABLE_CELL):
        return dict(common, kind=Kind.TEXT, payload=item.content["text"])
    if item.kind is EvidenceKind.TABLE:
        rows = item.content["rows"]
        if not rows:
            raise Unsupported("empty table")
        header = rows[0]
        names = [h if h else f"column_{i}" for i, h in enumerate(header)]
        if len(set(names)) != len(names):
            names = [f"column_{i}" for i in range(len(header))]
        table = Table(item.locator, tuple(Column(n, ColumnKind.TEXT) for n in names),
                      tuple(Row(f"{item.locator}/r{r}", r, tuple(v if v else None for v in row))
                            for r, row in enumerate(rows[1:], start=1)),
                      complete=all(len(r) == len(header) for r in rows))
        return dict(common, kind=Kind.TABLE, payload=table)
    if item.kind is EvidenceKind.IMAGE:
        png = _png(view)
        return dict(common, kind=Kind.IMAGE,
                    payload=ImageInput(png, ImageKind.IMAGE, derivative, item.locator))
    raise Unsupported(f"{item.kind.value} is not projected: no rendering or interpretation is performed")


def _png(view: EvidenceView) -> bytes:
    """PNG bytes for R5 ``ImageInput``. A JPEG is decoded and re-encoded (a further, declared derivative)."""
    if view.blob is None:
        raise Unsupported("image bytes were not extracted")
    if view.item.content.get("format") == "png":
        return view.blob
    import io
    from PIL import Image
    with Image.open(io.BytesIO(view.blob)) as image:
        out = io.BytesIO()
        image.convert("RGB").save(out, format="PNG", optimize=False)
        return out.getvalue()


def normalized_box(view: EvidenceView) -> tuple[Decimal, Decimal, Decimal, Decimal] | None:
    return None if view.item.region is None else view.item.region.normalized()
