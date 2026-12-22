"""Physical diagram geometry, ``document-geometry-v1`` (spec: docs/document-geometry-interface-v1.md).

An additive, separately versioned extension of ``document-evidence-v1``. The v1 extractor (``pdf.extract``),
its extractor identity, its evidence kinds and its locators are unchanged; this module is a second extractor
over the same immutable revision bytes that keeps each vector primitive instead of only merged regions.

What is kept, per primitive: the ordered path segments as the PDF library reports them (``m``, ``l``, ``c``,
``v``, ``y``, ``h``, including Bezier control points), the bounding box, stroke and fill flags, the fill rule,
line width, stroke and fill colour components (and pattern names), the dash pattern, the library's
classification (line, rect, curve), content-stream order, enclosing form XObjects, and the v1 drawing region or
table the primitive falls in. Per page: rotation, displayed size, the raw MediaBox, the affine map from PDF user
space to page coordinates, an operator census, and the operators whose effect is not represented.

What is not done, by design: no semantic relationship inference, no connector/arrow/label interpretation, no
arrow direction, no text-to-shape linking, no OCR or vision. Group membership is the v1 proximity clustering,
a geometric fact only. Coordinates are page coordinates (PDF points, origin top-left of the displayed page,
after /Rotate) in integer centipoints; quantization is declared, not silent, and nothing is clamped.

Identity: ``gex-`` extraction id = digest of the interface, the v1 revision id and this extractor's identity;
``prm-`` primitive id = digest of the extraction id, page and content-stream ordinal; ``gtx-`` text id likewise
with the text ordinal. All are structural, independent of coordinates, deterministic for a revision and
extractor, and change with either. No document identity is defined here: the revision id is v1's.
"""

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
import hashlib
import io
import math
import re

from .model import ContentFailure, EvidenceKind, ExtractionStatus, ExtractorIdentity, digest, locator_id
from .pdf import DRAWING_GAP, TABLE_MARGIN, Limits, _clusters, _inside, _version

GEOMETRY_INTERFACE = "document-geometry-v1"
GEOMETRY_EXTRACTOR = "aekos-pdf-geometry"
GEOMETRY_VERSION = "1.1.0"   # 1.1.0: crop box, visible area, marked content, derived tight bounds
PAGE_COORDINATES = "pdf-points-top-left-displayed"
QUANTIZATION = "centipoint-round-half-even"
_REVISION = re.compile(r"rev-[0-9a-f]{32}")

# Operators whose effect this extractor does not represent as geometry (reported per page, with counts).
UNREPRESENTED = {
    "sh": "shading painted directly; no geometry emitted",
    "W": "clipping path not applied; primitives may extend beyond the visible area",
    "W*": "clipping path not applied; primitives may extend beyond the visible area",
    "Do": "external object; form content is flattened with only the form name as provenance, images are not primitives",
    "BI": "inline image; not a geometric primitive",
    "d0": "Type 3 glyph procedure; glyph geometry not emitted as primitives",
    "d1": "Type 3 glyph procedure; glyph geometry not emitted as primitives",
    "gs": "extended graphics state; transparency and blend modes ignored, line style keys may be partly applied",
    "cs": "colour space selected; colour components kept without their colour space",
    "CS": "colour space selected; colour components kept without their colour space",
    "Tr": "text rendering mode (clip or invisible text) not reflected",
    "BDC": "marked content (optional content / layers) not evaluated; hidden geometry may be reported",
    "BMC": "marked content (optional content / layers) not evaluated; hidden geometry may be reported",
}


def geometry_identity(limits: Limits = Limits()) -> ExtractorIdentity:
    return ExtractorIdentity(
        GEOMETRY_EXTRACTOR, GEOMETRY_VERSION,
        (("pdfminer.six", _version("pdfminer.six")), ("pdfplumber", _version("pdfplumber"))),
        tuple(sorted((("coordinates", PAGE_COORDINATES), ("quantization", QUANTIZATION),
                      ("drawing_gap_pt", str(DRAWING_GAP)), ("table_margin_pt", str(TABLE_MARGIN)),
                      ("tables", "pdfplumber-default"), ("text", "pdfminer-laparams-default"),
                      ("max_bytes", str(limits.max_bytes)), ("max_pages", str(limits.max_pages)),
                      ("max_items", str(limits.max_items))))))


def geometry_extraction_id(revision_id: str, extractor: ExtractorIdentity) -> str:
    if not _REVISION.fullmatch(revision_id):
        raise ValueError("A geometry extraction needs a document-evidence-v1 revision id.")
    return "gex-" + digest([GEOMETRY_INTERFACE, revision_id, extractor.digest])[:32]


def primitive_id(extraction: str, page: int, order: int) -> str:
    return "prm-" + digest([GEOMETRY_INTERFACE, extraction, "primitive", page, order])[:32]


def text_id(extraction: str, page: int, ordinal: int) -> str:
    return "gtx-" + digest([GEOMETRY_INTERFACE, extraction, "text", page, ordinal])[:32]


def v1_locator(v1_extraction: str, path: tuple) -> str:
    """The v1 locator of a page, group or text block path recorded here, for a given v1 extraction id.

    ``("page", n)`` gives the v1 PAGE locator: the page identity is v1's, not a new one."""
    if len(path) == 2 and path[0] == "page":
        return locator_id(v1_extraction, EvidenceKind.PAGE, tuple(path))
    kind = {"drawing": EvidenceKind.DRAWING_REGION, "table": EvidenceKind.TABLE,
            "text": EvidenceKind.TEXT_BLOCK}[path[2]]
    return locator_id(v1_extraction, kind, tuple(path))


def _cpt(value) -> int:
    return int(round(float(value) * 100))


def _number(value):
    """Colour components, widths and dash values as the library parsed them; integral floats kept as floats."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return value
    return None


def _tuple(values):
    if values is None:
        return None
    if isinstance(values, (int, float)):
        values = (values,)
    return tuple(_number(v) for v in values)


Box = tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class Segment:
    op: str                                  # m, l, c, v, y, h (PDF path operators; re arrives as m l l l h)
    points: tuple[tuple[int, int], ...]      # page coordinates, centipoints; c: cp1 cp2 end, v: cp2 end, y: cp1 end

    def to_json(self) -> dict:
        return {"op": self.op, "points": [list(p) for p in self.points]}


@dataclass(frozen=True, slots=True)
class Style:
    stroke: bool
    fill: bool
    evenodd: bool
    linewidth: float | int | None
    stroking_color: tuple | None
    stroking_pattern: str | None
    non_stroking_color: tuple | None
    non_stroking_pattern: str | None
    dash: tuple | None                       # (pattern, phase) or None when the library reports none

    def to_json(self) -> dict:
        return {"stroke": self.stroke, "fill": self.fill, "evenodd": self.evenodd, "linewidth": self.linewidth,
                "stroking_color": None if self.stroking_color is None else list(self.stroking_color),
                "stroking_pattern": self.stroking_pattern,
                "non_stroking_color": None if self.non_stroking_color is None else list(self.non_stroking_color),
                "non_stroking_pattern": self.non_stroking_pattern,
                "dash": None if self.dash is None else [list(self.dash[0]), self.dash[1]]}


@dataclass(frozen=True, slots=True)
class Provenance:
    revision_id: str
    extraction_id: str
    page: int
    content_order: int                        # ordinal among the page's painted primitives, content-stream order
    layout_class: str                         # pdfminer class: LTLine, LTRect or LTCurve
    source_shape: str                         # operator string of the painted subpath, e.g. "mlllh"
    figures: tuple[str, ...]                  # enclosing form XObject names, outermost first

    def to_json(self) -> dict:
        return {"revision_id": self.revision_id, "extraction_id": self.extraction_id, "page": self.page,
                "content_order": self.content_order, "layout_class": self.layout_class,
                "source_shape": self.source_shape, "figures": list(self.figures)}


@dataclass(frozen=True, slots=True)
class Primitive:
    id: str
    page: int
    kind: str                                 # library classification: line | rect | curve (not semantic)
    segments: tuple[Segment, ...]
    bbox: Box                                 # library box of on-curve points (x0, top, x1, bottom); not clamped
    hull: Box                                 # box of every path point incl. control points: encloses the drawn path
    closed: bool                              # path ends with h, or its last point equals its first
    style: Style
    group: tuple                              # v1 structural path: ("page", n, "drawing", d) or ("page", n, "table", t)
    provenance: Provenance
    marked_content: tuple = (None, None)      # innermost marked-content (tag, mcid) as the library reports it
    tight: Box | None = None                  # derived: exact Bezier extent, outward-rounded (see tight_bounds)

    @property
    def points(self) -> tuple[tuple[int, int], ...]:
        return tuple(p for s in self.segments for p in s.points)

    def to_json(self) -> dict:
        return {"id": self.id, "page": self.page, "kind": self.kind,
                "segments": [s.to_json() for s in self.segments], "bbox": list(self.bbox), "hull": list(self.hull),
                "closed": self.closed,
                "style": self.style.to_json(), "group": list(self.group), "provenance": self.provenance.to_json(),
                "marked_content": {"tag": self.marked_content[0], "mcid": self.marked_content[1]},
                "derived": {"tight_bbox": None if self.tight is None else list(self.tight), "basis": TIGHT_BASIS},
                "interpretation": None}


@dataclass(frozen=True, slots=True)
class TextGeometry:
    id: str
    page: int
    ordinal: int
    bbox: Box
    text: str
    box_class: str                            # LTTextBoxHorizontal | LTTextBoxVertical
    char_count: int
    upright_chars: int
    char_rotations: tuple[int, ...]           # distinct glyph baseline angles, degrees counter-clockwise, PDF y-up
    v1_path: tuple | None                     # the v1 text block this box is, or None (inside a table)

    def to_json(self) -> dict:
        return {"id": self.id, "page": self.page, "ordinal": self.ordinal, "bbox": list(self.bbox),
                "text": self.text, "box_class": self.box_class, "char_count": self.char_count,
                "upright_chars": self.upright_chars, "char_rotations": list(self.char_rotations),
                "v1_path": None if self.v1_path is None else list(self.v1_path), "linked_shapes": None}


@dataclass(frozen=True, slots=True)
class Group:
    path: tuple                               # v1 structural path
    members: tuple[str, ...]                  # primitive ids, content order
    bbox: Box
    counts: tuple[tuple[str, int], ...]       # (rect, n), (line, n), (curve, n): v1 DRAWING_REGION counts

    def to_json(self) -> dict:
        return {"path": list(self.path), "members": list(self.members), "bbox": list(self.bbox),
                "counts": dict(self.counts), "basis": f"bounding boxes within {DRAWING_GAP} pt (geometric only)"}


@dataclass(frozen=True, slots=True)
class PageGeometry:
    page: int
    rotation: int                             # /Rotate as the library normalized it (mod 360)
    width: int                                # displayed size, centipoints
    height: int
    mediabox: Box                             # raw /MediaBox, PDF user space (y up), centipoints
    user_to_page: tuple                       # (a, b, c, d, e, f): X = a x + c y + e, Y = b x + d y + f; e, f in cpt
    operators: tuple[tuple[str, int], ...]    # content-stream operator census (page stream only, sorted)
    unrepresented: tuple[tuple[str, int, str], ...]
    groups: tuple[Group, ...]
    cropbox: Box | None = None                # raw /CropBox, PDF user space, centipoints; None when absent
    visible: Box | None = None                # the crop box (else media box) in page coordinates

    def to_page(self, x: float, y: float) -> tuple[int, int]:
        a, b, c, d, e, f = self.user_to_page
        return int(round(a * x * 100 + c * y * 100 + e)), int(round(b * x * 100 + d * y * 100 + f))

    def to_user(self, X: int, Y: int) -> tuple[float, float]:
        """Inverse map from page centipoints to PDF user space points."""
        a, b, c, d, e, f = self.user_to_page
        det = a * d - b * c
        u, v = (X - e) / 100, (Y - f) / 100
        return (d * u - c * v) / det, (-b * u + a * v) / det

    def to_json(self) -> dict:
        return {"page": self.page, "rotation": self.rotation, "width": self.width, "height": self.height,
                "mediabox": list(self.mediabox), "user_to_page": list(self.user_to_page),
                "operators": dict(self.operators),
                "unrepresented": [{"operator": o, "count": n, "effect": e} for o, n, e in self.unrepresented],
                "groups": [g.to_json() for g in self.groups],
                "cropbox": None if self.cropbox is None else list(self.cropbox),
                "visible": None if self.visible is None else list(self.visible)}


@dataclass(slots=True)
class GeometryExtraction:
    revision_id: str
    revision_sha256: str
    extraction_id: str
    extractor: ExtractorIdentity
    status: ExtractionStatus
    page_count: int
    pages: list[PageGeometry] = field(default_factory=list)
    primitives: list[Primitive] = field(default_factory=list)
    text: list[TextGeometry] = field(default_factory=list)
    failures: list[ContentFailure] = field(default_factory=list)

    def to_json(self) -> dict:
        return {"interface_version": GEOMETRY_INTERFACE, "coordinates": PAGE_COORDINATES, "unit": "centipoint",
                "quantization": QUANTIZATION, "revision_id": self.revision_id,
                "revision_sha256": self.revision_sha256, "extraction_id": self.extraction_id,
                "extractor": self.extractor.to_json(), "status": self.status.value, "page_count": self.page_count,
                "pages": [p.to_json() for p in self.pages], "primitives": [p.to_json() for p in self.primitives],
                "text": [t.to_json() for t in self.text],
                "failures": [{"page": f.page, "code": f.code, "detail": f.detail} for f in self.failures]}

    @property
    def digest(self) -> str:
        return digest(self.to_json())


class _ItemLimit(Exception):
    pass


def _ctm(rotation: int, mediabox) -> tuple:
    """pdfminer's initial CTM for a page (pdfminer.pdfinterp.PDFPageInterpreter.process_page)."""
    x0, y0, x1, y1 = mediabox
    return {90: (0, -1, 1, 0, -y0, x1), 180: (-1, 0, 0, -1, x1, y1),
            270: (0, 1, -1, 0, y1, -x0)}.get(rotation, (1, 0, 0, 1, -x0, -y0))


TIGHT_BASIS = "exact cubic Bezier extrema of the recorded segments, rounded outward to whole centipoints"


def _cubic_extent(p0, p1, p2, p3) -> tuple:
    """Min and max of one coordinate of a cubic Bezier over t in [0, 1] (integer inputs).

    Rational roots are evaluated exactly (``Fraction``); irrational roots in floating point."""
    values = [p0, p3]
    a, b, c = p1 - p0, p2 - p1, p3 - p2              # B'(t) / 3 = A t^2 + B t + C
    A, B, C = a - 2 * b + c, 2 * (b - a), a
    roots = []
    if A == 0:
        if B != 0:
            roots.append(Fraction(-C, B))
    else:
        disc = B * B - 4 * A * C                      # exact: integer arithmetic
        if disc >= 0:
            r = math.isqrt(disc)
            if r * r == disc:
                roots += [Fraction(-B - r, 2 * A), Fraction(-B + r, 2 * A)]
            else:
                roots += [(-B - math.sqrt(disc)) / (2 * A), (-B + math.sqrt(disc)) / (2 * A)]
    for t in roots:
        if 0 < t < 1:
            u = 1 - t
            values.append(u * u * u * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t * t * t * p3)
    return min(values), max(values)


def tight_bounds(segments) -> Box | None:
    """Derived geometry: the smallest axis-aligned box of the path the segments draw.

    Lines contribute their endpoints; ``c``, ``v`` (first control point = current point) and ``y`` (second control
    point = end point) contribute their exact extrema. Rational extrema are computed exactly; irrational ones in
    floating point. Non-integer extrema are rounded outward (floating values with a 1e-7 cpt guard), so the box
    always encloses the path and is at most 1 cpt larger per side; it is then clipped
    to the control-point hull, which always encloses a Bezier. Raw segments and the hull are not changed.
    This is a box, not a shape: two overlapping boxes do not mean two paths intersect.
    """
    xs: list[float] = []
    ys: list[float] = []
    hull = [p for s in segments for p in s.points]
    current = start = None
    for s in segments:
        if s.op == "m":
            current = start = s.points[0]
            xs.append(current[0])
            ys.append(current[1])
        elif s.op == "l":
            current = s.points[0]
            xs.append(current[0])
            ys.append(current[1])
        elif s.op in ("c", "v", "y") and current is not None:
            if s.op == "c":
                p1, p2, p3 = s.points
            elif s.op == "v":
                (p2, p3), p1 = s.points, current
            else:
                (p1, p3), p2 = s.points, s.points[1]
            for axis, out in ((0, xs), (1, ys)):
                out.extend(_cubic_extent(current[axis], p1[axis], p2[axis], p3[axis]))
            current = p3
        elif s.op == "h":
            current = start
    if not xs:
        return None
    guard = lambda v: 0 if isinstance(v, (int, Fraction)) else 1e-7   # exact values are not widened  # noqa: E731
    lo = lambda v, h: max(int(math.floor(v - guard(v))), h)   # noqa: E731
    hi = lambda v, h: min(int(math.ceil(v + guard(v))), h)    # noqa: E731
    hx0, hy0 = min(p[0] for p in hull), min(p[1] for p in hull)
    hx1, hy1 = max(p[0] for p in hull), max(p[1] for p in hull)
    return lo(min(xs), hx0), lo(min(ys), hy0), hi(max(xs), hx1), hi(max(ys), hy1)


def _visible(plumber_page, user_to_page) -> tuple[Box | None, Box]:
    crop = plumber_page.page_obj.attrs.get("CropBox")
    if crop is not None:
        from pdfminer.pdftypes import resolve1
        crop = [float(resolve1(v)) for v in resolve1(crop)]
    box = crop if crop is not None else [float(v) for v in plumber_page.page_obj.mediabox]
    a, b, c, d, e, f = user_to_page
    corners = [(a * x * 100 + c * y * 100 + e, b * x * 100 + d * y * 100 + f)
               for x in (box[0], box[2]) for y in (box[1], box[3])]
    visible = (int(round(min(p[0] for p in corners))), int(round(min(p[1] for p in corners))),
               int(round(max(p[0] for p in corners))), int(round(max(p[1] for p in corners))))
    return (None if crop is None else tuple(_cpt(v) for v in crop)), visible


def _user_to_page(plumber_page) -> tuple:
    raw = [float(v) for v in plumber_page.page_obj.mediabox]
    a, b, c, d, e, f = _ctm(plumber_page.page_obj.rotate, raw)
    image = lambda x, y: plumber_page.point2coord((a * x + c * y + e, b * x + d * y + f))   # noqa: E731
    (ox, oy), (ix, iy), (jx, jy) = image(0, 0), image(1, 0), image(0, 1)
    exact = lambda v: int(round(v)) if abs(v - round(v)) < 1e-9 else v   # noqa: E731
    return (exact(ix - ox), exact(iy - oy), exact(jx - ox), exact(jy - oy), _cpt(ox), _cpt(oy))


def _census(plumber_page) -> Counter:
    from pdfminer.pdfinterp import PDFContentParser
    from pdfminer.psparser import PSEOF, PSKeyword

    counts: Counter = Counter()
    streams = plumber_page.page_obj.contents
    if not streams:
        return counts
    parser = PDFContentParser(streams)
    while True:
        try:
            _, obj = parser.nextobject()
        except PSEOF:
            break
        if isinstance(obj, PSKeyword):
            name = obj.name.decode("latin-1") if isinstance(obj.name, bytes) else str(obj.name)
            counts["BI" if name == "EI" else name] += 1
    return counts


def _walk(objs, figures=()):
    from pdfminer.layout import LTCurve, LTFigure

    for obj in objs:
        if isinstance(obj, LTCurve):
            yield obj, figures
        elif isinstance(obj, LTFigure):
            yield from _walk(obj._objs, figures + (str(obj.name),))


def _rotation(matrix) -> int:
    a, b = float(matrix[0]), float(matrix[1])
    return int(round(math.degrees(math.atan2(b, a)))) % 360


def _page(plumber_page, number: int, out: GeometryExtraction, limits: Limits) -> None:
    from pdfminer.layout import LTChar, LTTextBox

    extraction = out.extraction_id
    used = lambda: len(out.primitives) + len(out.text)   # noqa: E731
    table_boxes = [tuple(t.bbox) for t in plumber_page.find_tables()]

    painted = []
    for order, (obj, figures) in enumerate(_walk(plumber_page.layout._objs)):
        painted.append((order, type(obj).__name__, figures, obj, plumber_page.process_object(obj)))

    # Group membership, mirroring pdf._page: tables first, then v1 clustering in v1's input order.
    groups: dict[int, tuple] = {}
    kinds = {"rect": 0, "line": 1, "curve": 2}
    v1_order = sorted(painted, key=lambda p: (kinds[p[4]["object_type"]], p[0]))
    free = []
    for order, _, _, _, o in v1_order:
        box = (o["x0"], o["top"], o["x1"], o["bottom"])
        table = next((t for t, tb in enumerate(table_boxes) if _inside(box, tb)), None)
        if table is None:
            free.append((order, box))
        else:
            groups[order] = ("page", number, "table", table)
    for d, members in enumerate(_clusters([box for _, box in free])):
        for i in members:
            groups[free[i][0]] = ("page", number, "drawing", d)

    primitives = []
    for order, layout_class, figures, obj, o in painted:
        if used() + len(primitives) >= limits.max_items:
            raise _ItemLimit
        segments = tuple(Segment(str(cmd), tuple((_cpt(x), _cpt(y)) for x, y in pts)) for cmd, *pts in o["path"])
        points = [p for s in segments for p in s.points]
        dash = o.get("dash")
        style = Style(bool(o.get("stroke")), bool(o.get("fill")), bool(o.get("evenodd")), _number(o.get("linewidth")),
                      _tuple(o.get("stroking_color")), o.get("stroking_pattern"),
                      _tuple(o.get("non_stroking_color")), o.get("non_stroking_pattern"),
                      None if dash is None else (_tuple(dash[0]) or (), _number(dash[1])))
        primitives.append(Primitive(
            primitive_id(extraction, number, order), number, o["object_type"], segments,
            (_cpt(o["x0"]), _cpt(o["top"]), _cpt(o["x1"]), _cpt(o["bottom"])),
            (min(x for x, _ in points), min(y for _, y in points), max(x for x, _ in points),
             max(y for _, y in points)) if points else (0, 0, 0, 0),
            bool(segments) and (segments[-1].op == "h" or (len(points) > 1 and points[0] == points[-1])),
            style, groups[order],
            Provenance(out.revision_id, extraction, number, order, layout_class,
                       "".join(s.op for s in segments), figures),
            (o.get("tag"), o.get("mcid")), tight_bounds(segments)))

    # Text boxes: the library's layout boxes; orientation from glyph matrices. Never linked to shapes.
    texts = []
    height = float(plumber_page.height)
    ordinal = v1_ordinal = 0
    for block in plumber_page.layout._objs:
        if not isinstance(block, LTTextBox):
            continue
        text = block.get_text().rstrip("\n")
        if not text.strip():
            continue
        if used() + len(primitives) + len(texts) >= limits.max_items:
            raise _ItemLimit
        v1_box = (block.x0, height - block.y1, block.x1, height - block.y0)     # pdf._page's computation
        centre = ((v1_box[0] + v1_box[2]) / 2, (v1_box[1] + v1_box[3]) / 2)
        in_table = any(tb[0] <= centre[0] <= tb[2] and tb[1] <= centre[1] <= tb[3] for tb in table_boxes)
        v1_path = None if in_table else ("page", number, "text", v1_ordinal)
        v1_ordinal += 0 if in_table else 1
        chars = [c for line in block for c in line if isinstance(c, LTChar)]
        (x0, top), (x1, bottom) = plumber_page.point2coord((block.x0, block.y1)), \
            plumber_page.point2coord((block.x1, block.y0))
        texts.append(TextGeometry(
            text_id(extraction, number, ordinal), number, ordinal, (_cpt(x0), _cpt(top), _cpt(x1), _cpt(bottom)),
            text, type(block).__name__, len(chars), sum(1 for c in chars if c.upright),
            tuple(sorted({_rotation(c.matrix) for c in chars})), v1_path))
        ordinal += 1

    by_group: dict[tuple, list[Primitive]] = {}
    for p in primitives:
        if p.group[2] == "drawing":
            by_group.setdefault(p.group, []).append(p)
    page_groups = tuple(
        Group(path, tuple(p.id for p in members),
              (min(p.bbox[0] for p in members), min(p.bbox[1] for p in members),
               max(p.bbox[2] for p in members), max(p.bbox[3] for p in members)),
              tuple((k, sum(1 for p in members if p.kind == k)) for k in ("rect", "line", "curve")))
        for path, members in sorted(by_group.items(), key=lambda item: item[0][3]))

    census = _census(plumber_page)
    raw = plumber_page.page_obj.mediabox
    user_to_page = _user_to_page(plumber_page)
    cropbox, visible = _visible(plumber_page, user_to_page)
    out.pages.append(PageGeometry(
        number, int(plumber_page.rotation or 0), _cpt(plumber_page.width), _cpt(plumber_page.height),
        tuple(_cpt(v) for v in raw), user_to_page, tuple(sorted(census.items())),
        tuple((op, census[op], UNREPRESENTED[op]) for op in sorted(UNREPRESENTED) if census[op]),
        page_groups, cropbox, visible))
    out.primitives.extend(primitives)
    out.text.extend(texts)


def extract_geometry(data: bytes, revision_id: str, limits: Limits = Limits(),
                     expected_sha256: str | None = None) -> GeometryExtraction:
    """Extract the geometry of one immutable revision. Never raises for bad input: failures are reported."""
    import pdfplumber   # optional dependency (requirements-extraction.txt)

    sha = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and expected_sha256 != sha:
        raise ValueError("The bytes are not the revision they are claimed to be.")
    identity = geometry_identity(limits)
    out = GeometryExtraction(revision_id, sha, geometry_extraction_id(revision_id, identity), identity,
                             ExtractionStatus.COMPLETE, 0)
    if len(data) > limits.max_bytes:
        out.status = ExtractionStatus.FAILED
        out.failures.append(ContentFailure(None, "too_large", str(len(data))))
        return out
    try:
        pdf = pdfplumber.open(io.BytesIO(data), laparams={})
        pages = pdf.pages
    except Exception as error:
        code = "encrypted" if "password" in type(error).__name__.lower() or "encrypt" in str(error).lower() \
            else "unreadable"
        out.status = ExtractionStatus.FAILED
        out.failures.append(ContentFailure(None, code, type(error).__name__))
        return out
    out.page_count = len(pages)
    try:
        if len(pages) > limits.max_pages:
            out.failures.append(ContentFailure(None, "page_limit", f"{len(pages)} > {limits.max_pages}"))
        for index, plumber_page in enumerate(pages[:limits.max_pages]):
            mark = (len(out.pages), len(out.primitives), len(out.text))
            try:
                _page(plumber_page, index + 1, out, limits)
            except _ItemLimit:
                out.failures.append(ContentFailure(index + 1, "item_limit", str(limits.max_items)))
                break
            except Exception as error:   # one bad page does not discard the others
                del out.pages[mark[0]:], out.primitives[mark[1]:], out.text[mark[2]:]
                out.failures.append(ContentFailure(index + 1, "page_error", type(error).__name__))
            finally:
                plumber_page.close()
    finally:
        pdf.close()
    if out.failures:
        out.status = ExtractionStatus.PARTIAL if (out.pages or out.primitives) else ExtractionStatus.FAILED
    return out
