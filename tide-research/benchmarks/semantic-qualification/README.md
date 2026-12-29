# Semantic qualification · uncommitted review

Application d48e4a3028c49d52b6aedef42f987120929e05a9. Research 4589ae24ec8ad2d736c85644d7291e2afc3bcf61. No production installation.

## Routing

[compiler.patch](compiler.patch) separates the standalone after check from explicit time markers. A full match of a small remaining-count grammar with an aggregate reduction goes to STOP. This preserves missing information until a balance operator and supported typed inputs exist. It never strips a suffix or substitutes a current answer. Dates, arbitrary after clauses, historical corrections and all existing typed operations retain their old paths. No attempt to infer whether a generic named event changes a balance. Compare the 20 new test cases, four failing before and all passing after, with the entire integration-tests run of 154 passes and one ReportLab deprecation warning. The first incomplete environment lacked ReportLab and Git repository trust. The final run used the existing t2 vendor folder and process-scoped trust for the pinned application.

[checks.py](checks.py) replayed all original inputs. Only registry#7, registry#17 and registry#27 changed from temporal to missing. The resulting 54 missing and six temporal responses still supply zero business answers. No change to published CB-3 results.

## Frozen extraction

[Inputs](inputs.json) and [scoring truth](gold.json) were created with exclusive writes before inference. SHA-256 pins in replay.py and score.py. Sixteen new synthetic documents held out from the unchanged semantic-review grammar. The same implementer authored the labels. This is a small regression set without independent annotation. Four bundled memos contain 14 claims, four standalone memos contain four and eight are negative controls. Ticket counts use the implicit ticket unit in open and closed statements. Unsupported kilograms and USD are negative controls. No general unit conversion.

|Output|Exact precision|Recall|Negative documents with no emitted proposal|
|---|---:|---:|---:|
|Unchanged deterministic parser|14/14|14/18|8/8|
|Local raw model kind and exact quote|0/19|0/18|0/8|
|Validated local model claims|Undefined, none emitted|0/18|8/8|

All 14 recovered claims exactly matched type, fields, quote and span, with a unique source ID, page zero and SHA-256 of the source text attached by the caller. Spans are zero-based half-open character offsets. All four standalone positives were missed because parse requires an entire memo shape. Raw model errors included spurious dates, whole-document quotes and wrong kinds. All 11 proposals on negative documents were rejected. The checks do not establish enterprise truth, completeness, authorization or temporal publication. No derived ownership or balance was released.

[Metrics](local-metrics.json) and [local raw results](local.jsonl) cover 16 Qwen3:1.7b calls, 1,607 prompt and 855 generated tokens, 21.155 seconds summed HTTP wall time. Separate [published six-document run](../semantic-review/proposals.json) retained. Do not combine the sets.

## Reproduction and replay

Use Python 3.12 without -O in this folder. Follow ../cb3/REPLAY.md for public data and set PYTHONPATH to the sibling semantic-review, the disposable app/tide-research, then the original integration tide-research, its tests and backend with existing vendor dependencies. Use a clean scratch copy for regeneration. Do not send gold.json to any model.

1. Verify SHA256SUMS using raw bytes. Do not regenerate frozen inputs. Run python -B score.py local and python -B original.py offline. The latter validates the six published local inputs and produces per-model request batches. Export the held-out batches with python -B replay.py local, python -B replay.py mlx and python -B replay.py coder. All hashes exclude the model name. Each request uses the same local prompt, seed 17, temperature zero, 4096 context, 320 output cap, JSON mode and thinking disabled. Only local --local-run can invoke the fixed loopback model and refuses to overwrite results.
2. No remote networking in this adapter. The current QualificationAdapter permits only the original procedural visual corpus. Antony must separately approve the text corpus and both model profiles, verified HTTPS origin and mTLS, runtime and digest, owner scope, retention and replay controls. After successful qualification, the admitted runner must support the same payload options and preserve model and scope evidence. Otherwise mark incomparable. Import one ordered JSONL record per input using the local.jsonl schema as mlx.jsonl or coder.jsonl and run python -B score.py mlx or coder offline. Scoring checks pairing, not endpoint attestation. Never interpret imported files alone as qualification. Prioritize the held-out extraction replay. Keep broader reader comparisons pending.
3. For compiler reproduction archive only tide-research/intelligence and tide-research/integration-tests from the pinned application root into copy.zip, expand under app, and run python -B patch.py once to reproduce the diff, or apply compiler.patch in a disposable clean checkout. Run python -B -m pytest -q -p no:cacheprovider app/tide-research/integration-tests and python -B checks.py with disposable code first. No receipt, coverage, security or storage changes.

## Handover

Arnold d23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2 and Antony c9b6117af5ead71fd25396830b5bacd7dc4cea60 remain at FI-2 pins. Preserve Q-C1 and C-02 failures, all four C-09 guards and the productization transactional recheck. Source-qualified coverage, instance identity and lineage agreement, native witnesses, transitive authorization and certified recipient release are separate integration work. Alen e3b48ea45a6c49ddb05e799682ae53a3cf31f4ba completes the scoped Document Pilot. Cross-account OCR and GPU are optional deferred capabilities.
