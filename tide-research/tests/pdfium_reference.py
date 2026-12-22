"""Independent reference reader: PDFium (pypdfium2), a different PDF engine from the extractor's pdfminer/pdfplumber.

Used only by tests and the qualification script, as a second source of physical geometry next to the corpus
instructions. Reports path objects in PDF user space (object and form matrices applied), in content order,
with PDFium's own style, opacity, clipping and marked-content facts. Nothing here is imported by production code.
"""

import ctypes
from dataclasses import dataclass

MOVETO, LINETO, BEZIERTO = 2, 0, 1


@dataclass(frozen=True)
class RefPath:
    subpaths: tuple          # per subpath: tuple of (segment type, x, y, close) in user space
    stroke: bool
    fill_mode: int           # 0 none, 1 alternate (even-odd), 2 winding
    stroke_width: float
    stroke_rgba: tuple
    fill_rgba: tuple
    dash: tuple              # (array, phase)
    clip_paths: int          # number of clip paths PDFium attaches to the object
    marks: tuple             # marked-content names, outermost first
    in_form: bool


@dataclass(frozen=True)
class RefPage:
    rotation: int
    paths: tuple
    images: int
    texts: int
    shadings: int


def _mul(m, n):
    """m then n (row-vector convention used by PDF matrices)."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F)


def _matrix(R, obj):
    m = R.FS_MATRIX()
    R.FPDFPageObj_GetMatrix(obj, m)
    return (m.a, m.b, m.c, m.d, m.e, m.f)


def _path(R, obj, outer, in_form) -> RefPath:
    a, b, c, d, e, f = _mul(_matrix(R, obj), outer)
    subpaths, current = [], []
    for i in range(R.FPDFPath_CountSegments(obj)):
        seg = R.FPDFPath_GetPathSegment(obj, i)
        x, y = ctypes.c_float(), ctypes.c_float()
        R.FPDFPathSegment_GetPoint(seg, x, y)
        kind = R.FPDFPathSegment_GetType(seg)
        point = (kind, a * x.value + c * y.value + e, b * x.value + d * y.value + f,
                 bool(R.FPDFPathSegment_GetClose(seg)))
        if kind == MOVETO and current:
            subpaths.append(tuple(current))
            current = []
        current.append(point)
    if current:
        subpaths.append(tuple(current))
    width = ctypes.c_float()
    R.FPDFPageObj_GetStrokeWidth(obj, width)

    def rgba(getter):
        channels = [ctypes.c_uint() for _ in range(4)]
        getter(obj, *channels)
        return tuple(ch.value for ch in channels)

    fill_mode, stroke = ctypes.c_int(), ctypes.c_int()
    R.FPDFPath_GetDrawMode(obj, fill_mode, stroke)
    count = R.FPDFPageObj_GetDashCount(obj)
    array = (ctypes.c_float * max(count, 1))()
    if count:
        R.FPDFPageObj_GetDashArray(obj, array, count)
    phase = ctypes.c_float()
    R.FPDFPageObj_GetDashPhase(obj, phase)
    clip = R.FPDFPageObj_GetClipPath(obj)
    marks = []
    for i in range(R.FPDFPageObj_CountMarks(obj)):
        mark = R.FPDFPageObj_GetMark(obj, i)
        size = ctypes.c_ulong()
        R.FPDFPageObjMark_GetName(mark, None, 0, size)
        buffer = (ctypes.c_ushort * (size.value // 2 + 1))()
        R.FPDFPageObjMark_GetName(mark, buffer, size.value, size)
        marks.append(bytes(buffer)[:max(size.value - 2, 0)].decode("utf-16-le"))
    return RefPath(tuple(subpaths), bool(stroke.value), fill_mode.value, width.value,
                   rgba(R.FPDFPageObj_GetStrokeColor), rgba(R.FPDFPageObj_GetFillColor),
                   (tuple(round(array[i], 4) for i in range(count)), round(phase.value, 4)),
                   0 if not clip else max(R.FPDFClipPath_CountPaths(clip), 0), tuple(marks), in_form)


def read(data: bytes) -> list[RefPage]:
    import pypdfium2 as pdfium
    import pypdfium2.raw as R

    doc = pdfium.PdfDocument(data)
    pages = []
    try:
        for page in doc:
            counts = {"paths": [], R.FPDF_PAGEOBJ_IMAGE: 0, R.FPDF_PAGEOBJ_TEXT: 0, R.FPDF_PAGEOBJ_SHADING: 0}

            def visit(obj, outer, in_form):
                kind = R.FPDFPageObj_GetType(obj)
                if kind == R.FPDF_PAGEOBJ_PATH:
                    counts["paths"].append(_path(R, obj, outer, in_form))
                elif kind == R.FPDF_PAGEOBJ_FORM:
                    inner = _mul(_matrix(R, obj), outer)
                    for i in range(R.FPDFFormObj_CountObjects(obj)):
                        visit(R.FPDFFormObj_GetObject(obj, i), inner, True)
                elif kind in counts:
                    counts[kind] += 1

            for i in range(R.FPDFPage_CountObjects(page.raw)):
                visit(R.FPDFPage_GetObject(page.raw, i), (1, 0, 0, 1, 0, 0), False)
            pages.append(RefPage(page.get_rotation(), tuple(counts["paths"]), counts[R.FPDF_PAGEOBJ_IMAGE],
                                 counts[R.FPDF_PAGEOBJ_TEXT], counts[R.FPDF_PAGEOBJ_SHADING]))
            page.close()
    finally:
        doc.close()
    return pages


def comparable(subpath, closed: bool) -> list[tuple[float, float]]:
    """Points of one subpath with trailing returns to the start dropped when the subpath is closed."""
    points = [(x, y) for _, x, y, _ in subpath]
    while closed and len(points) > 1 and abs(points[-1][0] - points[0][0]) < 1e-3 \
            and abs(points[-1][1] - points[0][1]) < 1e-3:
        points.pop()
    return points
