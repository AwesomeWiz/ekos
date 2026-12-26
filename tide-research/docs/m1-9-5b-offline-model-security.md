# M1.9.5B — Local Model Loading and Offline Execution Security Review

**Status: Security review and adapter-side provisioning hardening implemented and unit-tested; external offline execution controls are documented only and NOT installed or configured.**

No packages were installed, no virtual environments were created, no models were downloaded, no firewall/account/container controls were configured, no M1.9.1 contracts or `OCRAdapter` registration architecture were changed, and no commits or pushes were performed.

## 1. Local model loading vs. offline execution

This milestone explicitly separates two properties that M1.9.5A risked conflating under the label `local_only`:

| Property | Scope | Enforced by `PaddleOCREngine`? |
| --- | --- | --- |
| **A. Local model loading (`explicit_local_paths`)** | Every enabled model path is explicit; model directories and required files are validated; optional SHA-256 manifests are verified; no implicit default paths or unconfigured document-level models are accepted. | **Yes (implemented & unit-tested).** |
| **B. Offline / air-gapped execution** | Outbound network access is unavailable to the inference process; model loading cannot fall back to remote hosts (`huggingface-hub`, `modelscope`, `aistudio-sdk`, Baidu BOS, etc.). | **No (`offline_execution_guaranteed = False`).** Must be enforced externally by the host/runtime environment. |

`PaddleOCRConfig.model_loading_policy` was renamed from `"local_only"` to **`"explicit_local_paths"`**, and `"local_only"` is now explicitly rejected with a `ValueError` explaining that local paths alone do not imply air-gapped offline execution.

## 2. Exact semantics of `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK`

Based on PaddleX / PaddleOCR 3.x documentation and upstream issue reports:

- **What it guarantees (documented):** When set to a truthy value (`1`, `true`, `yes`) **before** importing `paddleocr` or `paddlex`, it skips PaddleX's startup connectivity probe (`"Checking connectivity to the model hosters, this may take a while..."`).
- **What it does NOT guarantee:**
  - It is **not** a download-disable switch.
  - It does **not** remove or disable `paddlex`'s unconditional hub-client dependencies (`aistudio-sdk>=0.3.5`, `huggingface-hub`, `modelscope>=1.28.0`, `requests`, verified from `paddlex==3.8.0` PyPI metadata).
  - It does **not** block outbound HTTP/HTTPS/DNS sockets if any submodule, fallback path, or caller passes an unprovisioned model reference.
  - If another module imported `paddleocr`/`paddlex` earlier in the same Python process, checking the variable inside `PaddleOCREngine.__init__` happens after import-time initialization.

Accordingly, `PaddleOCREngine.__init__` checks `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK` **only** to avoid triggering an unrequested startup host-connectivity probe when `backend is None`. It never treats that variable as a download prohibition, keeps `offline_execution_guaranteed = False`, and runs all path, file, YAML-role, and manifest checks unconditionally regardless of the variable's value.

## 3. Model directory, configuration, and manifest validation

### Implemented checks in `paddleocr_engine.py`

1. **Path safety and canonicalization:**
   - Rejects non-`(str, Path)` values, empty/whitespace strings, and URL-like strings containing `://`.
   - Resolves paths with `Path(value).expanduser().resolve()` and verifies the directory exists.
   - Rejects any required or manifest file whose relative name contains `..`, `.`, backslashes, NUL bytes, `://`, or an absolute path, or whose resolved path escapes the model directory (symlink-escape defense).
2. **Baseline required file groups (every enabled model):**
   - Graph: non-empty `inference.json` (Paddle 3.x PIR) or `inference.pdmodel` (legacy static graph).
   - Weights: non-empty `inference.pdiparams` (`inference.pdiparams.info` alone is rejected).
   - Model config: non-empty `inference.yml` or `inference.yaml`.
3. **Shallow role-specific YAML validation (`_validate_model_config_file`):**
   - Always verifies UTF-8 readability and non-empty text.
   - When `PyYAML` is installed (a required dependency of `paddleocr` itself), parses via `yaml.safe_load` and checks:
     - All roles: mapping root, non-empty `Global.model_name`, mapping `PreProcess`, mapping `PostProcess`.
     - **Detection (`detection`):** non-empty `PostProcess.name` (e.g., `DBPostProcess` in official PP-OCRv5 detection configs).
     - **Recognition (`recognition`):** non-empty `PostProcess.character_dict` list (matches `CTCLabelDecode` structure in official `en_PP-OCRv5_mobile_rec/inference.yml`).
     - **Textline orientation (`textline_orientation`):** verifies `Global.model_name`, `PreProcess`, and `PostProcess` mappings only; role-specific `PostProcess` keys were not over-constrained pending inspection of a provisioned official model file.
4. **Optional integrity manifest (`LocalModelManifest`):**
   - Immutable frozen dataclass with caller-supplied:
     - `model_id` (non-empty `str`; caller-assigned identifier, no invented values)
     - `model_version` (non-empty `str`; caller-assigned version, no invented values)
     - `model_dir` (resolved local `Path`; must match the configured role directory)
     - `required_files` (non-empty `tuple[str, ...]` of unique safe relative filenames covering all three required PaddleOCR file groups)
     - `sha256_checksums` (non-empty `tuple[tuple[str, str], ...]` of `(filename, 64-char lowercase hex)` covering `required_files` **exactly** — no missing, extra, or duplicate entries)
   - Verified with streaming SHA-256 hashing and `hmac.compare_digest` in both `PaddleOCRConfig.__post_init__` and `PaddleOCREngine.__init__` (right before real backend construction, defending against post-config tampering).
   - Supplying `textline_orientation_model_manifest` while `use_textline_orientation=False` fails closed.
5. **Unconfigured document-level models:**
   - `use_doc_orientation_classify` and `use_doc_unwarping` must be strict `bool` and are rejected when `True` because no local model directory fields exist and they alter page coordinates.

### Explicit limitation: filenames and shallow YAML do NOT prove executability

Even passing all file-existence, YAML-section, and SHA-256 checks does **not** guarantee that a model is executable by the installed PaddlePaddle/PaddleX runtime. In particular, this adapter does **not** verify:

- Compatibility between `inference.json`/`inference.pdmodel` operator graphs and the installed PaddlePaddle version (including PIR vs. legacy executor or oneDNN/MKLDNN issues).
- Consistency between graph tensor shapes/outputs and `inference.pdiparams` weights.
- Character-dictionary completeness or accuracy against `lang` defaults when `*_model_name` or `paddlex_config` is omitted.
- Real inference behavior, latency, memory footprint, or CER/WER accuracy.

Note also: **no checksums, model versions, or model identifiers were invented or hardcoded** anywhere in production code; tests use synthetic fixture files only.

## 4. Windows-compatible offline execution enforcement design (documented only — NOT configured)

No single environment variable guarantees offline execution. A production or qualified air-gapped Windows deployment should layer external controls:

| Control | Role in offline guarantee | Windows notes & trade-offs | Implementation status |
| --- | --- | --- | --- |
| **Windows Defender Firewall outbound rules** | Primary host-level network block preventing the OCR Python executable / worker process from opening outbound TCP/UDP connections (and blocking DNS where scoped). | Use a dedicated executable path (e.g., dedicated `.venv-ocr\Scripts\python.exe`) with an explicit outbound Block rule for Domain, Private, and Public profiles; verify no conflicting Allow rules override it. Also restrict loopback only if IPC is not needed. Requires administrator setup and periodic drift verification (Windows updates, alternate python launchers). | Documented only |
| **Dedicated restricted Windows execution account** | Limits filesystem access to read-only pre-provisioned model directories and isolates user-profile caches (`%USERPROFILE%\.paddlex`) from interactive accounts. | Run the OCR worker under a low-privilege service/local account with read/execute-only NTFS ACLs on the model root and venv, write access only to a scoped scratch/temp directory, and no interactive browser/proxy credentials. Combine with firewall scoping because accounts alone do not stop outbound sockets unless paired with firewall/WFP rules. | Documented only |
| **Container / network isolation** | Strongest reproducible boundary (`--network=none` or isolated vSwitch with zero egress routes). | On Windows hosts, Linux containers with `--network=none` (WSL2/Hyper-V/Docker) or Windows containers on an isolated host-only/internal network provide kernel-enforced egress isolation independent of Python library behavior. Best option for repeatable CI/air-gap qualification, though Windows GPU passthrough and container runtime choice add operational complexity. | Documented only |
| **Explicit model cache locations** | Prevents accidental fallback reads or writes to an unexpected user cache (`~/.paddlex`). | Set `PADDLE_PDX_CACHE_HOME` to a dedicated, empty (or strictly pre-populated read-only) directory controlled by the deployment account, and keep `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` set in the service/container environment prior to Python launch. Pair with explicit `*_model_dir` paths (and, once validated with real PaddleOCR 3.x, explicit `paddlex_config` YAML specifying `model_dir` and `model_name` for every submodule). | Documented only |
| **Pre-provisioned, read-only model directories** | Eliminates runtime download needs and detects tampering/drift. | Provision approved models out of band on an isolated staging host; record exact model names, upstream revisions, licenses, and SHA-256 digests in a signed `LocalModelManifest`; mount/copy read-only into the worker host; verify manifest digests at startup and before release promotion. | Manifest verification implemented (optional); provisioning/ACLs documented only |

### Recommended layered deployment sequence (future milestone)

1. Provision approved PP-OCRv5 model artifacts out of band in a dedicated staging step; record exact versions, licenses, and SHA-256 digests in versioned `LocalModelManifest` records.
2. Create an isolated Python 3.11 OCR environment (pinning verified `paddleocr`, `paddlex`, `paddlepaddle` — noting the Windows CPU PIR/oneDNN regression on `3.3.x` documented in M1.9.5A — and `opencv-contrib-python` rather than `opencv-python-headless`).
3. Run the OCR worker under a dedicated low-privilege account inside a `--network=none` container or behind explicit Windows Firewall outbound Block rules, with `PADDLE_PDX_CACHE_HOME` pointing to an isolated read-only location and `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` set before Python starts.
4. Require real runtime verification with packet capture / firewall-drop logging proving zero attempted outbound connections during import, initialization, and inference, plus a reproducible CER/WER fixture run.

## 5. Implementation vs. documentation summary

| Guarantee | Status |
| --- | --- |
| Explicit local directories required for every enabled model; omitted paths fail before backend import/construction | **Implemented & unit-tested** |
| Non-empty required files (`inference.json`/`inference.pdmodel`, `inference.pdiparams`, `inference.yml`/`inference.yaml`) checked and symlink-escape guarded | **Implemented & unit-tested** |
| Shallow role-specific `inference.yml` validation (`Global.model_name`, `PreProcess`, `PostProcess`, det `name`, rec `character_dict`) | **Implemented & unit-tested** (when `PyYAML` is present; UTF-8/non-empty always checked) |
| Optional `LocalModelManifest` schema validation and streaming SHA-256 verification (including re-check before real backend init) | **Implemented & unit-tested** |
| Policy renamed from `local_only` to `explicit_local_paths`; `local_only` rejected; `offline_execution_guaranteed = False` | **Implemented & unit-tested** |
| `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK` strictly documented and treated as connectivity-probe bypass only (not download prohibition) | **Implemented & unit-tested** |
| Existing mocked inference and `OCRAdapter.run(request)` compatibility preserved | **Implemented & unit-tested** |
| Windows Firewall rules, restricted accounts, container `--network=none`, `PADDLE_PDX_CACHE_HOME`, read-only model ACLs | **Documented only (not configured)** |
| Real PaddleOCR/PaddleX runtime executability, zero-network packet proof, `paddlex_config` model-name pinning, GPU/CUDA, CER/WER accuracy | **Not tested / remaining blocker** |

## 6. Test results

Environment: Windows 11, Python 3.13.11 (`paddleocr` and `paddle` absent), fresh writable pytest temp directories outside the workspace.

- **Focused tests:**

  ```powershell
  pytest -q tide-research/tests/test_document_pilot_paddleocr.py -o cache_dir=C:\Users\alena\AppData\Local\Temp\m195b-pytest-cache --basetemp=C:\Users\alena\AppData\Local\Temp\m195b-pytest-focused2
  ```

  Result: **`44 passed in 1.62s`** (exit code `0`, 0 warnings).

- **Full suite:**

  ```powershell
  pytest -q tide-research/tests -o cache_dir=C:\Users\alena\AppData\Local\Temp\m195b-pytest-cache --basetemp=C:\Users\alena\AppData\Local\Temp\m195b-pytest-full2
  ```

  Result: **`479 passed, 4 skipped in 123.93s (0:02:03)`** (exit code `0`, 0 warnings).

- **Whitespace checks:** Verified in final step (both `git diff --check` and direct scan across untracked touched/created files).

## 7. Remaining deployment requirements

1. Approve and provision real PP-OCRv5 detection, recognition (and, if needed, textline orientation) model artifacts with verified licenses, versions, and SHA-256 digests into `LocalModelManifest` records.
2. Decide whether manifests should become **mandatory** (rather than optional) before enabling real-backend initialization in production.
3. Verify exact installed `paddleocr` / `paddlex` / `paddlepaddle` behavior in an isolated Python 3.11 Windows environment (including resolving whether `*_model_name` or a full local `paddlex_config` YAML is required alongside `*_model_dir`, and testing `paddlepaddle==3.2.2` vs `3.3.1` with MKLDNN disabled).
4. Implement and test external offline enforcement (container `--network=none` or Windows Firewall outbound Block + restricted account + `PADDLE_PDX_CACHE_HOME`), confirming zero outbound network attempts during import, init, and inference.
5. Complete real-engine smoke test, resource/timeout/decoder sandboxing, coordinate verification (if textline orientation is ever enabled), and reproducible CER/WER accuracy evaluation.
