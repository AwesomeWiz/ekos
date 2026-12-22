"""document-geometry-v1 against diagram-geometry-corpus-v1: preserved primitives, page coordinates, rotation,
text geometry, v1 compatibility, deterministic identity, unrepresented operations and declared limitations.

Expected values come from the corpus instructions (tests/diagram_geometry_corpus.py), not from the extractor.
"""

import json

import pytest

pytest.importorskip("pdfplumber")
pytest.importorskip("reportlab")

import diagram_geometry_corpus as C  # noqa: E402

from document_extraction import geometry as G  # noqa: E402
from document_extraction.model import EvidenceKind, ExtractionStatus  # noqa: E402
from document_extraction.pdf import EXTRACTOR_NAME, EXTRACTOR_VERSION, Limits, extract, extractor_identity  # noqa: E402

REV = "rev-" + "1" * 32
OTHER_REV = "rev-" + "2" * 32
V1_EXTRACTION = "ext-" + "3" * 32


@pytest.fixture(scope="module")
def data() -> bytes:
    return C.build()


@pytest.fixture(scope="module")
def geo(data) -> G.GeometryExtraction:
    return G.extract_geometry(data, REV)


def cpt(v) -> int:
    return int(round(v * 100))


def expected_points(page: C.Page, shape: C.Shape) -> list[tuple[str, list[tuple[int, int]]]]:
    """The test's own transform: unrotated pages are y-flipped user space; rotated pages are hand-written."""
    if shape.page_path is not None:
        return [(op, [(cpt(xy[i]), cpt(xy[i + 1])) for i in range(0, len(xy), 2)]) for op, *xy in shape.page_path]
    height = page.size[1]
    return [(op, [(cpt(xy[i]), cpt(height - xy[i + 1])) for i in range(0, len(xy), 2)]) for op, *xy in shape.path]


def on_page(geo, n):
    return [p for p in geo.primitives if p.page == n]


def test_corpus_bytes_are_reproducible(data):
    assert C.build() == data


def test_extraction_is_complete_over_the_corpus(geo):
    assert geo.status is ExtractionStatus.COMPLETE and not geo.failures
    assert geo.page_count == len(C.PAGES) == len(geo.pages)


def test_every_specified_primitive_is_preserved_with_exact_coordinates(geo):
    worst = 0
    for n, page in enumerate(C.PAGES, start=1):
        got = on_page(geo, n)
        assert len(got) == len(page.shapes), page.name
        for shape, prim in zip(page.shapes, got):
            assert prim.kind == shape.kind, (page.name, shape)
            expected = expected_points(page, shape)
            assert [s.op for s in prim.segments] == [op for op, _ in expected], (page.name, shape)
            for segment, (_, points) in zip(prim.segments, expected):
                assert len(segment.points) == len(points)
                for (x, y), (ex, ey) in zip(segment.points, points):
                    worst = max(worst, abs(x - ex), abs(y - ey))
            assert prim.provenance.source_shape == "".join(op for op, _ in expected)
    assert worst == 0, f"max coordinate error {worst} cpt"


def test_style_is_preserved_per_primitive(geo):
    for n, page in enumerate(C.PAGES, start=1):
        for shape, prim in zip(page.shapes, on_page(geo, n)):
            if shape.via == "form":
                continue
            style = prim.style
            assert (style.stroke, style.fill) == (shape.stroke, shape.fill), (page.name, shape)
            assert style.linewidth == pytest.approx(shape.linewidth)
            assert style.stroking_color == pytest.approx(shape.stroke_color)
            assert style.non_stroking_color == pytest.approx(shape.fill_color)
            assert style.dash[0] == pytest.approx(shape.dash[0]) and style.dash[1] == shape.dash[1]
            if shape.fill:
                assert style.evenodd is True            # reportlab paints fills with the even-odd rule


def test_curve_control_points_are_kept_and_the_hull_encloses_them(geo):
    page = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "curved_connectors")
    connector = on_page(geo, page)[2]
    assert connector.segments[1].op == "c" and connector.segments[1].points == ((20000, 8000), (20000, 22000),
                                                                                 (31000, 22000))
    # The library box spans on-curve points only; the hull spans the control points too.
    s_curve = on_page(geo, page)[3]
    assert s_curve.bbox == (5000, 27000, 25000, 27000)
    assert s_curve.hull == (5000, 22000, 25000, 32000)
    for prim in geo.primitives:
        assert prim.hull[0] <= prim.bbox[0] and prim.hull[1] <= prim.bbox[1]
        assert prim.hull[2] >= prim.bbox[2] and prim.hull[3] >= prim.bbox[3]
        if prim.kind in ("line", "rect"):
            assert prim.hull == prim.bbox


def test_v_and_y_operators_are_not_normalized_to_c(geo):
    page = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "curved_connectors")
    v, y = on_page(geo, page)[4:6]
    assert [s.op for s in v.segments] == ["m", "v"] and len(v.segments[1].points) == 2
    assert [s.op for s in y.segments] == ["m", "y"] and len(y.segments[1].points) == 2


def test_a_square_drawn_with_four_lines_is_classified_rect_but_its_source_shape_is_kept(geo):
    page = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "nested_boxes")
    square = on_page(geo, page)[3]
    assert square.kind == "rect" and square.provenance.source_shape == "mllll" and square.closed


def test_page_rotation_size_mediabox_and_coordinate_map(geo):
    for n, page in enumerate(C.PAGES, start=1):
        pg = geo.pages[n - 1]
        assert pg.rotation == page.rotation
        assert (pg.width, pg.height) == (cpt(page.displayed[0]), cpt(page.displayed[1]))
        for shape, prim in zip(page.shapes, on_page(geo, n)):
            for (op, *xy), segment in zip(shape.path, prim.segments):
                for i, point in zip(range(0, len(xy), 2), segment.points):
                    assert pg.to_page(xy[i], xy[i + 1]) == point
                    assert pg.to_user(*point) == pytest.approx((xy[i], xy[i + 1]))
    rotated = {p.rotation: p for p in geo.pages if p.rotation}
    assert rotated[90].mediabox == rotated[270].mediabox == (0, 0, 30000, 40000)   # user space is portrait
    assert rotated[90].user_to_page == (0, 1, 1, 0, 0, 0)
    assert rotated[270].user_to_page == (0, -1, -1, 0, 40000, 30000)


def test_text_bounds_orientation_and_repeated_labels(geo):
    for n, page in enumerate(C.PAGES, start=1):
        texts = [t for t in geo.text if t.page == n]
        assert len(texts) == len(page.labels), page.name
        for label, text in zip(page.labels, texts):
            assert text.char_rotations == (label.rotation,)
            assert text.char_count == len(label.text)
            assert text.box_class == "LTTextBoxHorizontal"
            if label.rotation == 0:
                assert text.text == label.text and text.upright_chars == len(label.text)
                assert text.bbox[0] == cpt(label.x)
                assert text.bbox[1] < cpt(page.size[1] - label.y) <= text.bbox[3]
            else:
                assert text.upright_chars == 0
    labels = [t for t in geo.text if t.text == "Node"]
    assert len(labels) == 3 and len({t.id for t in labels}) == 3 and len({t.bbox for t in labels}) == 3


def test_rotated_text_is_split_into_lines_and_reversed_at_270_degrees(geo):
    """Known limitation (library layout, detect_vertical off): recorded, not corrected."""
    by_rotation = {t.char_rotations: t.text for t in geo.text if t.char_rotations != (0,)}
    assert by_rotation[(270,)] == "\n".join("Rotated")
    assert by_rotation[(90,)] == "\n".join(reversed("Rotated"))


def test_groups_and_text_paths_match_v1_evidence_exactly(data, geo):
    v1 = extract(data, V1_EXTRACTION)
    regions = {it.path: it for it in v1.items if it.kind is EvidenceKind.DRAWING_REGION}
    tables = {it.path for it in v1.items if it.kind is EvidenceKind.TABLE}
    blocks = {it.path: it for it in v1.items if it.kind is EvidenceKind.TEXT_BLOCK}
    groups = {g.path: (pg, g) for pg in geo.pages for g in pg.groups}
    assert set(groups) == set(regions)
    for path, (pg, group) in groups.items():
        item = regions[path]
        assert item.content["primitives"] == dict(group.counts)
        clamp = lambda v, hi: min(max(v, 0), hi)   # noqa: E731
        x0, top, x1, bottom = group.bbox
        r = item.region
        assert (r.x0, r.top, r.x1, r.bottom) == (clamp(x0, pg.width), clamp(top, pg.height),
                                                 clamp(x1, pg.width), clamp(bottom, pg.height))
        assert G.v1_locator(V1_EXTRACTION, path) == item.locator
        assert set(group.members) == {p.id for p in geo.primitives if p.group == path}
    assert {p.group for p in geo.primitives if p.group[2] == "table"} == tables
    assert {t.v1_path for t in geo.text if t.v1_path} == set(blocks)
    for t in geo.text:
        if t.v1_path:
            assert blocks[t.v1_path].content["text"] == t.text
            assert G.v1_locator(V1_EXTRACTION, t.v1_path) == blocks[t.v1_path].locator
    for n, page in enumerate(C.PAGES, start=1):
        if page.groups is not None:
            assert len(geo.pages[n - 1].groups) == page.groups, page.name
        assert sum(1 for p in tables if p[1] == n) == page.tables, page.name


def test_crossing_connectors_stay_two_unsplit_lines_without_an_added_junction(geo):
    page = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "crossing_no_junction")
    a, b, other = on_page(geo, page)
    assert a.points == ((5000, 25000), (25000, 5000)) and b.points == ((5000, 5000), (25000, 25000))
    assert a.group == b.group != other.group          # proximity grouping only: a crossing is not a connection
    assert all(p.kind == "line" for p in (a, b, other))


def test_an_explicit_junction_is_its_own_closed_filled_primitive(geo):
    page = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "explicit_junction")
    horizontal, vertical, dot = on_page(geo, page)
    assert dot.kind == "curve" and dot.closed and dot.style.fill and not dot.style.stroke
    assert [s.op for s in dot.segments] == ["m", "c", "c", "c", "c", "h"]
    assert dot.hull == (14600, 14600, 15400, 15400)
    assert horizontal.points[0] == (5000, 15000) and vertical.points == ((15000, 15000), (15000, 5000))


def test_touching_and_nested_shapes_stay_distinct_primitives(geo):
    nested = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "nested_boxes")
    boxes = on_page(geo, nested)[:3]
    assert len({p.id for p in boxes}) == 3 and len({p.bbox for p in boxes}) == 3
    assert len({p.group for p in boxes}) == 1          # containment is reported as co-location only
    touching = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "touching_independent")
    left, right, alone = on_page(geo, touching)
    assert left.bbox[2] == right.bbox[0] and left.id != right.id
    # Known limitation: the library's table finder reads two touching filled boxes as a table.
    assert left.group == right.group == ("page", touching, "table", 0) and alone.group[2] == "drawing"


def test_arrowhead_geometry_is_raw_and_carries_no_direction(geo):
    page = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "bidirectional")
    shaft, right, left = on_page(geo, page)
    assert right.closed and left.closed and right.style.fill and left.style.fill
    assert right.points[0] == shaft.points[1] and left.points[0] == shaft.points[0]
    arrows = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "arrowheads")
    chevron = on_page(geo, arrows)[3]
    assert chevron.kind == "curve" and not chevron.closed and chevron.provenance.source_shape == "mll"
    barbed = on_page(geo, arrows)[5]
    assert barbed.kind == "curve" and barbed.provenance.source_shape == "mlllh"
    banned = {"direction", "arrow", "arrowhead", "source", "target", "connects", "connected_to", "label",
              "labels", "relationship", "relationships", "semantic", "head", "tail"}

    def keys(value):
        if isinstance(value, dict):
            for k, v in value.items():
                yield k
                yield from keys(v)
        elif isinstance(value, list):
            for v in value:
                yield from keys(v)

    document = geo.to_json()
    assert not banned & set(keys(document))
    assert all(p["interpretation"] is None for p in document["primitives"])
    assert all(t["linked_shapes"] is None for t in document["text"])


def test_unrepresented_operations_are_reported_and_clipping_is_not_applied(geo):
    n = next(i for i, p in enumerate(C.PAGES, 1) if p.name == "unrepresented_operations")
    pg = geo.pages[n - 1]
    assert {op for op, _, _ in pg.unrepresented} == set(C.PAGES[n - 1].unrepresented)
    assert dict((op, count) for op, count, _ in pg.unrepresented)["Do"] == 2
    clipped, dashed, form_a, form_b = on_page(geo, n)
    assert clipped.bbox == (18000, 17000, 28000, 27000)          # full rectangle; the 60 pt clip is not applied
    assert dashed.style.dash == ((6, 3), 2) and dashed.style.linewidth == 4
    assert form_a.provenance.figures == form_b.provenance.figures and len(form_a.provenance.figures) == 1
    assert form_a.segments != form_b.segments                     # same form, placed twice: two primitives
    for other in geo.pages:
        if other.page != n:
            assert not {op for op, _, _ in other.unrepresented} & {"sh", "W", "W*", "Do"}


def test_identity_is_deterministic_structural_and_revision_bound(data, geo):
    again = G.extract_geometry(data, REV)
    assert again.digest == geo.digest and json.dumps(again.to_json()) == json.dumps(geo.to_json())
    ids = [p.id for p in geo.primitives] + [t.id for t in geo.text]
    assert len(ids) == len(set(ids))
    assert all(p.id == G.primitive_id(geo.extraction_id, p.page, p.provenance.content_order) for p in geo.primitives)
    other = G.extract_geometry(data, OTHER_REV)
    assert other.extraction_id != geo.extraction_id
    assert not set(ids) & ({p.id for p in other.primitives} | {t.id for t in other.text})
    assert [p.to_json()["segments"] for p in other.primitives] == [p.to_json()["segments"] for p in geo.primitives]
    narrower = G.extract_geometry(data, REV, Limits(max_items=19_999))
    assert narrower.extraction_id != geo.extraction_id               # the extractor identity includes its limits
    assert geo.revision_sha256 == G.hashlib.sha256(data).hexdigest()
    for p in geo.primitives:
        assert p.provenance.revision_id == REV and p.provenance.extraction_id == geo.extraction_id


def test_v1_extractor_identity_and_output_shape_are_unchanged(data):
    identity = extractor_identity()
    assert (identity.name, identity.version) == (EXTRACTOR_NAME, EXTRACTOR_VERSION) == ("aekos-pdf-extractor", "1.0.0")
    v1 = extract(data, V1_EXTRACTION)
    for item in v1.items:
        if item.kind is EvidenceKind.DRAWING_REGION:
            assert set(item.content) == {"primitives", "interpretation"}
    assert G.geometry_identity().name != identity.name


def test_input_validation_and_failure_reporting(data):
    with pytest.raises(ValueError):
        G.extract_geometry(data, "not-a-revision")
    with pytest.raises(ValueError):
        G.extract_geometry(data, REV, expected_sha256="0" * 64)
    assert G.extract_geometry(data, REV, expected_sha256=G.hashlib.sha256(data).hexdigest()).status \
        is ExtractionStatus.COMPLETE
    broken = G.extract_geometry(b"%PDF-1.4 not really", REV)
    assert broken.status is ExtractionStatus.FAILED and broken.failures[0].code == "unreadable"
    huge = G.extract_geometry(data, REV, Limits(max_bytes=10))
    assert huge.status is ExtractionStatus.FAILED and huge.failures[0].code == "too_large"
    limited = G.extract_geometry(data, REV, Limits(max_items=12))
    assert limited.status is ExtractionStatus.PARTIAL and limited.failures[-1].code == "item_limit"
    assert len(limited.primitives) + len(limited.text) <= 12
    paged = G.extract_geometry(data, REV, Limits(max_pages=2))
    assert paged.status is ExtractionStatus.PARTIAL and len(paged.pages) == 2
