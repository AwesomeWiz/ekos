"""Reproducible OCR fixture evaluation and CER/WER metrics (pilot tooling)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Protocol


@dataclass(frozen=True, slots=True)
class EvaluationFixture:
    fixture_id: str
    image_path: str
    language: str
    expected_text: str
    category: str
    document_id: str | None = None
    page_number: int | None = None


class EvaluationEngine(Protocol):
    name: str
    version: str
    model_name: str | None
    model_version: str | None
    config: object
    def recognize_image(self, image_bytes: bytes, *, language: str) -> tuple[str, tuple[float | None, ...]]: ...


def normalize_text(text: str, *, casefold: bool = False, collapse_whitespace: bool = True) -> str:
    if not isinstance(text, str): raise TypeError("text must be str")
    value = text.casefold() if casefold else text
    return " ".join(value.split()) if collapse_whitespace else value


def edit_distance(left: str, right: str) -> int:
    # Memory-bounded Levenshtein distance, deterministic for Unicode code points.
    if len(left) < len(right): left, right = right, left
    row = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        nxt = [i]
        for j, b in enumerate(right, 1):
            nxt.append(min(nxt[-1] + 1, row[j] + 1, row[j - 1] + (a != b)))
        row = nxt
    return row[-1]


def cer(reference: str, prediction: str) -> float:
    return 0.0 if not reference and not prediction else (1.0 if not reference else edit_distance(reference, prediction) / len(reference))


def wer(reference: str, prediction: str) -> float:
    ref, pred = reference.split(), prediction.split()
    return 0.0 if not ref and not pred else (1.0 if not ref else edit_distance("\0".join(ref), "\0".join(pred)) / len(ref))


def load_manifest(path: Path) -> tuple[EvaluationFixture, ...]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "ocr-evaluation-fixtures-v1" or not isinstance(data.get("fixtures"), list):
        raise ValueError("unsupported OCR fixture manifest")
    fixtures = tuple(EvaluationFixture(**item) for item in data["fixtures"])
    if not fixtures or len({f.fixture_id for f in fixtures}) != len(fixtures):
        raise ValueError("empty or duplicate fixture manifest")
    return fixtures


def evaluate(*, manifest_path: Path, root: Path, engine: EvaluationEngine,
             casefold: bool = False, collapse_whitespace: bool = True) -> dict:
    fixtures = load_manifest(manifest_path)
    rows = []
    for fixture in fixtures:
        started = time.perf_counter()
        try:
            image_path = (root / fixture.image_path).resolve()
            if root.resolve() not in image_path.parents: raise ValueError("fixture path escapes root")
            image = image_path.read_bytes()
            prediction, confidence = engine.recognize_image(image, language=fixture.language)
            reference_norm = normalize_text(fixture.expected_text, casefold=casefold,
                                             collapse_whitespace=collapse_whitespace)
            prediction_norm = normalize_text(prediction, casefold=casefold,
                                               collapse_whitespace=collapse_whitespace)
            row = {"fixture_id": fixture.fixture_id, "category": fixture.category,
                   "language": fixture.language, "image_path": fixture.image_path,
                   "prediction": prediction, "expected_text": fixture.expected_text,
                   "confidence": list(confidence), "seconds": time.perf_counter()-started,
                   "cer": cer(reference_norm, prediction_norm), "wer": wer(reference_norm, prediction_norm),
                   "status": "ok"}
        except Exception as error:
            row = {"fixture_id": fixture.fixture_id, "category": fixture.category,
                   "language": fixture.language, "seconds": time.perf_counter()-started,
                   "status": "failed", "error_type": type(error).__name__, "error": str(error)}
        rows.append(row)
    successful = [row for row in rows if row["status"] == "ok"]
    return {"schema": "ocr-evaluation-result-v1", "inference_kind": "real" if not getattr(engine, "is_mock", False) else "mocked",
            "engine": {"name": engine.name, "version": engine.version,
                       "model_name": engine.model_name, "model_version": engine.model_version,
                       "config": str(engine.config)},
            "language": sorted({fixture.language for fixture in fixtures}),
            "device": getattr(getattr(engine, "config", None), "device", "unspecified"),
            "evaluated_at": datetime.now(timezone.utc).isoformat(), "normalization":
                {"casefold": casefold, "collapse_whitespace": collapse_whitespace,
                 "unit": "Unicode code points for CER; whitespace tokens for WER"},
            "results": rows, "aggregate": {"fixtures": len(rows), "succeeded": len(successful),
                "failed": len(rows)-len(successful),
                "cer": sum(row["cer"] for row in successful)/len(successful) if successful else None,
                "wer": sum(row["wer"] for row in successful)/len(successful) if successful else None}}


def write_reports(result: dict, *, json_path: Path, markdown_path: Path) -> None:
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    lines = ["# OCR evaluation results", "", f"Inference kind: **{result['inference_kind']}**", "",
             f"Engine: `{result['engine']['name']} {result['engine']['version']}`", "",
             "| Fixture | Category | Status | CER | WER | Seconds |", "|---|---|---:|---:|---:|---:|"]
    for row in result["results"]:
        lines.append(f"| {row['fixture_id']} | {row['category']} | {row['status']} | {row.get('cer','—')} | {row.get('wer','—')} | {row['seconds']:.4f} |")
    markdown_path.write_text("\n".join(lines)+"\n", encoding="utf-8")
