"""Geometric diagram fixture corpus ``diagram-corpus-v0`` (generated PDFs; no binaries committed).

Research preparation for hybrid geometric-semantic diagram work. Separate from every frozen AT01 fixture and
historical expectation. The ``truth`` of each page is the geometry the generator drew (what a geometric
extractor could recover), NOT a semantic interpretation and not an accuracy target.
"""

import io

VERSION = "diagram-corpus-v0"


def _arrow(c, x0, y0, x1, y1, head=8):
    import math
    c.line(x0, y0, x1, y1)
    angle = math.atan2(y1 - y0, x1 - x0)
    for side in (-1, 1):
        a = angle + math.pi + side * math.radians(25)
        c.line(x1, y1, x1 + head * math.cos(a), y1 + head * math.sin(a))


def _box(c, x, y, w, h, label=None, fill=None):
    if fill is not None:
        c.setFillColorRGB(*fill)
    c.rect(x, y, w, h, stroke=1, fill=1 if fill is not None else 0)
    c.setFillColorRGB(0, 0, 0)
    if label:
        c.drawString(x + 6, y + h / 2 - 4, label)


PAGES = {
    "architecture": "three service boxes, a database, labelled arrows between them",
    "flowchart": "start, decision diamond (path), two branches, end",
    "crossing_connectors": "two connectors that cross without connecting",
    "ambiguous_connectors": "a connector ending near, but not touching, two boxes",
    "nested_boxes": "a container box holding two inner boxes",
    "separate_labels": "boxes whose labels are placed outside the shapes",
    "repeated_shapes": "a row of six identical boxes",
}


def build() -> tuple[bytes, dict]:
    """The corpus PDF (one page per entry of PAGES, in order) and the generator's geometric truth."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4, invariant=1)
    truth = {}

    def page(name, draw, **facts):
        c.setFont("Helvetica", 10)
        draw()
        truth[name] = facts
        c.showPage()

    def architecture():
        _box(c, 60, 700, 110, 40, "web", fill=(0.85, 0.9, 1))
        _box(c, 240, 700, 110, 40, "api", fill=(0.85, 0.9, 1))
        _box(c, 420, 700, 110, 40, "worker", fill=(0.85, 0.9, 1))
        _box(c, 240, 560, 110, 40, "database")
        _arrow(c, 170, 720, 240, 720)
        _arrow(c, 350, 720, 420, 720)
        _arrow(c, 295, 700, 295, 600)
        c.drawString(180, 726, "HTTPS")
        c.drawString(300, 650, "SQL")
    page("architecture", architecture, boxes=4, arrows=3, arrowheads=3, filled_boxes=3, labels=6)

    def flowchart():
        _box(c, 250, 760, 100, 30, "start")
        _arrow(c, 300, 760, 300, 710)
        p = c.beginPath()
        p.moveTo(300, 710); p.lineTo(350, 670); p.lineTo(300, 630); p.lineTo(250, 670); p.close()
        c.drawPath(p, stroke=1, fill=0)
        c.drawString(285, 666, "ok?")
        _arrow(c, 350, 670, 430, 670)
        _arrow(c, 250, 670, 170, 670)
        _box(c, 430, 655, 90, 30, "yes")
        _box(c, 80, 655, 90, 30, "no")
    page("flowchart", flowchart, boxes=3, diamonds=1, arrows=3, arrowheads=3, labels=4)

    def crossing():
        _box(c, 60, 700, 80, 40, "A"); _box(c, 440, 700, 80, 40, "B")
        _box(c, 60, 500, 80, 40, "C"); _box(c, 440, 500, 80, 40, "D")
        _arrow(c, 140, 720, 440, 520)       # A -> D
        _arrow(c, 140, 520, 440, 720)       # C -> B (crosses A -> D, not connected)
    page("crossing_connectors", crossing, boxes=4, arrows=2, crossings=1, connected_at_crossing=False)

    def ambiguous():
        _box(c, 100, 600, 80, 40, "left"); _box(c, 400, 600, 80, 40, "right")
        _arrow(c, 290, 760, 290, 645)       # stops 5pt above the gap between both boxes
    page("ambiguous_connectors", ambiguous, boxes=2, arrows=1, touching_endpoints=0)

    def nested():
        _box(c, 80, 450, 400, 300)
        c.drawString(90, 735, "cluster")
        _box(c, 110, 500, 140, 80, "inner-1"); _box(c, 300, 500, 140, 80, "inner-2")
        _arrow(c, 250, 540, 300, 540)
    page("nested_boxes", nested, boxes=3, nesting_depth=2, arrows=1)

    def labels():
        for i, name in enumerate(("ingest", "store", "serve")):
            _box(c, 80 + i * 160, 650, 90, 40)
            c.drawString(80 + i * 160, 630, name)       # label below the box, not inside it
    page("separate_labels", labels, boxes=3, labels_outside=3)

    def repeated():
        for i in range(6):
            _box(c, 50 + i * 85, 650, 60, 40)
    page("repeated_shapes", repeated, boxes=6, identical=True)

    c.save()
    assert list(truth) == list(PAGES)
    return out.getvalue(), truth
