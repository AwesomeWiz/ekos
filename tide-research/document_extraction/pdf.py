"""Controlled PDF extraction: pages, text blocks, tables, table cells, embedded images and vector-drawing regions.

Deterministic for a given input and library versions. Nothing is interpreted: no OCR, no visual understanding,
no diagram semantics. Text is the PDF's own text layer; a scanned page yields a page item and an image only.
"""

from dataclasses import dataclass, field
import hashlib
import io
from importlib import metadata
import zlib

from .model import (ContentFailure, EvidenceItem, EvidenceKind, ExtractionStatus, ExtractorIdentity, Region,
                    derivative_bytes, locator_id)

EXTRACTOR_NAME = "aekos-pdf-extractor"
EXTRACTOR_VERSION = "1.0.0"
DRAWING_GAP = 2.0          # points; primitives closer than this belong to one drawing region
TABLE_MARGIN = 1.0         # points; primitives and text inside a table box (plus margin) belong to the table


@dataclass(frozen=True, slots=True)
class Limits:
    max_bytes: int = 50 * 1024 * 1024
    max_pages: int = 500
    max_items: int = 20_000
    max_image_pixels: int = 25_000_000


@dataclass(slots=True)
class Extraction:
    status: ExtractionStatus
    page_count: int
    items: list[EvidenceItem] = field(default_factory=list)
    blobs: dict[str, bytes] = field(default_factory=dict)       # sha256 -> derivative image bytes
    failures: list[ContentFailure] = field(default_factory=list)


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "absent"


def extractor_identity(limits: Limits = Limits()) -> ExtractorIdentity:
    return ExtractorIdentity(
        EXTRACTOR_NAME, EXTRACTOR_VERSION,
        (("pdfminer.six", _version("pdfminer.six")), ("pdfplumber", _version("pdfplumber")),
         ("pillow", _version("pillow"))),
        tuple(sorted((("drawing_gap_pt", str(DRAWING_GAP)), ("table_margin_pt", str(TABLE_MARGIN)),
                      ("tables", "pdfplumber-default"), ("text", "pdfminer-laparams-default"),
                      ("max_bytes", str(limits.max_bytes)), ("max_pages", str(limits.max_pages)),
                      ("max_items", str(limits.max_items)), ("max_image_pixels", str(limits.max_image_pixels))))))


def _cpt(value: float) -> int:
    return int(round(float(value) * 100))


class _ItemLimit(Exception):
    pass


class _Page:
    def __init__(self, out: Extraction, extraction: str, limits: Limits, number: int, width: float, height: float):
        self.out, self.extraction, self.limits = out, extraction, limits
        self.number, self.width, self.height = number, _cpt(width), _cpt(height)

    def region(self, x0, top, x1, bottom) -> Region:
        clamp = lambda v, hi: min(max(_cpt(v), 0), hi)   # noqa: E731
        left, right = sorted((clamp(x0, self.width), clamp(x1, self.width)))
        upper, lower = sorted((clamp(top, self.height), clamp(bottom, self.height)))
        return Region(self.number, left, upper, right, lower, self.width, self.height)

    def add(self, kind: EvidenceKind, path: tuple, parent: str | None, region: Region | None, content: dict,
            blob: bytes | None = None) -> str:
        if len(self.out.items) >= self.limits.max_items:
            raise _ItemLimit
        locator = locator_id(self.extraction, kind, path)
        blob_sha = None
        if blob is not None:
            blob_sha = hashlib.sha256(blob).hexdigest()
            self.out.blobs[blob_sha] = blob
        sha = hashlib.sha256(derivative_bytes(kind, content, blob)).hexdigest()
        self.out.items.append(EvidenceItem(locator, kind, self.number, path, parent, region, content, sha, blob_sha))
        return locator


def _name(value) -> str | None:
    """PDF name objects (pdfminer PSLiteral), possibly wrapped in a one-element list, as plain strings."""
    if isinstance(value, (list, tuple)):
        value = value[0] if len(value) == 1 else None
    name = getattr(value, "name", value)
    if isinstance(name, bytes):
        name = name.decode("latin-1")
    return name if isinstance(name, str) else None


def _png(width: int, height: int, mode: str, samples: bytes) -> bytes:
    """Minimal deterministic PNG encoder (no Pillow metadata variance)."""
    channels = {"L": 1, "RGB": 3}[mode]
    stride = width * channels
    raw = b"".join(b"\x00" + samples[r * stride:(r + 1) * stride] for r in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return len(data).to_bytes(4, "big") + tag + data + zlib.crc32(tag + data).to_bytes(4, "big")

    header = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes((8, 2 if mode == "RGB" else 0, 0, 0, 0))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def _image(image: dict, limits: Limits) -> tuple[dict, bytes | None, str | None]:
    """Image facts plus derivative bytes, or a failure code. Bytes are never interpreted."""
    width, height = (int(v) for v in image["srcsize"])
    facts = {"pixel_width": width, "pixel_height": height, "bits_per_component": image.get("bits"),
             "colorspace": _name(image.get("colorspace")), "interpretation": None}
    if width * height > limits.max_image_pixels:
        return facts, None, "image_too_large"
    stream = image["stream"]
    filters = [_name(f) for f, _ in stream.get_filters()]
    facts["pdf_filters"] = filters
    if filters and filters[-1] == "DCTDecode":
        data = stream.get_data()      # earlier filters decoded; DCT left encoded: the embedded JPEG itself
        facts.update(format="jpeg", re_encoded=False)
        return facts, data, None
    colorspace, bits = facts["colorspace"], facts["bits_per_component"]
    if filters and set(filters) <= {"FlateDecode", "ASCII85Decode", "ASCIIHexDecode", "LZWDecode", "RunLengthDecode"} \
            and bits == 8 and colorspace in ("DeviceRGB", "DeviceGray") and not image.get("imagemask"):
        samples = stream.get_data()
        mode = "RGB" if colorspace == "DeviceRGB" else "L"
        if len(samples) != width * height * (3 if mode == "RGB" else 1):
            return facts, None, "image_unsupported"
        facts.update(format="png", re_encoded=True)   # lossless container change: raw samples -> PNG
        return facts, _png(width, height, mode, samples), None
    return facts, None, "image_unsupported"


def _inside(box, outer, margin=TABLE_MARGIN) -> bool:
    x0, top, x1, bottom = box
    ox0, otop, ox1, obottom = outer
    return x0 >= ox0 - margin and x1 <= ox1 + margin and top >= otop - margin and bottom <= obottom + margin


def _clusters(boxes: list[tuple]) -> list[list[int]]:
    parent = list(range(len(boxes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(boxes):
        for j in range(i + 1, len(boxes)):
            b = boxes[j]
            if (a[0] - DRAWING_GAP <= b[2] and b[0] - DRAWING_GAP <= a[2]
                    and a[1] - DRAWING_GAP <= b[3] and b[1] - DRAWING_GAP <= a[3]):
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(boxes)):
        groups.setdefault(find(i), []).append(i)
    return sorted(groups.values(), key=lambda g: (min(boxes[i][1] for i in g), min(boxes[i][0] for i in g)))


def _page(plumber_page, page: _Page, limits: Limits) -> None:
    n = page.number
    page_locator = page.add(EvidenceKind.PAGE, ("page", n), None, page.region(0, 0, plumber_page.width,
                                                                              plumber_page.height),
                            {"width_cpt": page.width, "height_cpt": page.height,
                             "rotation": int(plumber_page.rotation or 0)})
    tables = plumber_page.find_tables()
    table_boxes = []
    for t, table in enumerate(tables):
        values = [[("" if v is None else v) for v in row] for row in table.extract()]
        table_boxes.append(tuple(table.bbox))
        columns = max((len(r) for r in values), default=0)
        table_locator = page.add(EvidenceKind.TABLE, ("page", n, "table", t), page_locator, page.region(*table.bbox),
                                 {"row_count": len(values), "column_count": columns, "rows": values})
        for r, row in enumerate(table.rows):
            for c, cell in enumerate(row.cells):
                if cell is None:      # merged area; no separate cell geometry
                    continue
                text = values[r][c] if r < len(values) and c < len(values[r]) else ""
                page.add(EvidenceKind.TABLE_CELL, ("page", n, "table", t, "cell", r, c), table_locator,
                         page.region(*cell), {"row": r, "column": c, "text": text})
    height = float(plumber_page.height)
    blocks = [obj for obj in plumber_page.layout if type(obj).__name__.startswith("LTTextBox")]
    ordinal = 0
    for block in blocks:
        box = (block.x0, height - block.y1, block.x1, height - block.y0)
        centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        if any(tb[0] <= centre[0] <= tb[2] and tb[1] <= centre[1] <= tb[3] for tb in table_boxes):
            continue
        text = block.get_text().rstrip("\n")
        if not text.strip():
            continue
        page.add(EvidenceKind.TEXT_BLOCK, ("page", n, "text", ordinal), page_locator, page.region(*box),
                 {"text": text})
        ordinal += 1
    for i, image in enumerate(plumber_page.images):
        facts, data, failure = _image(image, limits)
        if failure:
            page.out.failures.append(ContentFailure(n, failure, f"image {i}"))
            facts["format"] = None
        page.add(EvidenceKind.IMAGE, ("page", n, "image", i), page_locator,
                 page.region(image["x0"], image["top"], image["x1"], image["bottom"]), facts, data)
    primitives = [(kind, obj) for kind, objs in (("rect", plumber_page.rects), ("line", plumber_page.lines),
                                                 ("curve", plumber_page.curves)) for obj in objs]
    primitives = [(kind, (o["x0"], o["top"], o["x1"], o["bottom"])) for kind, o in primitives]
    primitives = [(kind, box) for kind, box in primitives if not any(_inside(box, tb) for tb in table_boxes)]
    for d, group in enumerate(_clusters([box for _, box in primitives])):
        boxes = [primitives[i][1] for i in group]
        counts = {k: sum(1 for i in group if primitives[i][0] == k) for k in ("rect", "line", "curve")}
        page.add(EvidenceKind.DRAWING_REGION, ("page", n, "drawing", d), page_locator,
                 page.region(min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                             max(b[3] for b in boxes)),
                 {"primitives": counts, "interpretation": None})


def extract(data: bytes, extraction: str, limits: Limits = Limits()) -> Extraction:
    """Extract one revision. Never raises for bad input: failures are reported in the result."""
    import pdfplumber   # optional dependency (requirements-extraction.txt)

    if len(data) > limits.max_bytes:
        return Extraction(ExtractionStatus.FAILED, 0, failures=[ContentFailure(None, "too_large", str(len(data)))])
    try:
        pdf = pdfplumber.open(io.BytesIO(data), laparams={})
        pages = pdf.pages
    except Exception as error:   # malformed, truncated, encrypted: original bytes are preserved by the caller
        code = "encrypted" if "password" in type(error).__name__.lower() or "encrypt" in str(error).lower() \
            else "unreadable"
        return Extraction(ExtractionStatus.FAILED, 0, failures=[ContentFailure(None, code, type(error).__name__)])
    out = Extraction(ExtractionStatus.COMPLETE, len(pages))
    try:
        if len(pages) > limits.max_pages:
            out.failures.append(ContentFailure(None, "page_limit", f"{len(pages)} > {limits.max_pages}"))
        for index, plumber_page in enumerate(pages[:limits.max_pages]):
            page = _Page(out, extraction, limits, index + 1, plumber_page.width, plumber_page.height)
            mark = (len(out.items), dict(out.blobs))
            try:
                _page(plumber_page, page, limits)
            except _ItemLimit:
                out.failures.append(ContentFailure(index + 1, "item_limit", str(limits.max_items)))
                break
            except Exception as error:   # one bad page does not discard the others
                del out.items[mark[0]:]
                out.blobs = mark[1]
                out.failures.append(ContentFailure(index + 1, "page_error", type(error).__name__))
            finally:
                plumber_page.close()
    finally:
        pdf.close()
    if out.failures:
        out.status = ExtractionStatus.PARTIAL if out.items else ExtractionStatus.FAILED
    return out
