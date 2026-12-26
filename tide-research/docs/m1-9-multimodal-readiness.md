# M1.9 Multimodal readiness investigation

**Status: read-only environment assessment.** No packages or models were installed or downloaded. No document-pilot code, tests, fixtures, or existing reports were changed. The only intended change is this report.

## Scope and inspected material

Pilot code reviewed:

- `tide-research/tide/document_pilot/__init__.py`, `extract.py`, `models.py`, `normalize.py`, `validation.py`, and `normalization.md`.
- `source_revisions.py`, `locators.py`, `lineage.py`, `citations.py`, `authorization.py`, and `preview.py`.
- `pdf_extract.py` and `tide-research/tests/test_document_pilot_pdf.py`.

Pilot/research design and runtime material reviewed:

- `tide-research/docs/m1-8-pdf-extraction-pilot.md` and `m1-8-pdf-extraction-readiness.md`.
- `tide-research/docs/research/local-model-inference-r4.md` and `multimodal-reasoning-r5.md`.
- `tide-research/model_runtime/contracts.py`, `registry.py`, `providers/ollama.py`, `tide-research/benchmarks/models/config-v1.json`, and model runtime tests.
- `docs/ai_pipeline.md` and `docs/architecture.md`.
- `tide-research/pyproject.toml`, `backend/requirements.txt`, and the workspace inventory of requirements, Python, lock, environment, Docker, and frontend manifests.

## Environment observed

Observed on 2026-12-21 using the active `python` interpreter and the workspace `.venv` (Python 3.13.11). These are local observations, not a reproducible dependency lock.

| Capability/runtime | Active interpreter | Workspace `.venv` | Finding |
| --- | --- | --- | --- |
| PyMuPDF / MuPDF | PyMuPDF 1.28.0; binding reports MuPDF 1.29.0 | Not installed | The M1.8 parser is callable only from the active interpreter in this environment. |
| Pillow | 12.1.0 | Not installed | Available for image operations in active Python; not declared. |
| OpenCV (`opencv-python`) | 4.13.0.90 | Not installed | Available in active Python; no pilot preprocessing adapter exists. |
| ONNX Runtime | Not installed | 1.30.0; providers `AzureExecutionProvider`, `CPUExecutionProvider` | Runtime only in `.venv`; no OCR/VLM model or model adapter was found there. |
| PyTorch / torchvision / Transformers / sentence-transformers | Not installed | Not installed | No active local PyTorch or Transformers model runtime. |
| Tesseract / tessdata / pytesseract / OCRmyPDF | No Python package or executable found; checked PATH and usual Windows install locations | Not installed | No usable Tesseract OCR stack or language data. |
| EasyOCR / PaddleOCR / PaddlePaddle / docTR / keras-ocr / RapidOCR | Not installed | Not installed | No usable package/model stack for these OCR alternatives. |
| PDF/table packages: pypdf, pdfplumber, pdfminer.six, Camelot, tabula-py, img2table | Not installed | Not installed | No additional PDF/table package was available. |
| Ollama CLI/server | CLI absent; no Ollama/model process; `http://127.0.0.1:11434/api/version` unavailable | CLI/package absent | No reachable local Ollama runtime. |
| NVIDIA GPU | NVIDIA GeForce RTX 4050 Laptop GPU; 6,141 MiB total, 5,920 MiB free at observation; driver 621.47 | Same host | Hardware is present, but no VLM runtime or loaded model is available. |

No model files were found at the R4-configured BGE cache path or the checked standard Ollama, Hugging Face, and Torch cache paths. No `OLLAMA_MODELS`, `OLLAMA_HOST`, `HF_HOME`, `HUGGINGFACE_HUB_CACHE`, or `TRANSFORMERS_CACHE` override was present. This is a bounded local-path check, not a whole-disk forensic search.

The R4 configuration names `qwen3:1.7b` for text/chat/stream/structured operations only and names `BAAI/bge-base-en-v1.5` for embeddings. Neither is an installed model in the environment checked here; neither is configured as vision-capable. R4's research report records an earlier BGE CPU run and a timed-out Ollama endpoint, but those historical measurements do not match the current active interpreter and cache observations. They are not evidence that a model is presently available. **No local vision model was identified.**

Dependency configuration is not multimodal-ready: `tide-research/pyproject.toml` contains pytest configuration but no project dependencies, and `backend/requirements.txt` does not declare the listed OCR, image, PDF, or model libraries. The only other manifests found in the workspace inventory were `frontend/package.json`; no Python lock/environment manifest was found. The `.venv`'s ONNX Runtime alone does not provide an OCR or vision model.

## OCR capability matrix

| Option | Installed/version | What is available here | Readiness |
| --- | --- | --- | --- |
| Tesseract | No executable, tessdata, or `pytesseract` | Nothing callable | Not ready. Need engine binary, explicitly provisioned language packs, version pin, timeout/memory limits, and OCR output/provenance contract. |
| EasyOCR | `easyocr` and PyTorch absent | Nothing callable | Not ready; package availability would also not establish cached detector/recognizer weights or supported languages. |
| PaddleOCR | `paddleocr` and `paddlepaddle` absent | Nothing callable | Not ready; model download/runtime/device compatibility would need controlled provisioning and exact versioning. |
| docTR | `python-doctr` absent; PyTorch/TF stack absent | Nothing callable | Not ready. Detection/recognition models and backend versions are not present. |
| RapidOCR / ONNX OCR | `rapidocr-onnxruntime` absent; ONNX Runtime 1.30.0 exists only in `.venv` | Runtime but no OCR wrapper or OCR model artifacts | Plausible lightweight future option, but no recognition or model behavior can be claimed from a bare runtime. |
| Windows OCR API | Windows host | Not exercised or wrapped by the pilot | Not counted as available OCR. It would introduce OS-specific behavior, deployment and versioning decisions. |
| PyMuPDF OCR entry point | PyMuPDF 1.28.0 in active interpreter | Earlier readiness probe found OCR fails without Tesseract/tessdata | Not usable for OCR in this host setup. M1.8's PDF adapter intentionally never invokes OCR. |

There is currently no OCR path to produce text from scanned/image-only PDF pages. M1.8 labels such pages and preserves extracted image bytes where possible; it must not be represented as OCR output.

## Vision-model capability matrix

| Option | Availability | Image/structured capability | Assessment |
| --- | --- | --- | --- |
| Ollama local VLM | CLI and service absent; loopback endpoint unavailable; no local Ollama model cache found | No model to probe for image support, schema output, limits, or grounding | No currently runnable VLM. R4 configuration's `qwen3:1.7b` is declared text-only and not installed. |
| R4 isolated Ollama research adapter | Source exists in `tide-research/model_runtime/providers/ollama.py`; runtime not reachable | Accepts bounded validated PNG inputs, checks a probed `vision` capability, can request structured JSON Schema output, and keeps image bytes/locators out of repr/log paths | Interface behavior was exercised using synthetic inputs and mocked HTTP responses, not a real VLM. It has no connection to document-pilot revisions/lineage by default and is not production authorization. |
| Transformers / PyTorch VLM | Neither framework installed; no candidate weights found | None | Not ready to host local models. |
| ONNX Runtime | `.venv` only, version 1.30.0; CPU and Azure providers | Generic graph runtime only; no multimodal model/config/processor found | Does not itself imply a vision-language model. |
| NVIDIA GPU | RTX 4050 Laptop GPU, 6 GiB reported | Hardware only | Could support some quantized/small VLMs after runtime/model selection, fit measurement, licensing review, and evaluation. No performance or fit claim is made. |

R4's `VisionProvider` is a useful isolated research seam. It has typed image kinds (including page, chart, diagram, flowchart, and table), validated inline PNG inputs, declared image/token budgets, model revision identity, and JSON Schema validation. R4 explicitly reports synthetic/mock vision verification and no real VLM inference. A model's advertised vision flag is not sufficient: require exact artifact digest/tag, runtime/model metadata, capability probe, and a functional task check before enabling a candidate.

The current R4 Ollama adapter uses local HTTP and requires an offline-runtime attestation before dispatch. The configuration presently has `offline_attested: false`; and the adapter's existence does not prove an endpoint is local-only. Any future usage must retain that boundary and independently verify the configured runtime, model artifact, network policy, and authorization. Do not treat a localhost URL as proof that the model backend cannot reach a remote service.

## Image preprocessing, tables, and diagrams

### Image preprocessing

Pillow 12.1.0 and OpenCV 4.13.0.90 are installed in active Python, not in `.venv` and not declared. They can support image decoding, resizing, rotation, color conversion, thresholding, deskew candidates, crops, and format conversion, but none of those transformations is currently implemented in the document pilot. Each produced crop/render/preprocessed image would be a new immutable derivative with its own bytes digest and configuration/version metadata. Preserve the original embedded image and PDF bytes. Record the exact resize, crop, rotation, color, DPI, and format settings. A coordinate mapping is valid only when a deterministic geometric transform is retained and verified; otherwise mark the mapping unavailable. Do not state that enhancement improves recognition without an evaluation.

### Tables

PyMuPDF 1.28.0 is the only available table-related API in this environment. M1.8 calls `Page.find_tables()` and emits a heuristic table-region bounding box and detector name only; its tests use a synthetic ruled grid. The current pilot does **not** preserve cells, rows, cell text, merged-cell structure, reading order, or semantic header relationships. PyMuPDF's API can return table/cell groupings, but those are parser heuristics and have not been validated for the pilot beyond detecting a synthetic table-like region. Camelot, tabula-py, pdfplumber, pdfminer.six, and img2table are absent. A future table path should compare native PDF geometry extraction with OCR-plus-table-structure options on authored fixtures covering ruled/borderless tables, merged cells, rotation, scans, and multi-page continuation. It must keep cell geometry and cell text separate and cite exact source regions; extraction output is not verified just because it conforms to a schema.

### Diagrams

No diagram-specific parser, graph extraction package, VLM, or model weights are available. A future local vision-language approach could submit a bounded page or explicit crop to a verified local VLM and request a strict typed observation such as visible labels, symbols, and directed/undirected edge candidates, each linked to a source region only when that model or a deterministic image transform supplies a verifiable mapping. Model-inferred edges, label associations, and flow direction are interpretations, not observed native facts. A JSON Schema can reject malformed shape but cannot establish that a node, arrow, relation, or coordinate is correct. The evidence-support research document's diagram operations depend on reviewed/typed diagram edges and explicit locators; its authored fixtures and mocked assessor do not provide local diagram perception.

Do not allow a vision model to execute tools, fetch URLs, or convert embedded instructions into commands. Treat text and symbols inside the image as untrusted content; prompt injection, hidden layers, adversarial visual content, OCR errors, hallucinated relationships, and model bias remain possible.

## M1.8 sidecar and provenance sufficiency

M1.8 already supplies a useful observation boundary:

- `PdfExtractionOutput` carries the original input SHA-256, extractor ID/version, native `ExtractionResult`, page metadata, text blocks, image occurrences, heuristic table regions, and diagnostics.
- Images retain encoded bytes, their content SHA-256, page identity/index/number, occurrence index, xref when available, and a bbox where reported. Text blocks and pages likewise have extraction-local page/block IDs and parser geometry.
- These structures are immutable Python records; image bytes are retained in the output object.

This is **not sufficient as a durable or directly citable provenance contract**:

1. The PDF sidecar has no tenant, `SourceIdentity`, `RevisionIdentity`, or typed `ExtractionIdentity` field. Its input digest and parser ID/version can be matched to a source revision and its extraction identity in-process, but this binding is a caller responsibility.
2. `SourceRevision` retains original bytes, exact source/revision and extraction identities, and normalized native text. It has no PDF sidecar field; storing the sidecar with an in-memory result is not durable retention.
3. `SourceLocator` can target page, text region, or text block offsets. It cannot name an image occurrence or bbox/polygon, define crop pixel coordinates, or encode page-to-crop transforms. M1.8 bboxes cannot be passed through current citation/preview locator validation as exact geometric citations.
4. `DerivativeRecord` and `LocatorMapping` provide a useful provisional immutable lineage scaffold with exact parent references, transformation metadata/version, digests and explicit `PRESERVED`/`UNAVAILABLE` locator mapping status. But current mappings use the existing source text locator; they do not define image, page-region, OCR token/line/word, table-cell, or diagram-node locators or artifact storage.
5. Citations resolve exact revisions and text locators. Authorization and preview are isolated pilot seams; they do not authorize new multimodal artifact kinds today. A derivative must be independently evaluated with its relevant parent lineage. Do not copy permissions or assume permission inheritance.

Before an OCR/VLM/table result can be cited, add an approved or explicitly provisional typed binding from the exact source tenant/source/revision and exact `ExtractionIdentity` to the retained M1.8 sidecar, then define revision-bound page/image/region locators and their coordinate transforms. Missing/stale/ambiguous linkage must fail closed as unavailable; never fall back to the latest source revision or infer parents from visual/content similarity.

## Recommended replaceable architecture

Keep acquisition, native extraction, deterministic preprocessing, task-specific inference, validation, and authorization as separate replaceable adapters:

1. **Anchor input.** Preserve the exact original document bytes and existing PDF image bytes immutably. Bind the PDF result and sidecar to the exact `SourceRevision` and `ExtractionIdentity` through an explicit repository adapter. Check tenant/resource authorization before exposing source bytes or images to a processor.
2. **Retain native observations.** Keep M1.8 native text and PDF geometry unchanged. Store sidecar and image occurrence references/digests as versioned extraction metadata; do not overwrite native text with OCR or a model summary.
3. **Preprocess explicitly.** A renderer/cropper accepts exact source revision, page/image occurrence, validated region, target dimensions, and preprocessing config. It emits a new derivative with original-parent references, output digest, tool/version, configuration digest, creation timestamp, and transform provenance. Enforce pixel, dimension, frame, total bytes, CPU and time budgets.
4. **Run independent task ports.** Define replaceable interfaces for OCR transcription, image description, table structure extraction, and diagram interpretation. Each receives an authorized exact input artifact and returns a typed immutable result. Do not combine unlike results in one text field. OCR lines/words, image-description statements, table cells, and diagram graph hypotheses remain distinct artifact kinds and can be independently retried/versioned.
5. **Record full derivation metadata.** Each result records exact tenant and source revision, source extraction identity, page/region/image locator, parent derivative lineage where applicable, tool/model name and immutable version/digest, runtime version, prompt/template identifier/version and digest, preprocessing pipeline/version and digest, schema version, configuration digest, input/output content digests, and creation/evaluation timestamps. Use distinct identities for source, revision, extraction, derived artifact, and citation. Keep identity/digest/serialization strategies injectable until owners approve them.
6. **Separate observation from interpretation.** Mark whether a field is a native parser observation, OCR transcription, human-reviewed value, or model-generated interpretation. Preserve raw and normalized text separately. Store per-item confidence/uncertainty and evidence where the engine supports them, including the provider's semantics; mark unsupported confidence as unknown. Do not relabel self-reported scores as calibrated probabilities. Model output cannot fabricate a page/crop/region coordinate. If an output has no verified grounding mapping, set mapping unavailable.
7. **Validate before publication.** Validate strict output structure, resource bounds, parent/revision/extraction references, digest consistency, coordinate bounds, and task-specific invariants. A syntactically valid schema is not factual verification. Add human-reviewed fixtures, held-out accuracy measures, calibration and error analysis before using outputs as evidence.
8. **Authorize every read.** Use the provisional authorization seam only as an experimental adapter and replace it when the approved production interface exists. Authorize each derivative independently and pass exact lineage for policy evaluation. Reauthorize citations and preview at disclosure time. Parent access is an input to policy evaluation, not an automatic permission rule.
9. **Publish append-only artifacts.** Treat a changed model, prompt, preprocessing setting, parser, or output as a new derived artifact with new lineage. Never mutate prior outputs; never update the PDF source revision's native extraction to reflect generated interpretations.

## Resource and security risks

- **Native parser and decompression attacks:** malformed PDFs/images, huge object graphs, decompression bombs, pathological fonts, excessive dimensions, nested/animated formats, and parser CVEs. Run parsers/renderers in an isolated worker with strict memory, CPU, wall-time, file, page, pixel, image, block, text, and output-byte budgets. M1.8 limits output counts/bytes but do not sandbox parser execution or decoded pixel allocation.
- **Untrusted content and prompt injection:** embedded image text may contain instructions. Treat all OCR/VLM content as quoted untrusted evidence, never system policy or tool instructions. No filesystem, shell, database, URL, or connector tool capability should be available to a vision model.
- **Privacy and authorization:** page/image/model inputs can expose sensitive document content. Enforce tenant/resource checks before dispatch and before returning results; no derivative permission inheritance. Avoid content in logs, audit metadata, telemetry, exceptions, or provider traces. Confirm where model computation and telemetry occur; verify offline claims and prevent fallback to remote endpoints.
- **Model and supply-chain risk:** pin model digest, runtime and processor version; verify license and provenance; model tag alone is mutable. Keep prompt/schema/preprocessing versions and randomization/decoding parameters. A schema does not stop hallucinations.
- **Grounding and locator risk:** rotations, crops, rasterization, scaling and deskew change coordinates. Persist reversible transforms and source region links or declare mapping unavailable. A model-generated coordinate is not proof of visual grounding.
- **Resource/cost risk:** bound input image count and dimensions, total decoded pixels, resize/crop count, output tokens/bytes, number of crops and inference calls, concurrency, deadlines and GPU memory. Avoid rendering every page at high resolution by default. Record incomplete/failed attempts rather than silently accepting partial outputs.

## Staged implementation plan

1. **Contract and fixture gate:** obtain owner decisions on derivative schema, identity/serialization, locator geometry, retention, authorization, OCR engine, VLM provider/model, allowed data flow, confidence semantics, and evaluation criteria. Author synthetic fixtures and independent expected annotations.
2. **Revision-bound asset adapter:** add immutable sidecar/image persistence and explicit exact-revision/extraction binding without changing native extraction. Add geometry/image locators, transform representation, diagnostics, and tests for rotation/crop bounds, stale revisions, tenant mismatch, missing assets, and unavailable mappings.
3. **Deterministic preprocessing:** render/crop a requested page or image occurrence with explicit bounded settings; store output bytes/digest and exact reversible mappings as lineage derivatives. Verify no fabricated or out-of-bounds region references.
4. **OCR pilot:** after selecting/provisioning one engine and languages, emit OCR as a separate transcription derivative with engine/version, recognition settings, per-page/line/word structures and confidence/uncertainty when supported. Compare against labeled scanned fixtures; leave native PDF text intact.
5. **VLM pilot:** after approval and verified local model availability, implement the R4-like vision port as a replaceable adapter using exact model/runtime digest, bounded image input, versioned prompts/schemas and structured outputs. Pilot image descriptions and diagram hypotheses independently; do not use outputs as facts without evaluation/review.
6. **Table pilot:** evaluate native geometry/table detection and OCR-plus-structure extraction separately. Preserve cell text, geometry, row/column hypotheses, headers, spans, confidence, and source locators. Mark heuristic/model-derived fields distinctly; test ruled, borderless, merged, rotated and scanned cases.
7. **Policy/citation/preview integration:** extend the approved authorization boundary and exact-revision citation/preview model for artifact-specific resources. Reauthorize every derivative; expose no content or metadata until exact resource checks pass. Do not codify permission inheritance in this research milestone.
8. **Evaluation and deployment gate:** benchmark quality, grounding, abstention, latency, memory, privacy and failure modes on authored development/tuning and blinded held-out fixtures. Require operational sandboxing and dependency/model supply-chain approval before any deployment claim.

## Limitations and unresolved decisions

- There is no currently runnable OCR engine, OCR model, local VLM, or table-specific library in the inspected environment. Pillow/OpenCV, PyMuPDF `find_tables()`, generic ONNX Runtime, and a GPU are tools/hardware, not task models or validated behavior.
- The existing R4 VisionProvider/Ollama implementation is experimental and its vision behavior was mocked; no real VLM task was executed in this environment. It is not an approved document-pilot or production contract.
- M1.8 preserves page/image sidecar information in its returned object, but the source revision repository does not retain that sidecar and existing locators cannot target image or geometric regions. Exact artifact provenance cannot be durable/citable until that join is designed.
- M1.8 does not implement OCR, rendered page assets, image understanding, semantic table extraction, diagram parsing, confidence calibration, isolation, or model provenance.
- Owners must decide supported packages and versions, artifact/model license and supply-chain policy, offline/remote behavior, tenant authorization and revocation semantics, exact derivative schemas/identities/digests/serialization/retention, locator geometry and crop transforms, OCR language and confidence requirements, table/diagram schemas and review requirements, confidence interpretation, resource limits, fixture ownership, benchmark thresholds, and approved production migration path.
- Historical R4 benchmark statements do not establish current local model availability. Environment findings in this report are limited to the named interpreters, checked packages, standard cache locations, PATH, GPU query, and Ollama loopback endpoint on the observation date.

