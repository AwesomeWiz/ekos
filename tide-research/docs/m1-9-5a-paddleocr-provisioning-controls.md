# M1.9.5A PaddleOCR Provisioning Controls

**Status: Provisioning guards implemented and verified with mocked/unit tests; real PaddleOCR installation, local model provisioning, and inference remain unrun.**

No packages were installed, no virtual environments were created, no models were downloaded, and no commits or pushes were performed.

## Scope of code changes

Files modified:

- `tide-research/tide/document_pilot/paddleocr_engine.py`
- `tide-research/tests/test_document_pilot_paddleocr.py`

Doc created:

- `tide-research/docs/m1-9-5a-paddleocr-provisioning-controls.md`

### Key defects found and fixed in the starting working tree

1. **Broken class/method indentation:** `_validate_model_directory` had been placed inside `class PaddleOCREngine`, leaving `recognize` and `recognize_image` nested inside `_validate_model_directory` rather than defined as methods on `PaddleOCREngine`, and making `_validate_model_directory` unreachable from `PaddleOCRConfig.__post_init__`. Moved `_validate_model_directory` (and helpers `_validate_enabled_model_directories`, `_module_available`, `_model_source_check_disabled`) to module level and restored `recognize` and `recognize_image` as `PaddleOCREngine` methods.
2. **Incomplete model-file check:** The prior groups `(inference.json, inference.yml, inference.yaml)` and `(inference.pdiparams, inference.pdiparams.info)` accepted a directory with only `inference.yml` and `inference.pdiparams.info` (no graph and no weights) or with no `inference.yml` config file, and accepted 0-byte placeholder files. Validation now requires non-empty files from all three groups:
   - Graph: `inference.json` (Paddle 3.x PIR) or `inference.pdmodel` (legacy static graph)
   - Weights: `inference.pdiparams` (`inference.pdiparams.info` alone is rejected)
   - Pipeline/model config: `inference.yml` or `inference.yaml`
3. **Unchecked `str` paths:** `_validate_model_directory` accepted `str` values, which would fail later on `self.config.detection_model_dir.resolve()`. Config initialization now rejects blank strings, URL-like strings containing `://`, and non-`(str, Path)` values, expands/resolves valid paths, and stores canonical `Path` objects on the frozen `PaddleOCRConfig`.
4. **Unguarded document-level model toggles:** `use_doc_orientation_classify` and `use_doc_unwarping` could be set to `True` without corresponding local model directories (which causes PaddleOCR 3.x to download `PP-LCNet_x1_0_doc_ori` / `UVDoc`) and would violate the unrotated coordinate mapping guarantee documented in M1.9.3. Both flags (and `use_textline_orientation`) are now type-checked as strict `bool`, and `use_doc_orientation_classify=True` or `use_doc_unwarping=True` fail closed with `ValueError`.
5. **Default constructor error contract:** `PaddleOCREngine()` with `config=None` now raises `PaddleOCREngineError` (a `ValueError` subclass) matching `"local detection and recognition model directories are required"` before importing `paddleocr` or `paddle`.
6. **Real-backend initialization guards:** When `backend is None`, `PaddleOCREngine.__init__`:
   - Rejects non-`PaddleOCRConfig` values.
   - Re-validates all enabled model directories and files immediately before backend construction (defends against files removed or truncated after config creation).
   - Checks package availability (`paddleocr`, `paddle`) via `sys.modules` / `find_spec` without executing package import-time code.
   - Fails closed unless `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK` is set to a truthy value (`1`, `true`, or `yes`, case-insensitive) **before** importing `paddleocr`/`paddlex`, solely to skip PaddleX's startup host-connectivity probe (**not** a download-disable switch or offline guarantee; see M1.9.5B section below).
   - Requires `version("paddleocr")` to start with `"3."`.
   - Passes explicit resolved `text_detection_model_dir`, `text_recognition_model_dir`, `textline_orientation_model_dir` (or `None` when disabled), `use_doc_orientation_classify=False`, `use_doc_unwarping=False`, `use_textline_orientation`, and `text_det_limit_side_len` to `PaddleOCR(...)`.

## Local provisioning vs. offline execution guarantees (updated in M1.9.5B)

`PaddleOCRConfig.model_loading_policy` was renamed from `local_only` to **`explicit_local_paths`** (and `local_only` is now rejected) so the policy name does not imply an air-gapped guarantee. `PaddleOCREngine.offline_execution_guaranteed` is explicitly `False`.

- **Local model provisioning (implemented in adapter):** Every enabled model requires an explicit local directory containing non-empty graph (`inference.json` or `inference.pdmodel`), weights (`inference.pdiparams`), and config (`inference.yml` or `inference.yaml`) files with shallow role-specific YAML validation (`Global.model_name`, `PreProcess`, `PostProcess`, plus `PostProcess.name` for detection and `PostProcess.character_dict` for recognition), plus optional caller-supplied `LocalModelManifest` SHA-256 verification. Implicit default paths and unconfigured document-level models fail closed.
- **Offline execution (NOT enforced by adapter):** `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK` only skips PaddleX's startup connectivity probe to model hosters. It does **not** disable model downloads, remove `paddlex`'s hub client dependencies, or block outbound sockets. Guaranteed offline execution must be enforced externally via OS/container network isolation — see [m1-9-5b-offline-model-security.md](m1-9-5b-offline-model-security.md).

## Control-by-control verification

| Requirement | Status | Implementation / Evidence |
| --- | --- | --- |
| Every enabled model has an explicit local directory | Verified (unit) | `detection_model_dir` and `recognition_model_dir` are required; `textline_orientation_model_dir` is required iff `use_textline_orientation=True`; `use_doc_orientation_classify=True` and `use_doc_unwarping=True` fail closed. |
| Required model files checked before constructing `PaddleOCR` | Verified (unit) | Checked in `PaddleOCRConfig.__post_init__` and re-checked in `PaddleOCREngine.__init__` before import/construction. Requires non-empty graph (`inference.json` or `inference.pdmodel`), weights (`inference.pdiparams`), and config (`inference.yml` or `inference.yaml`). |
| Omitted model paths cannot trigger implicit downloads | Verified (unit + API limit noted) | `PaddleOCRConfig()` and `PaddleOCREngine()` fail closed before importing `paddleocr`; `model_loading_policy` only accepts `"explicit_local_paths"` (rejecting `"local_only"`). |
| Optional orientation-model behavior | Verified (unit) | `use_textline_orientation=True` requires a valid local `textline_orientation_model_dir` and passes it to `PaddleOCR`; `use_textline_orientation=False` rejects a supplied `textline_orientation_model_dir` and passes `None`. Document orientation and unwarping are rejected. |
| CPU/GPU configuration & adapter compatibility | Verified (unit / mocked) | `device` accepts `"cpu"` or `"gpu"` (rejects other values such as `"tpu"`). `gpu:<index>` syntax is not currently accepted. End-to-end `OCRAdapter.run(request)` compatibility passed with an injected fake backend. Real GPU/CUDA runtime verification was not run. |

## Public-API limitations for strict local-only guarantees

PaddleOCR 3.x / PaddleX **does not expose** a `local_files_only=True` or `allow_download=False` argument in `PaddleOCR.__init__`.

Because of this public-API limitation (and because `paddleocr` / `paddlex` are not installed in this environment to audit their exact runtime source):

1. `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` suppresses PaddleX's documented startup connectivity probe, and `PaddleOCREngine` fails closed if it is unset when `backend is None`. However, if another module imported `paddleocr`/`paddlex` earlier in the same process, checking the environment variable inside `PaddleOCREngine.__init__` may occur after import-time initialization.
2. `paddlex` 3.8.0 declares `aistudio-sdk>=0.3.5`, `huggingface-hub`, `modelscope>=1.28.0`, and `requests` as **unconditional core dependencies** (verified from PyPI metadata), so remote model-hub download clients are always present in the Python runtime.
3. Passing `*_model_dir` overrides the model directory in documented PaddleOCR 3.x APIs, **but this adapter does not pass `text_detection_model_name`, `text_recognition_model_name`, `textline_orientation_model_name`, or `paddlex_config`**, and could not execute real PaddleOCR 3.x to prove that no fallback lookup or network call occurs on mismatch.
4. **Fail-closed operational requirement:** Do not treat adapter-level checks alone as an air-gap guarantee. Real execution requires pre-provisioned, digest-verified model directories, `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` set in the process environment prior to Python import, and OS/container egress blocking (or offline source verification of the exact pinned `paddleocr`/`paddlex` version).

## Windows / Python 3.11 CPU compatibility evidence

This host's active interpreter is **Python 3.13.11 on Windows 11 (`AMD64`)**, with `paddleocr: None`, `paddle: None`, and `cv2` present. Compatibility findings below strictly distinguish **documented**, **inferred**, and **tested** evidence.

### PyPI package metadata and wheel availability (queried 2026-12-21, read-only)

| Package | Version inspected | `requires_python` | Relevant Windows/Py3.11 wheels | Key dependency constraints | Evidence class |
| --- | --- | --- | --- | --- | --- |
| `paddleocr` | `3.8.0` | `>=3.9` | `paddleocr-3.8.0-py3-none-any.whl` | `paddlex[ocr-core]>=3.8.0,<3.9.0`, `PyYAML>=6`, `requests`, `aiohttp>=3.8.0`, `typing-extensions>=4.12` | Documented (PyPI JSON) |
| `paddlex` | `3.8.0` | `>=3.9` | `paddlex-3.8.0-py3-none-any.whl` | Core: `numpy>=1.24,<2.4`, `PyYAML==6.0.2`, `aistudio-sdk>=0.3.5`, `huggingface-hub`, `modelscope>=1.28.0`, `pillow`, `pydantic>=2`, `requests`. Extra `ocr-core`: `imagesize`, `opencv-contrib-python==4.10.0.84`, `pyclipper`, `pypdfium2>=4`, `python-bidi`, `shapely`. | Documented (PyPI JSON) |
| `paddlepaddle` | `3.3.1` | `null` (not declared) | `paddlepaddle-3.3.1-cp311-cp311-win_amd64.whl` (also `cp313-cp313-win_amd64.whl`) | `httpx`, `numpy>=1.21`, `protobuf>=3.20.2`, `Pillow`, `opt_einsum==3.3.0`, `networkx`, `typing_extensions`, `safetensors>=0.6.0`, `setuptools; python_version >= "3.12"` | Documented (PyPI JSON) |
| `paddlepaddle` | `3.0.0`, `3.1.0`, `3.2.0`, `3.2.2`, `3.3.0` | — | `cp311-cp311-win_amd64.whl` published for all five versions (and `cp313-cp313-win_amd64.whl` for `3.0.0`, `3.1.0`, `3.2.0`, `3.2.2`) | — | Documented (PyPI JSON) |
| `opencv-contrib-python` | `4.10.0.84` | — | `opencv_contrib_python-4.10.0.84-cp37-abi3-win_amd64.whl` | `numpy>=1.23.5` for Python `>=3.11` | Documented (PyPI JSON) |
| `opencv-python-headless` | `5.1.0.95` | `>=3.6` | Not queried for `cp311` | `numpy>=2` for Python `>=3.9` (not declared by `paddlex[ocr-core]`) | Documented (PyPI JSON) |
| `pyclipper` | `1.4.0` | — | `pyclipper-1.4.0-cp311-cp311-win_amd64.whl` | None | Documented (PyPI JSON) |
| `shapely` | `2.2.0` | — | `shapely-2.2.0-cp311-cp311-win_amd64.whl` | `numpy>=1.26` | Documented (PyPI JSON) |
| `python-bidi` | `0.6.12` | — | `python_bidi-0.6.12-cp311-cp311-win_amd64.whl` | None (non-dev) | Documented (PyPI JSON) |
| `pypdfium2` | `5.15.2` | — | `pypdfium2-5.15.2-py3-none-win_amd64.whl` | None | Documented (PyPI JSON) |

### Evidence classification

- **Documented:**
  - PaddlePaddle officially publishes 64-bit Windows (`win_amd64`) CPU wheels for Python 3.11 (`cp311`) across `3.0.0`–`3.3.1` (PyPI JSON and `paddlepaddle.org.cn` install index).
  - `paddleocr==3.8.0` and `paddlex==3.8.0` declare `requires_python: >=3.9` and publish universal `py3-none-any` wheels.
  - `paddlex[ocr-core]` pins `opencv-contrib-python==4.10.0.84` and `numpy>=1.24,<2.4`, and `opencv-contrib-python==4.10.0.84`, `pyclipper==1.4.0`, `shapely==2.2.0`, `python-bidi==0.6.12`, and `pypdfium2==5.15.2` all publish Windows `AMD64` wheels compatible with Python 3.11.
  - Upstream GitHub issues document a Windows CPU regression in PaddlePaddle `3.3.x` (`NotImplementedError: ConvertPirAttribute2RuntimeAttribute not support [pir::ArrayAttribute<pir::DoubleAttribute>]` at `onednn_instruction.cc`), with documented workarounds of pinning `paddlepaddle==3.2.2` or disabling oneDNN/MKLDNN (`FLAGS_use_mkldnn=0`, `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=0`, `enable_mkldnn=False`).
  - **Correction to M1.9.3 example command:** M1.9.3 showed installing `opencv-python-headless` alongside `paddleocr`. PyPI metadata shows `paddlex[ocr-core]` specifically pins `opencv-contrib-python==4.10.0.84`; installing `opencv-python-headless` (`5.1.0.95` latest) alongside it duplicates the `cv2` namespace and risks conflict.
- **Inferred (not runtime-tested):**
  - `paddleocr==3.8.0`, `paddlex==3.8.0`, `paddlepaddle==3.2.2` (or `3.3.1` with MKLDNN disabled), and the listed `ocr-core` transitive dependencies appear wheel- and version-constraint-compatible on Windows x64 / Python 3.11 CPU (`numpy>=1.26,<2.4` satisfies `paddlepaddle`, `paddlex`, `opencv-contrib-python==4.10.0.84`, and `shapely==2.2.0`).
  - Full transitive dependency resolution (including `pydantic`, `pandas`, `aistudio-sdk`, `modelscope`, `huggingface-hub`, `aiohttp`, `protobuf`, `safetensors`) has **not** been resolved by `pip` in a Python 3.11 environment.
- **Tested (this session):**
  - Only unit tests and mocked-backend tests in Python 3.13.11 passed.
  - **Not tested:** Python 3.11 interpreter execution, installing any package, importing real `paddleocr`/`paddlex`/`paddle`, CPU or GPU model loading, Windows MSVC/DLL runtime compatibility, PIR/oneDNN behavior, network isolation during real initialization, or OCR accuracy (CER/WER).

## Test results

Environment: Windows 11, Python 3.13.11 (active interpreter; `paddleocr` and `paddle` absent), fresh writable pytest temp directories outside the workspace.

1. Focused tests:

   ```powershell
   pytest -q tide-research/tests/test_document_pilot_paddleocr.py --basetemp=C:\Users\alena\AppData\Local\Temp\m195a-pytest-check
   ```

   Result: **29 passed, 1 warning in 1.37s; exit code 0.** (Warning: `PytestCacheWarning` because default `tide-research/.pytest_cache` is read-only/access-denied.)

2. Full suite:

   ```powershell
   pytest -q tide-research/tests -o cache_dir=C:\Users\alena\AppData\Local\Temp\m195a-pytest-cache --basetemp=C:\Users\alena\AppData\Local\Temp\m195a-pytest-full
   ```

   Result: **464 passed, 4 skipped in 152.74s (0:02:32); exit code 0.**

3. Whitespace check:

   `git diff --check` exited with code 0 (note: both modified files are currently untracked in git; see remaining blockers / diff note).

## Remaining blockers

1. **No PaddleOCR / PaddlePaddle runtime installed:** Neither active Python 3.13.11 nor `.venv` has `paddleocr` or `paddle`, and no Python 3.11 environment was created.
2. **No approved local model artifacts:** No PP-OCRv5 detection, recognition, or textline orientation models (with recorded digests and licenses) are provisioned locally.
3. **Public-API offline enforcement gap:** PaddleOCR 3.x lacks a `local_files_only` / `allow_download=False` argument; `paddlex` unconditionally pulls in remote hub clients (`huggingface-hub`, `modelscope`, `aistudio-sdk`, `requests`). Strict offline execution requires inspecting the pinned installed version and enforcing OS/container egress blocking in addition to `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` set before Python imports.
4. **Windows CPU PIR/oneDNN regression on PaddlePaddle 3.3.x:** Pinning/evaluating `paddlepaddle==3.2.2` vs `3.3.1` with MKLDNN disabled requires a real runtime smoke test in the target Windows Python 3.11 environment.
5. **Unpinned model names / `paddlex_config`:** `PaddleOCREngine` passes `lang` and `*_model_dir` without `*_model_name` or a full local `paddlex_config` YAML; compatibility between custom/local model directories and `lang="en"` defaults is unverified against a real `PaddleOCR` 3.x install.
6. **GPU / CUDA and `gpu:<index>` support unverified:** `device="gpu"` is accepted by config validation, but CUDA availability, `paddlepaddle-gpu` compatibility, and `gpu:<index>` strings remain untested/unsupported.
7. **Textline orientation coordinate mapping:** Enabling `use_textline_orientation=True` requires verifying that normalized `rec_boxes` remain valid under the adapter's coordinate mapping contract before production use.
8. **Accuracy and security qualification:** No real-engine CER/WER evaluation, resource/memory/timeout sandboxing, or image-decoder safety verification has been executed.
