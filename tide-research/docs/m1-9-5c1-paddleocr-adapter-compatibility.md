# M1.9.5C.1 — PaddleOCR Adapter Compatibility

**Status: the adapter constructs the real PaddleOCR 3.8.0 pipeline with PP-OCRv5 and PP-OCRv6 model names, using synthetic models. No model weights were downloaded, no real OCR inference was performed, and this is not a production-readiness claim.**

## 1. Changed files

| File | Change |
| --- | --- |
| `.gitignore` | Ignore `.venv-ocr/`, `.pytest_cache/`, `.pytest-tmp*/` |
| `tide-research/tide/document_pilot/paddleocr_engine.py` | Compatibility corrections (section 2) |
| `tide-research/tests/test_document_pilot_paddleocr.py` | Fixtures corrected, 20 test cases added |
| `tide-research/tests/paddleocr_runtime_check.py` | New: real-runtime check, not collected by pytest |
| `tide-research/docs/m1-9-5c-paddleocr-windows-cpu-environment.md` | Documentation corrections (its section 7) |
| `tide-research/docs/m1-9-5c1-paddleocr-adapter-compatibility.md` | New: this report |

## 2. Defects and corrections

| Defect | Correction |
| --- | --- |
| Model directories were passed without names, so PaddleX compared them with its PP-OCRv6 defaults and rejected PP-OCRv5 models | Detection, recognition and enabled orientation models are passed with both name and directory |
| `lang` was passed although PaddleOCR ignores it when model names or directories are given | No longer passed. `PaddleOCRConfig.language` only labels evaluations |
| Provenance was hard-coded to `PP-OCRv5` | Built from validated model identities |
| `text_det_limit_side_len=12000` combined with the pipeline's `min` limit type enlarged nearly every image | Limit type and side length are explicit, bounded and configurable |
| `inference.yaml` was accepted, but PaddleX reads only `inference.yml` | Only `inference.yml` is accepted |
| Orientation configs were not checked, and the test fixture used `name: Topk`; PaddleX expects a `Topk` key | Post-processing is checked for each role, which also rejects swapped directories |
| Config validation was silently skipped when PyYAML was missing | Fails closed: a model that cannot be read cannot be identified |
| Initialization errors gave no cause | Errors give the exception type, a likely cause and the configured model names, but no paths or raw upstream text |

## 3. API behavior verified

Read from the installed `paddleocr==3.8.0` and `paddlex==3.8.0` source and exercised by the runtime check:

- `PaddleOCR.__init__` accepts `text_detection_model_name`, `text_recognition_model_name`, `textline_orientation_model_name`, the matching `*_model_dir` arguments, `text_det_limit_side_len` and `text_det_limit_type`. `device` passes through `**kwargs`.
- Arguments left as `None` keep the pipeline default. The default models are `PP-OCRv6_medium_det` and `PP-OCRv6_medium_rec`.
- PaddleX raises `Model name mismatch` when the requested name differs from `Global.model_name` in `inference.yml`, and `No engine bindings registered` for names it does not support.
- With orientation and document preprocessing disabled, those models are not created.

## 4. Model identity

- The name is `Global.model_name` from the model's `inference.yml`. Directory names are never used.
- When a manifest is supplied, its checksums are verified and `model_id` must equal that name exactly. **This changes the M1.9.5B contract**, which described `model_id` as a caller-assigned identifier.
- A missing, blank, padded or non-string name is rejected.
- Results record, for example, `detection=PP-OCRv5_server_det;recognition=en_PP-OCRv5_mobile_rec`. Versions come from manifests; a model without one is recorded as `unspecified`.
- An injected backend records no model name, because the adapter cannot know what it runs.
- Models are validated when the configuration is created and again immediately before PaddleOCR is constructed.

## 5. Detector resizing

`min` enlarges an image only when its short side is below the limit. `max` shrinks it only when its long side is above the limit. PaddleX then caps the long side at 4000 pixels and rounds both sides to multiples of 32.

The new default, `min` with 64, equals the installed pipeline's own default and keeps normal pages at native resolution up to the cap. Side limits above 4000 are rejected because PaddleX would not honor them. PaddleOCR has no constructor argument for the cap itself.

| Input (height x width) | Setting | Detector input |
| --- | --- | --- |
| 480 x 640 | Old: `min`, 12000 | 3008 x 4000 |
| 480 x 640 | New default: `min`, 64 | 480 x 640 |
| 2339 x 1654 (A4 at 200 dpi) | New default: `min`, 64 | 2336 x 1664 |
| 2339 x 1654 | `max`, 960 | 960 x 672 |

Which setting gives the best accuracy is unknown until real models are evaluated.

## 6. Test results

| Check | Interpreter | Result |
| --- | --- | --- |
| Focused adapter tests | `miniconda3\python.exe`, Python 3.13.11 | 64 passed |
| Full `tide-research/tests` suite | `miniconda3\python.exe`, Python 3.13.11 | 499 passed, 4 skipped (503 collected) |
| Real-runtime check | `.venv-ocr\Scripts\python.exe`, Python 3.11.9 | 21 of 21 passed |

The four skips are in `test_at01_integration.py` and need external adapters set through `TIDE_AT01_*`. The previous baseline was 479 passed and 4 skipped.

Commands, from the repository root:

```powershell
python -m pytest -q tide-research/tests/test_document_pilot_paddleocr.py -o cache_dir=<temp> --basetemp=<temp>
python -m pytest -q tide-research/tests -o cache_dir=<temp> --basetemp=<temp>
.venv-ocr\Scripts\python.exe tide-research\tests\paddleocr_runtime_check.py
```

The full suite was run as four parallel pytest processes that together covered all 29 test files; the table gives their sum. The second command is the single-process equivalent.

What each kind of test shows:

- **pytest** uses fake PaddleOCR modules and placeholder files. Miniconda has no PyYAML, so there the tests use a JSON-only stand-in for it. The EKOS `.venv` cannot run this module because it lacks `fitz`, and `.venv-ocr` has no pytest.
- **The runtime check** uses the real PaddleOCR, PaddleX, Paddle and PyYAML. It generates tiny untrained Paddle graphs in a temporary directory, labels them with official model names and constructs the pipeline. It calls PaddleX's image-resize step on blank images but never calls `predict()`.

## 7. Repository state

| | Before | After |
| --- | --- | --- |
| Tracked modifications | 0 | 1 (`.gitignore`) |
| Untracked files, expanded | 15,597 | 66 |
| Of those, under `.venv-ocr/` | 15,533 | 0 (ignored, not deleted) |
| Project files | 64 | The same 64, plus 2 new files |

Of the original 64 files, three were edited: the adapter, its test and the M1.9.5C report. The other 61 are byte-identical. Branch and HEAD are unchanged (`feature/alen-production-a1`, `32b7b68`), and nothing was staged or committed. `pip freeze` hashes of all three Python environments match those recorded in M1.9.5C.

## 8. Remaining limitations

1. No real model has been loaded, so weight compatibility, recognition, accuracy and resource use are untested.
2. Manifests are still optional. Without one, identity rests on an unauthenticated `inference.yml`.
3. A manifest can list `inference.pdmodel` while an unlisted `inference.json` is also present. PaddleX would load the unlisted file. This predates the milestone and should be closed before real models are provisioned.
4. The adapter cannot tell whether `language` suits the configured recognition model.
5. The adapter does not block network access. The runtime check refuses Python-level socket connections and saw none, which does not replace the OS or container controls described in M1.9.5B.
6. Results with textline orientation enabled still need coordinate verification.
7. The wheel archive is still only in a temporary directory.

## 9. Confirmations

- No model weights were downloaded.
- No real OCR inference was performed.
- No packages were installed or removed.
