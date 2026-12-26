# M1.9.3 PaddleOCR adapter

## Status

The optional PaddleOCR adapter and mocked integration tests are implemented. PaddleOCR and PaddlePaddle were absent from both inspected Python environments, so no real model inference or accuracy evaluation ran. Mocked tests demonstrate adapter behavior only; production OCR qualification remains outstanding.

## Adapter boundary and supported API

`PaddleOCREngine` implements the existing injected `OCREngine` protocol. Its default constructor lazily imports `paddleocr.PaddleOCR` and PaddlePaddle, requires a PaddleOCR 3.x package version, and configures the 3.x `predict(input=ndarray)` API. It parses one result dictionary using `rec_texts`, optional `rec_scores`, and `rec_boxes`. PaddleOCR 2.x is intentionally unsupported. The runtime result schema is validated strictly; unexpected or malformed output is rejected without logging document text.

Configuration includes language, `cpu`/`gpu` device, orientation/unwarping switches (default false), and detector side limit. The adapter decodes request image bytes with OpenCV, so OpenCV is also a runtime requirement. PaddleOCR, PaddlePaddle, and OpenCV remain optional until the engine is instantiated/called; ordinary document-pilot imports do not import PaddleOCR.

## Coordinates and confidence

PaddleOCR 3.x `rec_boxes` are pixel rectangles `[x_min,y_min,x_max,y_max]`. They are range checked against the decoded image dimensions and normalized by image width and height for the existing OCRAdapter's registered page-region mapping. Reading order is deterministic by top, left, then original result index. Scores are retained when supplied and remain `None` when absent. Polygon geometry is reduced to PaddleOCR's axis-aligned `rec_boxes`; this adapter does not support transformed image coordinates. Document orientation, unwarping, and text-line orientation are disabled by default and must remain disabled for the current coordinate guarantee. Any preprocessing, crop, or rotation transform needs a separately verified coordinate mapping before enabling it.

## Availability and setup

Checked on Windows with Python 3.13.11 active environment and the workspace `.venv`: `paddleocr` and `paddle` were absent from both. No real-engine smoke test ran. No packages or models were installed or downloaded.

For a later controlled CPU setup, create a dedicated environment and install a pinned PaddleOCR 3.x release, its compatible CPU PaddlePaddle release, and OpenCV. For example (versions must be selected and compatibility checked for the target platform):

```powershell
python -m venv .venv-ocr
.\.venv-ocr\Scripts\python.exe -m pip install "paddlepaddle==<approved-cpu-version>" "paddleocr==<approved-3.x-version>" "opencv-python-headless==<approved-version>"
```

PaddleOCR may fetch model weights on first initialization unless explicit local model directories are configured. Before inference, provision approved model files out of band, record their versions/digests, and configure local paths through the supported PaddleOCR API; this adapter does not currently expose model-directory arguments. Therefore a controlled real run also requires extending configuration for locally provisioned model paths or managing PaddleOCR's documented local cache explicitly. Do not run the smoke test until weights are present and network/download behavior is disabled or otherwise controlled.

## Tests and evaluation

The dedicated tests use an injected fake backend and handcrafted PaddleOCR 3.x-shaped result objects. They cover configuration, initialization injection, ordering, normalized boxes, confidence presence/absence, empty output, malformed data, optional dependency absence, and end-to-end registration through the existing M1.9.1 repository. They are not real recognition evidence. No reproducible raster ground-truth fixture or CER/WER measurement is claimed. A later accuracy run should use a checked-in or deterministically generated PNG with language and dimensions recorded, exact expected text annotations, and report CER/WER alongside the fixture/model digests and inference environment.

## Limitations

Only PaddleOCR 3.x pipeline output is supported. GPU initialization, runtime/model compatibility, local model path configuration, model licensing, resource consumption, image decoder safety, real inference behavior, and accuracy remain unverified. No production qualification is claimed.
