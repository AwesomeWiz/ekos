# M1.9.5D.1 — OCR Model Integrity Hardening

**Status: implemented and tested with synthetic models on Windows. No real model artifact is approved, so the adapter currently refuses every real model. No model weights were downloaded and no OCR inference was run. This is not a production-readiness claim.**

> **Audit correction (independent M1.9.5D.1 review).** An independent read-only audit disproved two integrity guarantees that earlier drafts of this report made, and found a permission weakness in the OCR virtual environment. The corrections are folded into sections 2, 6 and 9, and the audit findings are collected in the new section 10. **Same-user interference is not a security boundary in D.1** (see §9.9 and §10). Treat the earlier wording "the bytes loaded are the bytes verified … even if other ordinary processes interfere" as withdrawn; it is replaced by §6 and §10.1.

This report supersedes the statements in the M1.9.5A, M1.9.5B and M1.9.5C.1 reports that manifests are optional, that `inference.pdmodel` is accepted, and that `model_id` is a caller-chosen label.

## 1. Previous vulnerability

A manifest could approve `inference.pdmodel` while an unlisted `inference.json` sat in the same directory. The adapter checked only the listed files. PaddleX prefers `inference.json`, so it loaded the unchecked graph, and results still carried the approved model's name and version. The M1.9.5C.1 audit reproduced this.

Related weaknesses were optional manifests, models of the wrong type passing the role checks, and a gap between checking files and loading them.

## 2. Threat model

| Actor or event | Covered? |
| --- | --- |
| Extra, missing, altered or mixed-format files in a model directory | Yes |
| Links or junctions inside the model directory, or as the directory itself | Yes |
| Files replaced after configuration, during copying or before loading | Yes |
| Another process *changing the bytes of*, deleting, truncating or renaming an already-staged and locked file during loading | Yes, on Windows (share lock) |
| A **same-user** process redirecting a staging path (junction/symlink) between copy and load so the handle and the loaded path differ | **No** — see §9.9 and §10.1 |
| Another ordinary user *of a different account* reaching the staging directory | Yes, through its ACL |
| Another ordinary user of a different account modifying the installed OCR runtime code (venv) | **No** — see §9.10 and §10.2 |
| A wrong or unapproved model with convincing labels | Yes |
| An administrator, kernel code, or a process that can control this one | No |
| A process running as the **same user** as this one | No — same-user is not a boundary (§9.9) |
| Code already running inside this Python process | No |
| An artifact that was malicious when reviewers approved it | No |

## 3. Remediation

1. **Mandatory manifests.** Detection and recognition always need one. Textline orientation needs one when enabled.
2. **Approved artifacts.** The model's name must be on the list for its role, and its exact files must have a reviewed fingerprint.
3. **Exact inventory.** The directory must contain exactly the files in the manifest. Subdirectories and links are rejected.
4. **One graph format.** Only `inference.json` is supported. PaddleX always prefers it, so another graph file cannot take its place.
5. **Verified staging.** PaddleOCR loads only from a private, locked, re-verified copy.

There is no fallback for any of these. A failure stops configuration or engine construction.

## 4. Manifest schema

`LocalModelManifest` is a Python object. There is no manifest file format yet. Unknown or missing fields raise `TypeError`.

| Field | Rule |
| --- | --- |
| `model_id` | Exact PaddleX model name; must be on the role's list and equal `Global.model_name` in `inference.yml` |
| `model_version` | Must equal the version recorded with the approved fingerprint |
| `model_dir` | Must be the configured directory |
| `required_files` | Every file in the directory, without duplicates |
| `sha256_checksums` | One lowercase SHA-256 per listed file |

| Files | Handling |
| --- | --- |
| `inference.json`, `inference.pdiparams`, `inference.yml` | Required, verified and staged |
| `.gitattributes`, `README.md`, `config.json` | Optional. Must be listed and verified if present; never staged |
| Anything else | Rejected |

The optional names are ones expected in published model repositories. That expectation has not been checked against a real download.

## 5. Allowlist and approval

`APPROVED_MODELS` in `paddleocr_engine.py` maps role, then model name, then artifact fingerprint to version. It separates three things:

- **Configuration:** the name `inference.yml` declares. It must be consistent, but proves nothing.
- **Name:** whether that model type is allowed in that role.
- **Identity:** whether these exact files were reviewed. The fingerprint is a SHA-256 over the names and digests of the three required files.

| Role | Allowed names |
| --- | --- |
| Detection | PP-OCRv5 server and mobile; PP-OCRv6 medium, small and tiny |
| Recognition | PP-OCRv5 server and mobile; the 11 PP-OCRv5 language models; PP-OCRv6 medium, small and tiny |
| Textline orientation | `PP-LCNet_x0_25_textline_ori`, `PP-LCNet_x1_0_textline_ori` |

**Every name currently has no approved fingerprint.** No real artifact has been obtained, so there is nothing genuine to approve, and none was invented.

To approve a model:

1. Obtain it out of band. Record its source, upstream revision and license.
2. Compare its files with digests published by the upstream project, where available. A digest computed only from your own download proves consistency, not origin.
3. Build a `LocalModelManifest` and compute `model_fingerprint(manifest)`.
4. Add the fingerprint and version under the correct role and name, through code review by someone other than the person who obtained the files. A new model name also needs its role compatibility checked against the installed PaddleX.
5. Update `test_shipped_registry_approves_no_artifacts`, which deliberately fails when the registry changes, and rerun all checks.

## 6. Staging procedure

`model_staging.py` performs these steps each time a real engine is built:

1. Verify the source directory's inventory, digests, approval and declared name.
2. Create a randomly named directory whose ACL allows only the owner, Administrators and SYSTEM, inheriting nothing. `tempfile.mkdtemp` is not used: on the Python 3.11.9 runtime it inherited modify access for another local group.
3. Copy the three required files.
4. Open each copy with a Windows share mode that denies write, delete and rename to every process. If another process has the file open or mapped for writing, this fails.
5. Recheck the inventory, and hash each file through its locked handle.
6. Construct PaddleOCR using the staged paths only.
7. Recheck inventory and digests, then release the locks and delete the copy.

Hashing happens after locking, so for a file whose **path still resolves to the locked handle**, the bytes loaded are the bytes verified. This holds against a different-account attacker and against byte-level writes, deletes, truncation or renames of the locked file (all refused by the share lock). It does **not** hold unconditionally against a same-user attacker: digests are checked through the open handles, but PaddleOCR loads by path, and D.1 does not prove that each staged path still resolves to the file its handle refers to. A same-user process that redirects a path with a junction or symlink between the copy and the load can make the two diverge; the audit reproduced a full verification bypass this way under forced scheduling (§10.1). Read-only permissions are not relied on: the file's owner can remove them, and they do not affect handles that are already open.

## 7. Tests

| Check | Interpreter | Result |
| --- | --- | --- |
| Model integrity tests (new) | miniconda, Python 3.13.11 | 44 passed, 1 skipped |
| PaddleOCR adapter tests | miniconda, Python 3.13.11 | 64 passed |
| All Document Pilot tests, including the two rows above | miniconda, Python 3.13.11 | 227 passed, 1 skipped |
| Full `tide-research/tests` suite | miniconda, Python 3.13.11 | 459 passed, 5 skipped (464 collected) |
| Real-runtime check, synthetic models | `.venv-ocr`, Python 3.11.9, PaddleOCR 3.8.0 | 27 of 27 passed |

The adversarial tests cover all 15 requested cases. Attacks during loading run in a separate process and try to write, truncate, delete, replace and rename. The pytest suites use a fake PaddleOCR; the runtime check uses the real one with tiny untrained graphs. It also runs one toy graph on zeros to show that a loaded model still works after its staged files are deleted. That is not OCR inference.

The file-symlink test is skipped here because creating file symlinks needs a Windows privilege. Junctions are tested for real, and the shared link-detection function is unit tested.

## 8. Compatibility changes

- `inference.pdmodel` models, PP-OCRv3 and PP-OCRv4 models, and unlisted model names are rejected.
- Real engine construction works only on Windows. Other platforms have no equivalent file lock and fail closed.
- Configuration requires manifests even when a test backend is injected.
- Constructing an engine needs temporary disk space equal to the size of the models.

## 9. Remaining limitations

1. **New files in staging.** Windows locks cannot stop a process running as the same user from adding files to the staging directory. A file still present after loading causes rejection; one removed before then goes unnoticed. Neither changes what is loaded, because the locked `inference.json` always takes precedence.
2. **Leftover copies.** If the process crashes, or another process holds a staged file open, the copy can remain in the temporary directory.
3. **Native crashes.** A malformed graph can still crash Python. Approval makes this unlikely, but process isolation is not implemented.
4. **Post-load use.** PaddleX 3.8.0 reads model files only during construction on the plain CPU and GPU paths. TensorRT mode also writes to the model directory; the adapter does not enable it.
5. **Links in parent folders** of the model path are followed. This cannot introduce unapproved content, because the files must still match the approved fingerprint.
6. **OneDrive.** Cloud placeholder files may appear as reparse points and be rejected. Keep models outside synced folders.
7. **Alternate data streams** in a source directory are not reported. They are neither loaded nor deliberately verified. A stream added to a locked staged file is likewise unreported; it does not change the main stream that is loaded.
8. **Dependencies and network.** The integrity of PaddleOCR, PaddleX and Paddle themselves is outside this check, and network isolation still has to be enforced outside Python.
9. **Same-user interference is not a security boundary.** A process running as the same user can redirect a staging path between copy and load (handle/path divergence, §10.1), and in any case can edit this adapter's source or the installed runtime directly. D.1 does not defend against the same-user case; that requires the dedicated worker account in D.2 (§11). Do not describe D.1 as protecting against same-user interference.
10. **Writable OCR runtime (venv).** The installed `.venv-ocr` runtime is writable by other local accounts (§10.2), so cross-account integrity cannot be claimed until its ACLs are tightened or OCR runs under the dedicated D.2 account.
11. **Root-level staging inventory gap.** Only the per-role model subdirectories are re-inventoried; the staging root itself is not. An entry created at the root during loading is not detected. It is never loaded, so there is no content impact, but the root is not a verified surface. Closing this is folded into D.2's path-to-handle checks.
12. **Cleanup on early interruption.** `_create_private_directory()` runs before the `try` block, so an interruption between directory creation and the first staging step can leave an empty private directory behind. This extends limitation 2 (leftover copies): the residue is a directory the attacker cannot read (protected ACL), not loaded content.
13. **UNC / network source paths.** Model directory validation rejects only `"://"`, so a UNC path (`\\server\share\...`) is accepted as an "explicit local path." Content is still fingerprint-gated, so no unapproved bytes can load, but a UNC source could trigger an outbound SMB/NTLM connection during stat or copy. Low severity; reject UNC roots explicitly as a hardening step.

## 10. Independent audit findings

A read-only adversarial audit was run against this implementation (branch `feature/alen-document-pilot`, synthetic fixtures only, no real models, no OCR, no network). It confirmed the positive properties in sections 1–8 and surfaced the findings below. Overall audit verdict: **acceptable with limitations**, conditional on these corrections and on not treating same-user as a boundary until D.2.

### 10.1 Finding 2.1 — handle/path divergence (TOCTOU), HIGH severity, low practical likelihood

Digests are verified through open handles, but PaddleX loads by path, and the code does not prove the two name the same file. A same-user process can (1) replace a freshly-`mkdir`'d model directory with a junction to attacker storage in the window before the first copy, so copies and locks land there, then (2) remove the junction and put a real directory of same-named malicious files at the original path before `verify()`. Inventory (by path) and digests (by handle) then both pass while the caller loads the malicious bytes.

- **Reproduced** deterministically by forcing the two interleavings: both verifies passed and the caller loaded `b"EVIL"`.
- **Not won naturally:** an independent same-user attacker process in a tight loop against realistic model sizes produced **0 bypasses in 517 trials** (it won the first window several times but never aligned both windows around a victim load).
- **Severity rationale:** HIGH by design because it defeats the integrity guarantee, but gated behind same-user code execution — which already has the cheaper path in §10.2. Both are properly closed only by the D.2 worker account plus path-to-handle identity checks.

### 10.2 Finding 3.1 — OCR virtual environment is writable by other local accounts, HIGH severity, practical

`icacls` on `.venv-ocr\Lib\site-packages` shows **Modify** granted to `BUILTIN\Users`, `CodexSandboxUsers` and two further SIDs (restrained only by an `Everyone:(DENY)(DC)` entry). Any local account can therefore rewrite the installed `paddle` / `paddlex` / `paddleocr` code, defeating every model-integrity check before staging even runs, with no race required. This is the dominant cross-account risk. Remediate by tightening the venv ACL to the service account, or by running OCR under the dedicated low-privilege D.2 account whose runtime other accounts cannot write.

### 10.3 Lower-severity findings

- **UNC source paths** accepted — see §9.13 (LOW).
- **Root-level staging not inventoried** — see §9.11 (LOW; no content impact).
- **Cleanup on early interruption** — see §9.12 (LOW).
- **Symlink-over-a-locked-file** was refused in testing only because the symlink privilege was not held, not because of the lock; with that privilege (or Developer Mode) it is an unproven second divergence path, closed by the same path-to-handle check (LOW, unproven).

### 10.4 Confirmed positive properties (unchanged by the audit)

Exact inventory, fingerprint, role allowlist and version binding; the C.1 `inference.pdmodel` bypass stays closed; strict manifest and config validation; the Windows share lock blocks byte changes, deletion, truncation and rename of staged files; reparse points inside a model subdirectory are rejected on re-inventory; cleanup does not follow a planted root junction (a victim file outside staging survived); loading is eager and post-load deletion is safe on the CPU path. The test results in section 7 stand as recorded.

## 11. Requirements for D.2 (isolated OCR worker) — not yet implemented

D.2 must close the same-user gap, which cannot be done inside one process and account. It requires, at minimum:

1. **Dedicated low-privilege worker account.** OCR runs as a separate user; the staging directory, the model tree and the OCR runtime (venv) are writable only by that account and SYSTEM. This simultaneously closes §10.1, §10.2 and the symlink path in §10.3.
2. **Protected runtime and staging ACLs.** Tighten `.venv-ocr` (and any model store) so no peer account has write/modify, independent of whether the worker account lands.
3. **Path-to-handle identity checks.** After locking and again after load, prove each staged path still resolves to its locked handle (e.g. volume serial + file ID via `GetFileInformationByHandle`, or `GetFinalPathNameByHandle`); hold a verified non-reparse directory handle on the root and each model directory from creation; also inventory the staging root (closes §9.11).
4. **IPC contract.** A length-prefixed request/response over an anonymous or randomly-named local pipe with a protected DACL — not a TCP socket. No filesystem paths cross the boundary; the worker opens its own verified staging. Bounded fields with a request id.
5. **Input validation.** Maximum image bytes and dimensions, decodable before predict, one image per request, multi-frame rejected.
6. **Resource limits.** A Windows Job Object with memory and CPU/time caps and kill-on-close; handle/thread limits; oversized inputs refused before any model work.
7. **Timeout and cancellation.** Per-request wall-clock timeout in the parent; on expiry terminate the worker (job kill) rather than wait, because a malformed graph can hang or crash natively; a closed pipe is treated by the worker as an abort.
8. **Crash recovery.** A native crash kills only the worker; the parent detects pipe EOF or a non-zero exit, fails that one request, and respawns within a bounded restart budget to avoid crash loops.
9. **Network isolation.** Enforced outside Python (outbound firewall rule for the worker account, or an AppContainer / network-isolated job). The existing `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK` is not isolation. Assert zero outbound attempts as a test.
10. **Parent-side output validation.** Re-apply the strict polygon / score / bounds checks to whatever the worker returns; the worker is treated as untrusted, especially after a crash.
