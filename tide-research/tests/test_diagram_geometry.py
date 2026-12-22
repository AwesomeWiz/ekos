"""Geometric metadata assessment on ``diagram-corpus-v0`` (research preparation, secondary task).

Measures what the CURRENT extractor preserves for vector drawings and what the PDF library exposes but the
extractor discards. These are measurements of present behaviour, not accuracy claims and not diagram
understanding; nothing here infers relationships. When the representation is extended (after Abhishikth's
requirements), the "discarded" assertions are expected to change.
"""

import io

import pytest

pytest.importorskip("pdfplumber")
pytest.importorskip("reportlab")

import diagram_corpus as corpus  # noqa: E402
from document_extraction import pdf  # noqa: E402
from document_extraction.model import EvidenceKind  # noqa: E402


@pytest.fixture(scope="module")
def extracted():
    data, truth = corpus.build()
    result = pdf.extract(data, "ext-diagram-corpus")
    pages = {}
    for n, name in enumerate(corpus.PAGES, 1):
        items = [i for i in result.items if i.page == n]
        pages[name] = {
            "drawings": [i.content for i in items if i.kind is EvidenceKind.DRAWING_REGION],
            "texts": [i.content["text"] for i in items if i.kind is EvidenceKind.TEXT_BLOCK],
            "tables": [i for i in items if i.kind is EvidenceKind.TABLE]}
    return data, truth, result, pages


def test_corpus_is_deterministic_and_extracts_completely(extracted):
    data, truth, result, _ = extracted
    assert corpus.build()[0] == data and list(truth) == list(corpus.PAGES)
    assert result.status.value == "complete" and result.page_count == len(corpus.PAGES)


def test_no_drawing_is_interpreted_and_no_diagram_is_mistaken_for_a_table(extracted):
    for page in extracted[3].values():
        assert page["tables"] == []
        assert all(d["interpretation"] is None for d in page["drawings"])


def test_grouping_is_coarse_connected_geometry_collapses_into_one_region(extracted):
    pages = extracted[3]
    # Every primitive that touches another (boxes joined by arrows, nested boxes, crossing connectors) forms
    # one region: shape boundaries, connectors and arrowheads are not separated.
    for name in ("architecture", "flowchart", "crossing_connectors", "nested_boxes"):
        assert len(pages[name]["drawings"]) == 1, name
    assert pages["architecture"]["drawings"][0]["primitives"] == {"rect": 4, "line": 9, "curve": 0}
    assert pages["flowchart"]["drawings"][0]["primitives"] == {"rect": 3, "line": 9, "curve": 1}
    # Disconnected geometry stays separate.
    assert len(pages["repeated_shapes"]["drawings"]) == 6
    assert len(pages["separate_labels"]["drawings"]) == 3
    assert len(pages["ambiguous_connectors"]["drawings"]) == 3


def test_labels_are_text_blocks_without_spatial_association(extracted):
    pages = extracted[3]
    assert sorted(pages["architecture"]["texts"]) == sorted(["web", "HTTPS", "api", "worker", "SQL", "database"])
    assert sorted(pages["separate_labels"]["texts"]) == ["ingest", "serve", "store"]
    for page in pages.values():
        for drawing in page["drawings"]:
            assert set(drawing) == {"primitives", "interpretation"}   # no link to any text locator


def test_geometry_the_library_exposes_but_the_extractor_discards(extracted):
    import pdfplumber
    with pdfplumber.open(io.BytesIO(extracted[0])) as doc:
        architecture, flowchart = doc.pages[0], doc.pages[1]
        line = architecture.lines[0]
        assert len(line["pts"]) == 2                          # segment endpoints (connector endpoints)
        assert {"stroking_color", "non_stroking_color", "linewidth", "dash"} <= set(line)
        filled = [r for r in architecture.rects if r["fill"]]
        assert len(filled) == 3 and filled[0]["non_stroking_color"] == (0.85, 0.9, 1)
        assert [len(c["pts"]) for c in flowchart.curves] == [5]   # the decision diamond as a closed path
    stored = extracted[3]["architecture"]["drawings"][0]
    assert "pts" not in str(stored) and "color" not in str(stored)   # none of it is preserved today
