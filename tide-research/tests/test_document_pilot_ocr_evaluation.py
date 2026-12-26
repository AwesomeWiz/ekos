import json
from pathlib import Path

from tide.document_pilot.ocr_evaluation import (cer, wer, normalize_text, evaluate, write_reports)

ROOT = Path(__file__).parent.parent
MANIFEST = ROOT / "tests/fixtures/ocr-evaluation-v1.json"


def test_cer_known_edit_operations_and_empty_cases():
    assert cer("cat", "cat") == 0
    assert cer("cat", "cut") == 1/3
    assert cer("cat", "cart") == 1/3
    assert cer("cart", "cat") == 1/4
    assert cer("abc", "") == 1
    assert cer("", "abc") == 1
    assert cer("", "") == 0


def test_wer_unicode_and_whitespace_normalization():
    assert wer("one two", "one too") == 0.5
    assert wer("", "word") == 1
    assert wer("", "") == 0
    assert cer("你好", "你好") == 0
    assert normalize_text(" A\n  B ") == "A B"
    assert normalize_text("A B", collapse_whitespace=False) == "A B"
    assert normalize_text("É", casefold=True) == "é"


def test_evaluation_reports_fixture_failures_and_writes_json_markdown(tmp_path):
    class Fake:
        is_mock = True
        name, version, model_name, model_version = "mock", "1", None, None
        config = {"device": "cpu"}
        def recognize_image(self, data, *, language): return "OCR pilot smoke fixture 123", (0.9,)
    result = evaluate(manifest_path=MANIFEST, root=ROOT, engine=Fake())
    assert result["inference_kind"] == "mocked"
    assert result["aggregate"]["succeeded"] == 1
    output, markdown = tmp_path / "result.json", tmp_path / "result.md"
    write_reports(result, json_path=output, markdown_path=markdown)
    assert json.loads(output.read_text())["inference_kind"] == "mocked"
    assert "generated-en-smoke-001" in markdown.read_text()

    class Failure(Fake):
        def recognize_image(self, data, *, language): raise RuntimeError("engine unavailable")
    failed = evaluate(manifest_path=MANIFEST, root=ROOT, engine=Failure())
    assert failed["aggregate"]["failed"] == 1
    assert failed["results"][0]["status"] == "failed"
