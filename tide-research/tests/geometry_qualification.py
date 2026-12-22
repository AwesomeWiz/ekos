"""Qualification of document-geometry-v1 against diagram-qualification-corpus-v1 and the PDFium reference.

Shared by tests/test_geometry_qualification.py (assertions) and by running this file directly (measurements):

    python tests/geometry_qualification.py            # prints the JSON metrics report

Ground truth is never the extractor's own output: expected geometry comes from the corpus instructions, and a
second engine (PDFium) is compared independently. Measures per document class (vector-native, raster-only, mixed).
"""

from collections import Counter
import json
import statistics
import sys
import time
import tracemalloc

import diagram_qualification_corpus as Q
import pdfium_reference as P

from document_extraction import geometry as G

REV = "rev-" + "a" * 32
CLASS = {"vector": "vector-native", "raster": "raster-only", "mixed": "mixed"}


def cpt(v) -> int:
    return int(round(v * 100))


def expected_subpaths(page: Q.Page):
    """(shape, kind, ops-with-page-points) per expected primitive, content order. pdfminer paints one primitive
    per subpath, so a multi-subpath shape yields several expected primitives (limitation L-G2)."""
    out = []
    height = page.size[1]
    for shape in page.shapes:
        source = shape.page_path if shape.page_path is not None else shape.path
        flip = shape.page_path is None
        current = []
        subpaths = []
        for op, *xy in source:
            if op == "m" and current:
                subpaths.append(current)
                current = []
            pts = [(cpt(xy[i]), cpt(height - xy[i + 1]) if flip else cpt(xy[i + 1])) for i in range(0, len(xy), 2)]
            current.append((op, pts))
        subpaths.append(current)
        assert len(subpaths) == len(shape.kinds), shape
        out += [(shape, kind, sub) for kind, sub in zip(shape.kinds, subpaths)]
    return out


def _expanded(segments, closed):
    """Comparable user-independent point list: v and y expanded to their implicit control points."""
    pts, current = [], None
    for op, points in segments:
        if op == "v":
            points = [current, *points]
        elif op == "y":
            points = [points[0], points[1], points[1]]
        pts += points
        if points:
            current = points[-1]
    while closed and len(pts) > 1 and pts[-1] == pts[0]:
        pts.pop()
    return pts


def evaluate(name: str, data: bytes | None = None) -> dict:
    data = Q.build(name) if data is None else data
    pages = Q.DOCUMENTS[name]
    geo = G.extract_geometry(data, REV)
    ref = P.read(data)
    m = Counter()
    errors_spec, errors_ref, mismatches = [], [], []
    for n, page in enumerate(pages, start=1):
        prims = [p for p in geo.primitives if p.page == n]
        expected = expected_subpaths(page)
        m["expected_primitives"] += len(expected)
        m["extracted_primitives"] += len(prims)
        for (shape, kind, sub), prim in zip(expected, prims):
            ops = [op for op, _ in sub]
            got_ops = [s.op for s in prim.segments]
            ok_ops = got_ops == ops
            m["segments_expected"] += len(ops)
            m["segments_preserved"] += sum(1 for a, b in zip(got_ops, ops) if a == b) if ok_ops else 0
            m["kind_matches"] += prim.kind == kind
            for segment, (op, pts) in zip(prim.segments, sub):
                control = op in ("c", "v", "y")
                for i, (got, exp) in enumerate(zip(segment.points, pts)):
                    err = max(abs(got[0] - exp[0]), abs(got[1] - exp[1]))
                    errors_spec.append(err)
                    if control and i < len(pts) - 1:
                        m["control_points_expected"] += 1
                        m["control_points_preserved"] += err == 0
            style_ok = (prim.style.stroke == shape.stroke and prim.style.fill == shape.fill
                        and abs((prim.style.linewidth or 0) - shape.linewidth) < 1e-9
                        and all(abs(a - b) < 1e-6 for a, b in zip(prim.style.stroking_color or (), shape.stroke_color))
                        and all(abs(a - b) < 1e-6
                                for a, b in zip(prim.style.non_stroking_color or (), shape.fill_color))
                        and tuple(prim.style.dash[0]) == tuple(shape.dash[0])
                        and prim.style.dash[1] == shape.dash[1])
            m["style_checked"] += 1
            m["style_preserved"] += style_ok
            tag = shape.layer[1] if shape.layer else None
            m["marked_content_checked"] += 1
            m["marked_content_preserved"] += prim.marked_content[0] == tag
            if not (ok_ops and prim.kind == kind and style_ok):
                mismatches.append({"page": page.name, "content_order": prim.provenance.content_order,
                                   "ops": got_ops, "expected_ops": ops, "kind": prim.kind, "expected_kind": kind,
                                   "style_ok": style_ok})
        # PDFium cross-check: one PDFium subpath per extracted primitive, same order, same user-space points.
        pg = geo.pages[n - 1]
        ref_subpaths = [(path, sub) for path in ref[n - 1].paths for sub in path.subpaths]
        m["reference_subpaths"] += len(ref_subpaths)
        for (path, sub), prim in zip(ref_subpaths, prims):
            closed = prim.segments[-1].op == "h"
            ours = [pg.to_user(*p) for p in _expanded([(s.op, list(s.points)) for s in prim.segments], closed)]
            theirs = P.comparable(sub, sub[-1][3] or closed)
            if len(ours) != len(theirs):
                mismatches.append({"page": page.name, "content_order": prim.provenance.content_order,
                                   "reference_points": len(theirs), "points": len(ours)})
                continue
            errors_ref += [max(abs(a[0] - b[0]), abs(a[1] - b[1])) * 100 for a, b in zip(ours, theirs)]
            m["reference_compared"] += 1
            same_style = (path.stroke == prim.style.stroke and (path.fill_mode != 0) == prim.style.fill
                          and abs(path.stroke_width - (prim.style.linewidth or 0)) < 1e-4
                          and (not prim.style.fill or (path.fill_mode == 1) == prim.style.evenodd)
                          and (prim.style.stroking_color is None or      # PDFium stores 8-bit channels
                               all(abs(v * 255 - c) <= 0.5 + 1e-9
                                   for v, c in zip(prim.style.stroking_color, path.stroke_rgba[:3])))
                          and tuple(path.dash[0]) == tuple(float(v) for v in prim.style.dash[0]))
            m["reference_style_agrees"] += same_style
            m["reference_translucent"] += path.stroke_rgba[3] < 255 or path.fill_rgba[3] < 255
            m["reference_clipped"] += path.clip_paths > 0
            m["reference_marked"] += bool(path.marks)
        m["reference_images"] += ref[n - 1].images
        m["expected_images"] += len(page.rasters)
        m["expected_labels"] += len(page.labels)
        texts = [t for t in geo.text if t.page == n]
        m["extracted_text_boxes"] += len(texts)
        if page.rotation == 0:      # text boxes come in the library's reading order: match by content and position
            unused = list(texts)
            for label in page.labels:
                m["labels_compared"] += 1
                match = next((t for t in unused if t.text == label.text and t.bbox[0] == cpt(label.x)
                              and t.bbox[1] < cpt(page.size[1] - label.y) <= t.bbox[3]
                              and t.char_rotations == (0,)), None)
                if match is not None:
                    unused.remove(match)
                    m["labels_exact"] += 1
        else:                       # rotated text: glyphs and orientation only (limitation L-G9)
            m["labels_compared"] += len(page.labels)
            glyphs = sorted("".join(t.text for t in texts).replace("\n", ""))
            m["rotated_labels_glyphs_preserved"] += glyphs == sorted("".join(lb.text for lb in page.labels))
            m["rotated_labels_split_boxes"] += len(texts)
        if page.visible is not None:
            m["visible_checked"] += 1
            m["visible_exact"] += pg.visible == tuple(cpt(v) for v in page.visible)
    census = Counter()
    for pg in geo.pages:
        for op, count, _ in pg.unrepresented:
            census[op] += count
    return {"document": name, "class": CLASS[name], "pages": len(pages), "bytes": len(data),
            "status": geo.status.value, "metrics": dict(sorted(m.items())),
            "max_error_vs_spec_cpt": max(errors_spec, default=0),
            "mean_error_vs_spec_cpt": statistics.fmean(errors_spec) if errors_spec else 0,
            "max_error_vs_pdfium_cpt": round(max(errors_ref, default=0), 4),
            "points_vs_spec": len(errors_spec), "points_vs_pdfium": len(errors_ref),
            "unrepresented": dict(sorted(census.items())), "mismatches": mismatches, "digest": geo.digest}


def performance(data: bytes, runs: int = 5) -> dict:
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        G.extract_geometry(data, REV)
        times.append(time.perf_counter() - start)
    tracemalloc.start()
    result = G.extract_geometry(data, REV)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"median_ms": round(statistics.median(times) * 1000, 1), "min_ms": round(min(times) * 1000, 1),
            "max_ms": round(max(times) * 1000, 1), "peak_python_mib": round(peak / 2 ** 20, 2),
            "primitives": len(result.primitives), "pages": result.page_count}


def report() -> dict:
    out = {"corpus": Q.CORPUS_VERSION, "extractor": G.geometry_identity().to_json(), "documents": []}
    for name in Q.DOCUMENTS:
        data = Q.build(name)
        entry = evaluate(name, data)
        entry["determinism"] = G.extract_geometry(data, REV).digest == entry["digest"]
        entry["performance"] = performance(data)
        out["documents"].append(entry)
    out["stress"] = performance(Q.stress(), runs=3)
    return out


if __name__ == "__main__":
    json.dump(report(), sys.stdout, indent=1)
