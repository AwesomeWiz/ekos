"""Generated qualification corpus ``diagram-qualification-corpus-v1``: three documents, realistic diagram structure.

NOT real-world documents. No team-supplied technical PDFs were available, so this corpus reproduces the drawing
structures found in real technical diagrams with a generator. It qualifies the extractor against generated
inputs only. Real-world qualification is still blocked (see docs/diagram-geometry-qualification-arnold.md).

Documents:

* ``vector``: 10 vector-native pages: software architecture, UML component, flowchart, ER diagram, network,
  complex curves, overlapping, translucent and layered shapes, clipped paths, a rotated and cropped page, and a
  cropped page.
* ``raster``: 2 raster-only pages (a diagram embedded as an image; no vector geometry, no text layer).
* ``mixed``: 2 pages, a raster diagram with vector callouts, connectors and labels on top.

Expected physical geometry is specified here, by hand, as drawing instructions, independently of the extractor:
expected library classification per subpath, the user-space path, paint flags and style. Rotated pages carry
hand-written page coordinates. A second engine (PDFium, ``pdfium_reference.py``) is read independently by the tests
as a cross-check. Neither source is the extractor's own output.
"""

from dataclasses import dataclass
import io

CORPUS_VERSION = "diagram-qualification-corpus-v1"
BLACK, WHITE, GREY, LIGHT = (0, 0, 0), (1, 1, 1), (0.5, 0.5, 0.5), (0.9, 0.9, 0.9)
BLUE, RED, GREEN = (0.1, 0.3, 0.8), (0.8, 0.1, 0.1), (0.1, 0.6, 0.2)
UNDASHED = ((), 0)
K = 0.55   # spec Bezier offset factor for rounded corners and circles (radii are chosen so offsets are exact)


@dataclass(frozen=True)
class Shape:
    kinds: tuple                    # expected library classification per subpath: line | rect | curve
    path: tuple                     # user space ops: ("m", x, y) ("l", x, y) ("c", ..6) ("v"|"y", ..4) ("h",)
    via: str = "path"               # path | rect | raw
    stroke: bool = True
    fill: bool = False
    linewidth: float = 1
    stroke_color: tuple = BLACK
    fill_color: tuple = WHITE
    dash: tuple = UNDASHED
    alpha: float | None = None      # stroke and fill opacity (ExtGState); not exposed by the extractor's library
    clip: tuple | None = None       # (x, y, w, h) clip rectangle active while painting
    layer: tuple | None = None      # ("BMC", tag) or ("BDC", tag): marked content around the shape
    page_path: tuple | None = None  # hand-written page coordinates (rotated pages)


@dataclass(frozen=True)
class Label:
    text: str
    x: float
    y: float


@dataclass(frozen=True)
class Raster:
    x: float
    y: float
    w: float
    h: float
    seed: int                       # which generated raster diagram


@dataclass(frozen=True)
class Page:
    name: str
    size: tuple = (600, 400)
    rotation: int = 0
    crop: tuple | None = None       # raw user-space CropBox
    shapes: tuple = ()
    labels: tuple = ()
    rasters: tuple = ()
    visible: tuple | None = None    # hand-written expected visible box, page coordinates (points)
    notes: str = ""


# ---------------------------------------------------------------- shape helpers (expectations stay explicit)
def box(x, y, w, h, **st):
    return Shape(("rect",), (("m", x, y), ("l", x + w, y), ("l", x + w, y + h), ("l", x, y + h), ("h",)),
                 via="rect", **st)


def seg(x1, y1, x2, y2, **st):
    return Shape(("line",), (("m", x1, y1), ("l", x2, y2)), **st)


def poly(*points, closed=False, kind="curve", **st):
    (x0, y0), *rest = points
    ops = (("m", x0, y0), *(("l", x, y) for x, y in rest)) + ((("h",),) if closed else ())
    return Shape((kind,), ops, **st)


def head(tip, back_a, back_b, **st):
    """Closed filled triangle: raw geometry a reader may take for an arrowhead (never interpreted)."""
    return poly(tip, back_a, back_b, closed=True, stroke=False, fill=True, fill_color=st.pop("fill_color", BLACK), **st)


def rounded(x, y, w, h, r, **st):
    k = K * r
    return Shape(("curve",), (
        ("m", x + r, y), ("l", x + w - r, y), ("c", x + w - r + k, y, x + w, y + r - k, x + w, y + r),
        ("l", x + w, y + h - r), ("c", x + w, y + h - r + k, x + w - r + k, y + h, x + w - r, y + h),
        ("l", x + r, y + h), ("c", x + r - k, y + h, x, y + h - r + k, x, y + h - r),
        ("l", x, y + r), ("c", x, y + r - k, x + r - k, y, x + r, y), ("h",)), **st)


def circle(cx, cy, r, **st):
    k = K * r
    return Shape(("curve",), (
        ("m", cx + r, cy), ("c", cx + r, cy + k, cx + k, cy + r, cx, cy + r),
        ("c", cx - k, cy + r, cx - r, cy + k, cx - r, cy), ("c", cx - r, cy - k, cx - k, cy - r, cx, cy - r),
        ("c", cx + k, cy - r, cx + r, cy - k, cx + r, cy), ("h",)), **st)


def diamond(cx, cy, w, h, **st):
    return poly((cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy), closed=True, **st)


# ---------------------------------------------------------------- vector-native document
ARCHITECTURE = Page("software_architecture", shapes=(
    box(20, 280, 560, 100, stroke_color=GREY, dash=((4, 4), 0)),          # presentation tier frame
    box(20, 150, 560, 110, stroke_color=GREY, dash=((4, 4), 0)),          # service tier frame
    box(20, 20, 560, 110, stroke_color=GREY, dash=((4, 4), 0)),           # data tier frame
    box(60, 300, 120, 50, fill=True, fill_color=LIGHT), box(420, 300, 120, 50, fill=True, fill_color=LIGHT),
    box(60, 175, 120, 50, fill=True, fill_color=LIGHT), box(240, 175, 120, 50, fill=True, fill_color=LIGHT),
    box(420, 175, 120, 50, fill=True, fill_color=LIGHT), box(240, 45, 120, 50, fill=True, fill_color=LIGHT),
    seg(120, 300, 120, 231, linewidth=1.5), head((120, 225), (115, 235), (125, 235)),
    seg(480, 300, 480, 231, linewidth=1.5), head((480, 225), (475, 235), (485, 235)),
    poly((180, 200), (210, 200), (210, 120), (300, 120), (300, 101), linewidth=1.5),   # orthogonal connector
    head((300, 95), (295, 105), (305, 105)),
    seg(360, 200, 414, 200, linewidth=1, stroke_color=BLUE, dash=((6, 3), 0)),    # async (dashed) connector
    head((420, 200), (410, 195), (410, 205), fill_color=BLUE)),
    labels=(Label("Web UI", 95, 322), Label("Admin UI", 450, 322), Label("Service", 95, 197),
            Label("Service", 275, 197), Label("Queue", 460, 197), Label("Database", 275, 67)))

UML = Page("uml_component", shapes=(
    box(80, 200, 160, 90), box(72, 260, 16, 10), box(72, 235, 16, 10),          # component with two tabs (touching)
    box(360, 200, 160, 90), box(352, 260, 16, 10), box(352, 235, 16, 10),
    seg(240, 245, 280, 245), circle(290, 245, 10),                                # provided interface (lollipop)
    Shape(("curve",), (("m", 312, 255), ("c", 298.25, 255, 298.25, 235, 312, 235))),   # required socket (open arc)
    seg(312, 245, 360, 245),
    seg(160, 200, 160, 120, dash=((5, 3), 0)), poly((154, 130), (160, 120), (166, 130)),   # dependency, open head
    box(100, 60, 120, 60)),
    labels=(Label("<<component>>", 110, 270), Label("Orders", 130, 220), Label("<<component>>", 390, 270),
            Label("Billing", 415, 220), Label("<<component>>", 120, 100), Label("Ledger", 140, 75)))

FLOWCHART = Page("flowchart", shapes=(
    rounded(240, 340, 120, 40, 20, fill=True, fill_color=LIGHT),                 # terminator
    seg(300, 340, 300, 306), head((300, 300), (295, 310), (305, 310)),
    box(240, 250, 120, 50),
    seg(300, 250, 300, 226), head((300, 220), (295, 230), (305, 230)),
    diamond(300, 190, 120, 60),                                                    # decision
    seg(300, 160, 300, 106), head((300, 100), (295, 110), (305, 110)),
    poly((360, 190), (460, 190), (460, 275), (366, 275)), head((360, 275), (370, 270), (370, 280)),   # loop back
    rounded(240, 60, 120, 40, 20, fill=True, fill_color=LIGHT)),
    labels=(Label("Start", 288, 356), Label("Process", 282, 271), Label("Valid?", 285, 186),
            Label("Yes", 308, 130), Label("No", 400, 196), Label("End", 291, 76)))

ER = Page("er_diagram", shapes=(
    box(60, 260, 160, 25, fill=True, fill_color=GREY), box(60, 160, 160, 100),     # entity: header + body
    seg(60, 235, 220, 235), seg(60, 210, 220, 210), seg(60, 185, 220, 185),       # row separators
    box(380, 260, 160, 25, fill=True, fill_color=GREY), box(380, 185, 160, 75),
    seg(380, 235, 540, 235), seg(380, 210, 540, 210),
    poly((220, 222), (300, 222), (300, 222.5), kind="curve"),                       # near-degenerate (zero-length end)
    seg(300, 222, 380, 222),
    seg(368, 222, 380, 232), seg(368, 222, 380, 212),                              # crow's foot (many)
    seg(232, 214, 232, 230), seg(238, 214, 238, 230)),                             # one-and-only-one bars
    labels=(Label("Customer", 110, 268), Label("id", 70, 242), Label("name", 70, 217), Label("email", 70, 192),
            Label("Order", 440, 268), Label("id", 390, 242), Label("customer_id", 390, 217)))

NETWORK = Page("network", shapes=(
    Shape(("curve",), (("m", 260, 320), ("c", 250, 360, 300, 380, 320, 360), ("c", 340, 390, 400, 370, 390, 335),
                       ("c", 420, 320, 400, 290, 370, 295), ("c", 350, 270, 290, 270, 280, 295),
                       ("c", 240, 290, 240, 315, 260, 320), ("h",)), fill=True, fill_color=LIGHT),   # cloud
    circle(150, 180, 20), circle(450, 180, 20), circle(300, 80, 20),               # routers
    seg(325, 280, 165, 195), seg(325, 280, 435, 195),                              # uplinks
    seg(170, 180, 430, 180), seg(300, 100, 300, 260, stroke_color=RED),           # crossing WITHOUT junction
    seg(160, 162, 290, 98), seg(440, 162, 310, 98),
    seg(100, 120, 230, 60), seg(100, 60, 230, 120),                                # crossing WITH a junction dot:
    circle(165, 90, 3, stroke=False, fill=True, fill_color=BLACK),
    Shape(("line", "line"), (("m", 480, 60), ("l", 560, 60), ("m", 480, 40), ("l", 560, 40)),
          dash=((2, 2), 0), stroke_color=GREEN)),                                   # one path, two subpaths
    labels=(Label("Internet", 300, 330), Label("R1", 143, 176), Label("R2", 443, 176), Label("R3", 293, 76)))

CURVES = Page("complex_curves", shapes=(
    Shape(("curve",), (("m", 40, 300), ("c", 80, 380, 120, 220, 160, 300), ("c", 200, 380, 240, 220, 280, 300),
                       ("c", 320, 380, 360, 220, 400, 300))),                          # multi-segment S
    Shape(("curve",), (("m", 450, 250), ("c", 600, 380, 400, 380, 550, 250))),     # self-intersecting loop
    box(60, 120, 80, 50),
    Shape(("curve",), (("m", 140, 160), ("c", 200, 200, 200, 90, 140, 130))),      # self-loop on a box
    Shape(("curve",), (("m", 220, 150), ("v", 300, 220, 380, 150)), stroke_color=BLUE),
    Shape(("curve",), (("m", 220, 120), ("y", 300, 50, 380, 120)), stroke_color=RED),
    Shape(("curve",), (("m", 420, 100), ("c", 420, 100, 560, 160, 560, 160))),     # degenerate: a straight line
    Shape(("curve",), (("m", 420, 40), ("c", 460, 100, 520, 100, 560, 40)))),     # quadratic as cubic
    labels=(Label("loop", 480, 230), Label("self", 160, 100)))

LAYERS = Page("overlap_translucency_layers", shapes=(
    box(60, 150, 200, 150, fill=True, fill_color=BLUE, alpha=0.5),
    box(160, 100, 200, 150, fill=True, fill_color=RED, alpha=0.5),               # overlapping, translucent
    box(400, 80, 160, 260), box(420, 100, 120, 220, stroke_color=BLUE), box(440, 120, 80, 180, stroke_color=RED),
    box(30, 30, 100, 40, layer=("BMC", "Background")),
    box(150, 30, 100, 40, layer=("BDC", "OC")),
    seg(30, 360, 360, 360, dash=((8, 4), 0)), seg(30, 350, 360, 350, dash=((8, 4), 6)),   # dash phase differs
    seg(30, 340, 360, 340, dash=((1, 3, 6, 3), 0), linewidth=2)),
    labels=(Label("Layer: background", 30, 80), Label("Layer: OC", 150, 80)))

CLIPPED = Page("clipped_paths", shapes=(
    box(100, 100, 200, 200, clip=(150, 150, 300, 100), linewidth=2),             # partly clipped
    seg(50, 200, 550, 200, clip=(150, 150, 300, 100), stroke_color=RED),          # clipped both ends
    box(470, 300, 60, 60, clip=(150, 150, 300, 100), stroke_color=BLUE),          # fully outside the clip
    circle(300, 200, 40, clip=(150, 150, 300, 100))),
    labels=(Label("clip window", 160, 135),))

ROTATED = Page("rotated_90_cropped", size=(600, 400), rotation=90, crop=(20, 30, 380, 570), shapes=(
    Shape(("rect",), (("m", 50, 60), ("l", 200, 60), ("l", 200, 160), ("l", 50, 160), ("h",)), via="rect",
          page_path=(("m", 60, 50), ("l", 60, 200), ("l", 160, 200), ("l", 160, 50), ("h",))),
    Shape(("line",), (("m", 200, 110), ("l", 330, 110)), page_path=(("m", 110, 200), ("l", 110, 330))),
    Shape(("curve",), (("m", 100, 300), ("c", 150, 400, 250, 400, 300, 300)),
          page_path=(("m", 300, 100), ("c", 400, 150, 400, 250, 300, 300))),
    Shape(("line",), (("m", 5, 590), ("l", 390, 590)), page_path=(("m", 590, 5), ("l", 590, 390)))),   # outside crop
    labels=(Label("Rotated", 60, 200),), visible=(30, 20, 570, 380),
    notes="reportlab swaps the MediaBox of rotated pages: user space is 400 x 600 portrait")

CROPPED = Page("cropped", crop=(50, 50, 550, 350), shapes=(
    box(100, 100, 150, 100), seg(250, 150, 400, 150), head((406, 150), (396, 145), (396, 155)),
    box(406, 100, 120, 100),
    box(10, 10, 30, 30, stroke_color=RED),                                          # fully outside the crop box
    seg(0, 380, 600, 380, stroke_color=RED)),                                       # outside the crop box
    labels=(Label("Cropped", 110, 220),), visible=(50, 50, 550, 350))

VECTOR = (ARCHITECTURE, UML, FLOWCHART, ER, NETWORK, CURVES, LAYERS, CLIPPED, ROTATED, CROPPED)

RASTER = (Page("raster_architecture", rasters=(Raster(50, 50, 500, 300, 1),)),
          Page("raster_flowchart", rasters=(Raster(100, 40, 400, 320, 2),)))

MIXED = (
    Page("mixed_annotated_raster", rasters=(Raster(40, 60, 360, 280, 1),), shapes=(
        rounded(420, 280, 150, 60, 10, stroke_color=RED, linewidth=2),
        poly((420, 310), (380, 310), (330, 250), stroke_color=RED, linewidth=2),
        head((326, 245), (327, 257), (336, 250), fill_color=RED),
        box(60, 80, 120, 80, stroke_color=BLUE, linewidth=2, dash=((5, 3), 0))),
        labels=(Label("Bottleneck", 450, 312), Label("Scope", 70, 165))),
    Page("mixed_overlay_connectors", rasters=(Raster(40, 200, 220, 160, 2), Raster(340, 200, 220, 160, 1)), shapes=(
        seg(260, 280, 334, 280, linewidth=2), head((340, 280), (330, 275), (330, 285)),
        box(200, 40, 200, 100, fill=True, fill_color=LIGHT), seg(150, 200, 250, 140), seg(450, 200, 350, 140)),
        labels=(Label("Before", 120, 365), Label("After", 420, 365), Label("Summary", 270, 90))),
)

DOCUMENTS = {"vector": VECTOR, "raster": RASTER, "mixed": MIXED}


# ---------------------------------------------------------------- generation
def raster_png(seed: int, width=480, height=320) -> bytes:
    """A deterministic raster diagram (boxes, lines, text pixels): pixels only, no vector or text layer."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for i in range(3 + seed):
        x = 20 + i * (width - 40) // (3 + seed)
        draw.rectangle((x, 40 + 30 * (i % 2), x + 70, 100 + 30 * (i % 2)), outline="black", width=3)
        draw.text((x + 8, 60 + 30 * (i % 2)), f"N{i}", fill="black")
        if i:
            draw.line((x - 40, 70, x, 70 + 30 * (i % 2)), fill="black", width=2)
    draw.ellipse((width // 2 - 40, height - 120, width // 2 + 40, height - 40), outline="blue", width=3)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=False, compress_level=9)
    return out.getvalue()


def _paint(shape: Shape) -> str:
    return "B*" if shape.stroke and shape.fill else "f*" if shape.fill else "S"


def _ops(shape: Shape) -> str:
    out = []
    for op, *xy in shape.path:
        out.append(" ".join(f"{v:g}" for v in xy) + (" " if xy else "") + op)
    return " ".join(out)


def _draw_shape(c, shape: Shape) -> None:
    c.saveState()
    if shape.clip:
        x, y, w, h = shape.clip
        p = c.beginPath()
        p.rect(x, y, w, h)
        c.clipPath(p, stroke=0, fill=0)
    if shape.alpha is not None:
        c.setStrokeAlpha(shape.alpha)
        c.setFillAlpha(shape.alpha)
    c.setLineWidth(shape.linewidth)
    c.setStrokeColorRGB(*shape.stroke_color)
    c.setFillColorRGB(*shape.fill_color)
    c.setDash(list(shape.dash[0]), shape.dash[1])
    if shape.layer:
        kind, tag = shape.layer
        c._code.append(f"/{tag} <</Name ({tag})>> BDC" if kind == "BDC" else f"/{tag} BMC")
    if shape.via == "rect":
        (_, x0, y0), _, (_, x2, y2), *_ = shape.path
        c.rect(x0, y0, x2 - x0, y2 - y0, stroke=int(shape.stroke), fill=int(shape.fill))
    else:
        c._code.append(f"{_ops(shape)} {_paint(shape)}")
    if shape.layer:
        c._code.append("EMC")
    c.restoreState()


def build(name: str) -> bytes:
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(600, 400), invariant=1)
    for page in DOCUMENTS[name]:
        c.setPageSize(page.size)
        c.setPageRotation(page.rotation)
        c.setCropBox(page.crop)
        for raster in page.rasters:
            c.drawImage(ImageReader(io.BytesIO(raster_png(raster.seed))), raster.x, raster.y, raster.w, raster.h)
        for shape in page.shapes:
            _draw_shape(c, shape)
        for label in page.labels:
            c.saveState()
            c.setFillColorRGB(*BLACK)
            c.setFont("Helvetica", 10)
            c.drawString(label.x, label.y, label.text)
            c.restoreState()
        c.showPage()
    c.save()
    return buffer.getvalue()


def stress(primitives: int = 5000) -> bytes:
    """A dense single-page network (grid of boxes and connectors) for latency and memory measurement only."""
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(1200, 1200), invariant=1)
    c.setLineWidth(0.5)
    n = 0
    side = int((primitives / 3) ** 0.5) + 1
    for i in range(side):
        for j in range(side):
            if n >= primitives:
                break
            x, y = 10 + i * (1180 / side), 10 + j * (1180 / side)
            c.rect(x, y, 8, 6)
            c.line(x + 8, y + 3, x + 1180 / side, y + 3)
            p = c.beginPath()
            p.moveTo(x + 4, y + 6)
            p.curveTo(x + 4, y + 12, x + 10, y + 12, x + 4, y + 1180 / side)
            c.drawPath(p, stroke=1, fill=0)
            n += 3
    c.showPage()
    c.save()
    return buffer.getvalue()
