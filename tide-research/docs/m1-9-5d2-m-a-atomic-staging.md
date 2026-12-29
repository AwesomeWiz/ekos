# M1.9.5D.2 — M-A: Atomic Windows Staging and Path/Handle Binding

**Status: implemented and tested with synthetic models on the local NTFS development volume. This is the M-A milestone only — the broker, worker process, IPC, Windows service, Job Object lifecycle, service-account provisioning, firewall and parent engine are NOT implemented here. No model weights were downloaded and no OCR inference was run. Not a production-readiness claim.**

This note records the M-A implementation that closes the D.1 **Finding 2.1** path/handle divergence (see `docs/m1-9-5d1-model-integrity-hardening.md` §10.1). The central property:

> The model files consumed by PaddleOCR must remain bound to the exact filesystem objects whose contents were verified. Path-based verification alone is insufficient.

## 1. What changed

- New module `tide/document_pilot/ocr_worker/win_fs.py` isolates every native Windows call used for secure staging.
- `tide/document_pilot/model_staging.py` now stages into **atomically created, held** directories and re-checks handle/path identity before and after the load. All D.1 protections (exact inventory, fingerprint, role allowlist, per-file share locks, config identity) are preserved unchanged and were re-run green.
- New test file `tests/test_document_pilot_ocr_worker.py`.

## 2. Native API design and verified semantics

Constants, `ctypes` structure layouts and semantics were verified empirically on this NTFS volume, not assumed:

| Operation | API | Verified behaviour |
| --- | --- | --- |
| Atomic directory create + hold | `NtCreateFile(FILE_CREATE \| FILE_DIRECTORY_FILE, FILE_OPEN_REPARSE_POINT, share=FILE_SHARE_READ)` | status `0x00000000`, `IoStatusBlock.Information == FILE_CREATED (2)`, handle returned in one call; a fresh `FILE_CREATE` directory is never a reparse point |
| Security descriptor at creation | SDDL via `ConvertStringSecurityDescriptorToSecurityDescriptorW`, passed in `OBJECT_ATTRIBUTES` | protected DACL (`D:P …SY…BA…OW`) applied atomically; child files inherit it; no Authenticated-Users ACE (asserted by the D.1 privacy test) |
| Deny rename/removal while held | share mode excludes `FILE_SHARE_DELETE` | another handle's rename or rmdir of the held directory fails with `ERROR_SHARING_VIOLATION` (WinError 32); **creating the model files *inside* the held directory still succeeds** (share=READ is sufficient) |
| Name collision | `NtCreateFile` | `STATUS_OBJECT_NAME_COLLISION (0xC0000035)` → fail closed |
| File identity | `GetFileInformationByHandleEx(FileIdInfo)` → `FILE_ID_INFO` (128-bit) | volume serial + 128-bit file id; differs between distinct dirs and between a held handle and a path redirected through a junction |
| Reparse check | `GetFileInformationByHandle` (needs `FILE_READ_ATTRIBUTES` in the access mask) | `FILE_ATTRIBUTE_REPARSE_POINT` detected on a junction opened with `OPEN_REPARSE_POINT` |
| Canonical path | `GetFinalPathNameByHandle` | resolves the handle's true path (`\\?\…`) |
| Filesystem name | `GetVolumeInformationByHandleW` | `"NTFS"` on the dev volume |

All failures translate through `RtlNtStatusToDosError` to a generic, **path-free** `WinFsError`. A failed create leaks no handle (`try/except BaseException: _close; raise`).

## 3. Handle ownership and lifetime

- `win_fs.HeldDirectory` owns the directory handle; `staged_models` closes every file lock, then every held directory, then removes the tree, in its `finally`.
- The staging root and each model directory are created atomically and **held for the entire staging+load lifecycle**, so neither can be renamed or removed while in use.
- `HeldDirectory.verify_identity()` re-asserts: not a reparse point; the handle's live identity and canonical path are unchanged; and the path still resolves to the held object. It runs for the root and every model directory in both the pre-load and post-load `verify()`.
- Each locked file's handle identity is compared with the identity its path resolves to now (`GetFileInformationByHandleEx` on the locked handle vs `win_fs.path_identity(path)`), before digesting and again after load.
- Root-level inventory (`_check_root_inventory`) requires the staging root to contain exactly the model subdirectories — closing the D.1 root-inventory gap.
- Cleanup (`_remove_tree`) removes a reparse point as the link itself and never recurses through it, so it cannot follow a planted junction into an unrelated target.

## 4. Filesystem support policy

- Supported: **local NTFS only.** Enforced by `assert_supported_staging_base` (open base handle → not a reparse point, not UNC/network, `GetVolumeInformationByHandleW == "NTFS"`) and re-checked on the created root.
- **ReFS: treated as unsupported** until its directory-handle, 128-bit file-id and sharing semantics are independently verified on a real ReFS volume (deferred — see §7).
- Rejected: FAT/exFAT, UNC/network locations, and reparse-backed (e.g. OneDrive placeholder) roots, where detectable. API availability alone is never treated as support.

## 5. Attack scenarios tested, D.1 PoC reproduction, D.2 results

All tests use real Windows filesystem operations (the native APIs are not mocked for the security-critical paths).

| Scenario | Test | Result |
| --- | --- | --- |
| Atomic create on NTFS | `test_atomic_create_succeeds_on_ntfs` | PASS |
| Collision fails closed | `test_repeated_creation_fails_closed_with_collision` | PASS |
| Held handle blocks rename/removal | `test_held_handle_blocks_rename_and_removal` | PASS |
| Reparse-backed base rejected (real junction) | `test_reparse_backed_base_is_rejected` | PASS |
| UNC base rejected | `test_unc_base_is_rejected` | PASS |
| Unsupported FS fails closed | `test_unsupported_filesystem_fails_closed` | PASS |
| File-identity detects substituted directory (real junction) | `test_file_identity_detects_substituted_directory` | PASS |
| verify() acts on path redirection | `test_verify_identity_raises_when_path_is_redirected` | PASS |
| Root-level extra entry detected | `test_root_level_extra_entry_is_detected` | PASS |
| Intermediate (model) dir cannot be renamed/removed | `test_intermediate_model_dir_cannot_be_renamed_or_removed` | PASS |
| Staging root cannot be renamed/removed | `test_staging_root_cannot_be_renamed_or_removed` | PASS |
| Cleanup does not follow a replaced root junction | `test_cleanup_does_not_follow_a_replaced_root_junction` | PASS |
| Handles close + tree removed on normal exit and injected exception | `test_normal_staging_succeeds_and_cleans_up`, `test_handles_close_and_tree_removed_on_exception` | PASS |
| **D.1 Finding 2.1 PoC reproduced against the vulnerable D.1 sequence** | `test_d1_poc_reproduces_the_finding_2_1_bypass` | PASS — evil bytes load while D.1's path-inventory and handle-digest both pass |
| **D.2 blocks the identical attack (intermediate + root)** | `test_d2_blocks_the_finding_2_1_attack[intermediate\|root]` | PASS — held directory cannot be removed; 0 swaps succeed; evil never loaded |

The three attack locations are covered:
- **Staging root** — held handle blocks rename/removal; `root_held.verify_identity()` + root inventory are the backstops.
- **Intermediate (model) directory** — held handle blocks rename/removal; `verify_identity()` backstop.
- **Ancestor** — holding the root/model handles already blocks ancestor rename (observed: WinError 5 when a descendant handle is open); if a redirection ever evades that, the handle-vs-path **identity divergence** is detected (`test_file_identity_detects_substituted_directory` proves the primitive; `test_verify_identity_raises_when_path_is_redirected` proves `verify()` acts on it).

### D.2 regression results (test run)

```
tests/test_document_pilot_ocr_worker.py        17 passed, 1 skipped
tests/test_document_pilot_model_integrity.py   44 passed, 1 skipped   (D.1 protections preserved)
tests/test_document_pilot_paddleocr.py         64 passed
tests/ (full tide-research suite, miniconda 3.13.11)   476 passed, 6 skipped
paddleocr_runtime_check.py (.venv-ocr 3.11.9, real PaddleOCR 3.8.0)   27/27
  - PaddleX loaded from staging, which is now deleted            PASS
  - toy graph still executes after staged files are deleted      PASS
  - staged graph is write-locked against another process during a real load   PASS
```
The real PaddleOCR loads correctly from the atomically-created, **held** staging directories — holding the directory handle does not interfere with the load.

## 6. Status of each claim

- **Tested and passed:** everything in §5 on the local NTFS volume, with the real PaddleOCR runtime check.
- **Tested and failed:** none.
- **Not tested here (deferred to a real volume):** ReFS and FAT/exFAT behaviour and the real non-NTFS refusal path (`test_real_non_ntfs_volume_is_rejected`, skipped).
- **Requires administrator / target-machine verification (out of M-A scope):** the dedicated low-privilege service account and cross-account ACLs, the firewall outbound block, and the *cross-account* meaning of these controls. M-A proves the mechanism same-account; the cross-account boundary is a later milestone.

## 7. Remaining limitations

1. **Same-account premise.** M-A binds path to handle and blocks directory swaps for a same-user attacker, but a same-user attacker can still edit this code or the venv (D.1 Finding 3.1). The security *boundary* still requires the dedicated worker account (D.2 later milestones).
2. **Ancestors above the staging base.** Holding the root/model handles blocks rename of ancestors that contain those handles; the identity re-check is the backstop for any redirection that evades the rename block. Staging should live under an account-owned root (not `%TEMP%`) on the target; enforcing that ACL is a provisioning step, not M-A.
3. **ReFS unverified**; non-NTFS volumes are refused, so this is fail-closed, not a gap.
4. **Native crashes / lazy reopen.** Unchanged from D.1: the runtime check confirms the CPU path reads files only during construction and no lazy reopen; process isolation is a later milestone.
