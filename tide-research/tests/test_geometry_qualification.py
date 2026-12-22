"""Qualification of document-geometry-v1 (extractor 1.1.0) on diagram-qualification-corpus-v1 (generated, not real).

Two independent references: the corpus instructions (hand-specified physical geometry) and PDFium. Vector-native,
raster-only and mixed documents are asserted separately. No semantic graph accuracy is claimed or measured.
"""

import pytest

pytest.importorskip("pdfplumber")
pytest.importorskip("reportlab")
pytest.importorskip("pypdfium2")
pytest.importorskip("PIL")

import diagram_qualification_corpus as Q  # noqa: E402
import geometry_qualification as GQ  # noqa: E402
import pdfium_reference as P  # noqa: E402

from document_extraction import geometry as G  # noqa: E402
from document_extraction.model import EvidenceKind  # noqa: E402
from document_extraction.pdf import extract  # noqa: E402


@pytest.fixture(scope="module")
def built():
    return {name: Q.build(name) for name in Q.DOCUMENTS}


@pytest.fixture(scope="module")
def results(built):
    return {name: GQ.evaluate(name, data) for name, data in built.items()}


@pytest.fixture(scope="module")
def vector_geo(built):
    return G.extract_geometry(built["vector"], GQ.REV)


def test_documents_are_reproducible(built):
    for name, data in built.items():
        assert Q.build(name) == data, name


@pytest.mark.parametrize("name", ["vector", "mixed"])
def test_vector_geometry_matches_both_independent_references(results, name):
    r = results[name]
    m = r["metrics"]
    assert r["status"] == "complete" and r["mismatches"] == []
    assert m["extracted_primitives"] == m["expected_primitives"] == m["reference_subpaths"] == m["reference_compared"]
    assert m["kind_matches"] == m["expected_primitives"]
    assert m["segments_preserved"] == m["segments_expected"]
    assert m["control_points_preserved"] == m["control_points_expected"] > 0
    assert m["style_preserved"] == m["style_checked"] == m["reference_style_agrees"]
    assert m["marked_content_preserved"] == m["marked_content_checked"]
    assert r["max_error_vs_spec_cpt"] == 0
    assert r["max_error_vs_pdfium_cpt"] < 0.01                    # PDFium stores single-precision floats
    assert m["reference_images"] == m["expected_images"]


def test_vector_document_counts(results):
    m = results["vector"]["metrics"]
    assert (m["expected_primitives"], m["segments_expected"], m["control_points_expected"]) == (104, 388, 94)
    assert m["labels_exact"] == m["labels_compared"] - 1               # the one rotated label (L-G9)
    assert m["rotated_labels_glyphs_preserved"] == 1 and m["rotated_labels_split_boxes"] == 4


def test_raster_only_documents_yield_no_geometry_and_say_why(built, results):
    r = results["raster"]
    m = r["metrics"]
    assert m["extracted_primitives"] == m["extracted_text_boxes"] == 0
    assert m["reference_images"] == m["expected_images"] == 2 and m["reference_subpaths"] == 0
    assert r["unrepresented"] == {"Do": 2}                              # the image is reported, not interpreted
    v1 = extract(built["raster"], "ext-" + "b" * 32)
    assert sum(1 for it in v1.items if it.kind is EvidenceKind.IMAGE) == 2


def test_opacity_and_clipping_seen_by_pdfium_are_not_claimed_by_the_extractor(results, vector_geo):
    m = results["vector"]["metrics"]
    assert m["reference_translucent"] == 2 and m["reference_clipped"] == 3
    document = vector_geo.to_json()
    for prim in document["primitives"]:
        assert not {"opacity", "alpha", "clip", "clip_path"} & (set(prim) | set(prim["style"]))
    pages = {p.page: p for p in vector_geo.pages}
    layers = next(i for i, p in enumerate(Q.VECTOR, 1) if p.name == "overlap_translucency_layers")
    clipped = next(i for i, p in enumerate(Q.VECTOR, 1) if p.name == "clipped_paths")
    assert {op for op, _, _ in pages[layers].unrepresented} >= {"gs", "BMC", "BDC"}
    assert {op for op, _, _ in pages[clipped].unrepresented} == {"W*"}
    # The shape lying wholly outside the clip window is invisible when rendered, and is still reported.
    outside = [p for p in vector_geo.primitives if p.page == clipped][2]
    assert outside.bbox == (47000, 4000, 53000, 10000)


def test_marked_content_tags_agree_with_pdfium(built, vector_geo):
    ref = P.read(built["vector"])
    n = next(i for i, p in enumerate(Q.VECTOR, 1) if p.name == "overlap_translucency_layers")
    ours = [p.marked_content[0] for p in vector_geo.primitives if p.page == n]
    theirs = [(path.marks[-1] if path.marks else None) for path in ref[n - 1].paths]
    assert ours == theirs and {"Background", "OC"} <= set(ours)


def test_crop_box_and_visible_area_on_plain_and_rotated_pages(vector_geo):
    by_name = {p.name: vector_geo.pages[i] for i, p in enumerate(Q.VECTOR)}
    cropped, rotated = by_name["cropped"], by_name["rotated_90_cropped"]
    assert cropped.cropbox == (5000, 5000, 55000, 35000) and cropped.visible == (5000, 5000, 55000, 35000)
    assert rotated.cropbox == (2000, 3000, 38000, 57000) and rotated.visible == (3000, 2000, 57000, 38000)
    assert by_name["software_architecture"].cropbox is None
    assert by_name["software_architecture"].visible == (0, 0, 60000, 40000)
    # Geometry outside the visible area is preserved, not dropped or clamped.
    n = next(i for i, p in enumerate(Q.VECTOR, 1) if p.name == "cropped")
    outside = [p for p in vector_geo.primitives if p.page == n][4]
    v = cropped.visible
    assert outside.bbox[2] < v[0] or outside.bbox[1] > v[3]


def test_tight_bounds_on_extracted_primitives(vector_geo):
    for prim in vector_geo.primitives:
        t, b, h = prim.tight, prim.bbox, prim.hull
        assert h[0] <= t[0] <= b[0] and h[1] <= t[1] <= b[1] and b[2] <= t[2] <= h[2] and b[3] <= t[3] <= h[3]
        if prim.kind != "curve" or all(s.op in "mlh" for s in prim.segments):
            assert t == h
    n = next(i for i, p in enumerate(Q.VECTOR, 1) if p.name == "complex_curves")
    s_curve, loop = [p for p in vector_geo.primitives if p.page == n][:2]
    assert s_curve.hull == (4000, 2000, 40000, 18000) and s_curve.tight[1] > 2000 and s_curve.tight[3] < 18000
    assert loop.tight[2] < loop.hull[2]                              # the loop's extreme control point is not reached
    # Circles and rounded corners keep their control points on the bounding square: tight equals hull there.
    network = next(i for i, p in enumerate(Q.VECTOR, 1) if p.name == "network")
    router = [p for p in vector_geo.primitives if p.page == network][1]
    assert router.tight == router.hull == (13000, 20000, 17000, 24000)
    assert all(p.to_json()["derived"]["tight_bbox"] == list(p.tight) for p in vector_geo.primitives)


def test_multi_subpath_path_is_split_into_primitives(built, vector_geo):
    """Limitation L-G2, measured: PDFium keeps one path object; pdfminer paints one primitive per subpath."""
    n = next(i for i, p in enumerate(Q.VECTOR, 1) if p.name == "network")
    ref = P.read(built["vector"])[n - 1]
    assert sum(1 for path in ref.paths if len(path.subpaths) == 2) == 1
    assert len([p for p in vector_geo.primitives if p.page == n]) == len(ref.paths) + 1


def test_identity_is_deterministic_per_document(built, results):
    for name, data in built.items():
        assert G.extract_geometry(data, GQ.REV).digest == results[name]["digest"]


def test_page_identity_links_to_the_v1_page_locator(built):
    v1 = extract(built["vector"], "ext-" + "c" * 32)
    pages = {it.page: it.locator for it in v1.items if it.kind is EvidenceKind.PAGE}
    assert all(G.v1_locator("ext-" + "c" * 32, ("page", n)) == loc for n, loc in pages.items())


def test_proposed_geometry_resources_cannot_collide_with_v1_resources(built, vector_geo):
    """Authorization proposal check (not wired): <parent_resource>#<gex|prm|gtx id> beside v1's #<loc id>."""
    from document_extraction.model import DocumentRef

    ref = DocumentRef("tenant-a", "drive:main", "diagram.pdf")
    v1 = extract(built["vector"], "ext-" + "c" * 32)
    v1_resources = {f"{ref.parent_resource}#{it.locator}" for it in v1.items}
    ids = [vector_geo.extraction_id] + [p.id for p in vector_geo.primitives] + [t.id for t in vector_geo.text]
    proposed = {f"{ref.parent_resource}#{i}" for i in ids}
    assert len(proposed) == len(ids) and not proposed & v1_resources
    assert all(r.count("#") == 1 and r.startswith(ref.parent_resource + "#") for r in proposed)
    assert {r.split("#")[1][:4] for r in proposed} == {"gex-", "prm-", "gtx-"}
    assert {r.split("#")[1][:4] for r in v1_resources} == {"loc-"}
