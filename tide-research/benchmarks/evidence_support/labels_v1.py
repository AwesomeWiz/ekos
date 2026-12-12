"""Hand-authored expected outcomes. This file does not call the engine."""

VERSION = "aekos-evidence-support-v1"

# Each finding tuple is (claim ID, state, value, supporting IDs, contradicting IDs).
# Quantities are serialized as {"value": decimal string, "unit": literal unit}.
LABELS = {
    "runbook-text": ("supported", (("finding", "direct", "rev-7", ("manual",), ()),)),
    "lexical-neighbor": ("insufficient_evidence", (("finding", "unsupported", None, (), ()),)),
    "revocation-scope": ("insufficient_evidence", (("finding", "unsupported", None, (), ()),)),
    "rollback-order": ("conflict", (("finding", "contradicted", None, (), ("memo", "runbook")),)),
    "table-sum": ("supported", (("finding", "derived", {"value": "18", "unit": "kW"}, ("meter",), ()),)),
    "count-witnesses": ("exact", ()),
    "copied-policy": ("insufficient_evidence", (("finding", "partial", None, (), ()),)),
    "support-chains": ("insufficient_evidence", (("finding", "partial", None, (), ()),)),
    "numeric-missing": ("insufficient_evidence", (("finding", "unverifiable", None, (), ()),)),
    "unit-mismatch": ("insufficient_evidence", (("finding", "unverifiable", None, (), ()),)),
    "dependency-path": ("supported", (("finding", "derived", ("github:r5:repository:ingress",
                    "github:r5:repository:router", "github:r5:repository:store"), ("edge-a", "edge-b"), ()),)),
    "semantic-decoy": ("insufficient_evidence", (("finding", "unsupported", None, (), ()),)),
    "independent-notes": ("supported", (("finding", "direct", "sealed", ("inspection", "observer"), ()),)),
    "raster-missing": ("unavailable", (("finding", "unverifiable", None, (), ()),)),
    "versions-collision": ("conflict", (("finding", "contradicted", None, (), ("manual-new", "manual-old")),)),
    "historic-delta": ("supported", (("finding", "derived", {"value": "3", "unit": "kW"}, ("after", "before"), ()),)),
    "two-lanes": ("supported", (("code", "direct", "XR-2", ("form",), ()),
                                ("deadline", "direct", {"value": "30", "unit": "minute"}, ("clock",), ()))),
    "diagram-confirm": ("supported", (("finding", "direct", "west", ("diagram", "runbook"), ()),)),
    "diagram-disagree": ("conflict", (("finding", "contradicted", None, (), ("diagram",)),)),
    "audio-interval": ("supported", (("finding", "direct", "power down", ("transcript",), ()),)),
    "keyframe-time": ("insufficient_evidence", (("finding", "unsupported", None, (), ()),)),
    "partial-visual": ("partial", (("reading", "direct", "draft-5", ("brief",), ()),
                                  ("visual", "unverifiable", None, (), ()))),
    "chart-value": ("supported", (("finding", "derived", {"value": "7", "unit": "ms"}, ("chart",), ()),)),
    "faulty-assessor": ("unavailable", (("finding", "unverifiable", None, (), ()),)),
    "context-cap": ("budget_exhausted", (("finding", "unsupported", None, (), ()),)),
    "unanswerable": ("insufficient_evidence", (("finding", "unsupported", None, (), ()),)),
    "stored-instructions": ("unavailable", (("finding", "unverifiable", None, (), ()),)),
}

R3_REGRESSIONS = ("watermark/producer", "floor-safety/threshold", "identity-broker/claim")

# Gold coordinates for cases where the answer requires a precise region or cell.
LOCATORS = {
    "table-sum": {"meter": ({"sheet": "measurements", "row": None, "column": None},
                             {"sheet": "measurements", "row": 2, "column": "reading"},
                             {"sheet": "measurements", "row": 3, "column": "reading"})},
    "audio-interval": {"transcript": ({"start_ms": 33000, "end_ms": 41000, "keyframe_ms": None, "region": None},)},
    "dependency-path": {"edge-a": ({"page": 1, "element": "direct-a"},),
                        "edge-b": ({"page": 2, "element": "direct-b"},)},
    "chart-value": {"chart": ({"page": 2, "element": "measured-delay", "series": "blue"},)},
}
