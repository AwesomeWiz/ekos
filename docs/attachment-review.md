# Attachment preview and upload review

Open http://127.0.0.1:5174/login after starting the existing [local review](local-v3-review.md). Sign in again after a backend restart. Use the eligible review account. A successful login alone does not establish access to the review snapshot.

## Configuration

Set the following environment variables before launching the backend. The frontend reads the authenticated GET /api/workspace/attachment-limits endpoint. Limits use 1,048,576 bytes per MiB. Chat and administrator preflight share the same upload policy. The latter excludes images and remains unavailable in the V3 review. Neither Office ingestion nor durable library publication is qualified. The proposed 100 MiB library document limit remains inactive.

| Variable | Default | Scope |
|---|---:|---|
| ATTACHMENT_PDF_MB | 25 | Per unencrypted PDF with installed extraction package |
| ATTACHMENT_IMAGE_MB | 20 | Per static PNG, JPEG or WebP with Pillow |
| ATTACHMENT_TEXT_MB | 10 | Per UTF-8 TXT or Markdown file |
| ATTACHMENT_CSV_MB | 25 | Per UTF-8 rectangular CSV, 2–64 columns |
| ATTACHMENT_TOTAL_MB | 100 | Sum of selected file bytes |
| ATTACHMENT_COUNT | 10 | Distinct filenames and contents |
| ATTACHMENT_PAGES | 100 | Per PDF |
| ATTACHMENT_ITEMS | 5000 | Typed PDF items per file |
| ATTACHMENT_PIXELS | 24000000 | Per raster or PDF image. Standalone image sides are also capped at 16,384 pixels |
| ATTACHMENT_ROWS | 500000 | Text lines or CSV rows per file. Physical lines are limited to 131,072 characters |
| ATTACHMENT_UPLOAD_SECONDS | 120 | Intake deadline |
| ATTACHMENT_WORK_SECONDS | 60 | Inspection deadline for the submission |
| ATTACHMENT_WORK_MB | 512 | Child-process memory ceiling via Windows job or Unix address-space limit |
| ATTACHMENT_CONCURRENCY | 2 | Simultaneous requests per backend process including intake |

After updating dependencies use npm.cmd ci in frontend and install backend/requirements.txt in the existing backend environment. The separately qualified document_extraction and pdfplumber dependencies are still required. Preview rendering uses a lazy PDF.js worker and canvas without scripting, form interaction, external document links or HTML embedding. Image decoding and PDF rendering are serialized. Thumbnail and expanded canvas sizes are bounded. PDFs are reopened for page changes to release worker resources. TXT and Markdown preview prefixes are bounded to 1 KiB and 32 KiB. CSV previews show up to five rows and four columns in the composer and 100 rows and 64 columns expanded, subject to the same byte caps. Preview is independent of extraction success.

POST /api/workspace/attachments takes multipart fields conversation, question and repeated files. The request envelope includes 128 KiB for framing beyond the file budget. The legacy JSON transport is limited to 3 MiB including base64. Large clients must use multipart. Untrusted filenames never become storage paths. Uploads stream to a request-specific temporary directory with cleanup on completion, rejection, timeout and interruption. A hard process crash can leave OS temporary files. Stopping the client request during extraction may leave the worker running until completion or timeout. No permanent server file handles, provider grants, model context or graph records are created. Browser File references remain in the tab for reopening and are excluded from session storage. No preview object URLs are created.

One PDF is read into the bounded worker at a time. The existing extractor visits pages and returns typed evidence. Complex PDFs may exceed the worker, page, image or item budgets even under the upload limit. TXT and CSV are read incrementally. Only the top five matching excerpts up to 500 characters each are returned. Images are validated and previewed without OCR or model inference. No attachment calculations or composite releases are enabled.

## Acceptance

Edge used the actual React app on 5174 and an authenticated disposable loopback FastAPI instance using the existing controlled fixture setup and a temporary test database. Browser requests were redirected to that instance for isolation. The real account and its grants were untouched. These figures are single local observations, not production guarantees. Worker duration covers subprocess communication including decoding and extraction. Peak working set comes from Windows process counters and excludes browser and API memory.

| PDF bytes | Pages | Worker seconds | Worker peak MiB | Selection to thumbnail ms | Largest sampled 20 ms timer gap |
|---:|---:|---:|---:|---:|---:|
| 999,799 | 2 | 1.234 | 38.3 | unmeasured | unmeasured |
| 5,186,589 | 4 | 1.141 | 45.4 | 1422 | 25 ms |
| 10,419,656 | 7 | 1.156 | 55.1 | 875 | 23 ms |
| 26,024,918 | 13 | 1.157 | 85.2 | 1407 | 30 ms |

The first submission also contained a PNG and CSV. All four returned HTTP 200 and text matching Relay. Checked actual rendered heading, illustration, colored table, second page, zoom, removal, submitted cards, reopening and reload clearing. Composer height grew from 56 to approximately 272 px. Reviewed local screenshots including sheet.png, composer.png, mobile.png, expanded-25.png, second.png, zoom.png, image.png, submitted.png, reopened.png, malformed.png and oversized.png. Sample data and captures are local test artifacts.

Frontend npm.cmd test -- --maxWorkers=2 passed 68 with two credential-dependent skips. The initial preview test needed to await the limits request. A concurrent run timed out on a separate chat test. The final run passed without changing its timeout. npm.cmd run build passed. The initial bundle went from 341.08 to 348.09 kB, gzip 108.00 to 110.46 kB. PDF.js 451.89 kB and its worker 1,271.92 kB load on demand.

Focused backend pytest passed 15 with two deprecation warnings across test_workspace.py, test_attachment_limits.py, test_review_refinement.py, test_native_knowledge.py and test_controlled_conversation.py. Checks included actual multipart requests, PNG/JPEG/WebP validation, malformed files, oversized requests, configured limits, duplicate content, unauthenticated rejection, simulated stream disconnect and temporary directory cleanup. An additional authenticated loopback multipart boundary check streamed ten distinct 10 MiB CSV files. The server accepted 104,857,600 bytes in 4.55 seconds, confirmed ten inventory records and returned five excerpts. The worker took 3.406 seconds and peaked at 17.8 MiB. Adding one byte to the final file returned HTTP 413. This was a single-request boundary check, without a concurrent saturation test. No production certification is implied.
