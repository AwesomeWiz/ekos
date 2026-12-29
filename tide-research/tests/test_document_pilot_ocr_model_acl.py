"""M-G.4 tests: model source / staged-copy ACL and source-trust qualification.

Labels:
  [REAL-ACL]  a REAL Windows security descriptor is created on an ISOLATED temp
              directory and audited through the OS (`GetNamedSecurityInfoW` +
              `GetEffectiveRightsFromAclW`). This is genuine Windows ACL enforcement
              evidence for the audited principals, on test-owned paths only.
  [REAL-WIN]  real filesystem/reparse behaviour.
  [MOCK]      pure parsing/logic.
  [DEFERRED]  needs a second real account or the production model tree.

No machine-wide ACL is created or modified: every directory here is created by the
test under %TEMP% and removed afterwards. No model is downloaded, no OCR is executed,
APPROVED_MODELS is untouched.

Verified audit behaviour (asserted below, and it shaped the design):
`GetEffectiveRightsFromAclW` **does** expand the trustee's group memberships. A tree
whose only user ACE granted read+execute reports FILE_ALL_ACCESS for that user when the
DACL also grants Administrators full control and the user is an admin. The audit is
therefore group-aware and accurate — and the "worker may not write" policy consequently
CANNOT be qualified with an admin account standing in for the worker. These tests use a
real **non-admin** principal (NT AUTHORITY\\NETWORK SERVICE, S-1-5-20) as the worker
stand-in so the source policy is genuinely exercised, and assert the admin behaviour
explicitly so the limitation is recorded rather than hidden.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="model ACL audit is Windows-only")

if sys.platform == "win32":
    from tide.document_pilot.ocr_worker import model_acl as acl, win_fs, win32
    from tide.document_pilot.model_staging import _PRIVATE_SDDL
else:  # pragma: no cover
    acl = win_fs = win32 = None

STRANGER = "S-1-5-21-777-888-999-4242"     # a SID no ACE grants unless we add one
#: A real, existing, NON-ADMIN local principal used as the worker stand-in, so the
#: source policy ("read+execute, never write") is exercised against real group-aware
#: effective-access evaluation. The production worker is EkosOcrWorker (M-G.5).
NON_ADMIN_WORKER = "S-1-5-20"              # NT AUTHORITY\NETWORK SERVICE


def _me():
    return win32.current_user_sid()


@contextmanager
def _tree(sddl):
    """Create a real directory with ``sddl`` under %TEMP%, yield it, then remove it."""
    base = Path(tempfile.gettempdir()).resolve()
    path = base / f"ekos-aclq-{secrets.token_hex(12)}"
    held = win_fs.create_private_directory(path, sddl)
    try:
        yield held.path
    finally:
        held.close()
        shutil.rmtree(path, ignore_errors=True)


def _staged_sddl(extra=""):
    return _PRIVATE_SDDL + extra


def _source_sddl(me, extra=""):
    # Source policy shape: SYSTEM + Admins full, worker read+execute, nothing else.
    return f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FRFX;;;{me})" + extra


# ============================================================================
# Reading descriptors
# ============================================================================
@windows_only
def test_describe_reports_owner_protected_and_aces():  # [REAL-ACL]
    with _tree(_staged_sddl()) as path:
        report = acl.describe(path)
        assert report.owner_sid.upper() == _me().upper()
        assert report.protected is True
        assert set(report.ace_sids) == {"SY", "BA", "OW"}
        assert report.sddl.startswith("O:")


@windows_only
def test_effective_rights_owner_full_stranger_none():  # [REAL-ACL]
    with _tree(_staged_sddl()) as path:
        assert acl.effective_rights(path, _me()) & acl.READ_RIGHTS == acl.READ_RIGHTS
        assert acl.effective_rights(path, acl.SID_SYSTEM) & acl.WRITE_RIGHTS
        # The authoritative denial: the OS grants a non-ACE principal nothing at all.
        assert acl.effective_rights(path, STRANGER) == 0


# ============================================================================
# Staged-copy policy (M-G.1 §6)
# ============================================================================
@windows_only
def test_staged_private_policy_passes_on_real_private_tree():  # [REAL-ACL]
    with _tree(_staged_sddl()) as path:
        report = acl.assert_staged_private(path, expected_owner_sid=_me())
        assert report.protected is True


@windows_only
def test_unauthorized_reader_denied_on_staged_tree():  # [REAL-ACL]
    with _tree(_staged_sddl()) as path:
        acl.assert_no_access(path, STRANGER)          # no read, no write, no execute
        acl.assert_no_write(path, STRANGER)


@windows_only
def test_staged_private_rejects_extra_principal():  # [REAL-ACL]
    with _tree(_staged_sddl(f"(A;OICI;FA;;;{STRANGER})")) as path:
        with pytest.raises(acl.AclError):
            acl.assert_staged_private(path, expected_owner_sid=_me())
        # and the OS confirms the stranger really does have access now
        assert acl.effective_rights(path, STRANGER) & acl.WRITE_RIGHTS


@windows_only
def test_create_private_directory_always_yields_protected_dacl():  # [REAL-ACL]
    # Verified: supplying an SDDL without "P" through win_fs.create_private_directory
    # still produces a PROTECTED DACL, so an unprotected staged tree cannot be created
    # by that path at all. The positive invariant is what matters for staging.
    with _tree("D:(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)") as path:
        assert acl.describe(path).protected is True


@windows_only
def test_staged_private_rejects_unprotected_dacl(monkeypatch):  # [MOCK]
    # An unprotected tree cannot be produced by create_private_directory (above), so the
    # guard is exercised against a synthesised report — logic only, no OS claim.
    report = acl.AclReport(path="x", owner_sid=_me(), sddl="O:..D:(A;;FA;;;SY)",
                           protected=False, ace_sids=("SY", "BA", "OW"))
    monkeypatch.setattr(acl, "describe", lambda p: report)
    with pytest.raises(acl.AclError, match="not protected"):
        acl.assert_staged_private("x", expected_owner_sid=_me())


@windows_only
def test_staged_private_rejects_unexpected_principal_logic(monkeypatch):  # [MOCK]
    report = acl.AclReport(path="x", owner_sid=_me(), sddl="", protected=True,
                           ace_sids=("SY", "BA", "OW", STRANGER))
    monkeypatch.setattr(acl, "describe", lambda p: report)
    with pytest.raises(acl.AclError, match="unexpected principal"):
        acl.assert_staged_private("x", expected_owner_sid=_me())


@windows_only
def test_staged_private_rejects_wrong_expected_owner():  # [REAL-ACL]
    with _tree(_staged_sddl()) as path:
        with pytest.raises(acl.AclError):
            acl.assert_staged_private(path, expected_owner_sid=STRANGER)


# ============================================================================
# Source policy (M-G.1 §6)
# ============================================================================
@windows_only
def test_source_policy_passes_for_read_execute_only_tree():  # [REAL-ACL]
    # Non-admin worker stand-in: granted read+execute only, so the OS-evaluated
    # effective access genuinely shows read+execute WITHOUT any write right.
    with _tree(_source_sddl(NON_ADMIN_WORKER)) as path:
        report = acl.assert_source_policy(path, worker_sid=NON_ADMIN_WORKER,
                                          untrusted_sids=[STRANGER])
        assert report.protected is True
        acl.assert_can_read_execute(path, NON_ADMIN_WORKER)
        acl.assert_no_write(path, NON_ADMIN_WORKER)
        rights = acl.effective_rights(path, NON_ADMIN_WORKER)
        assert rights & acl.READ_RIGHTS == acl.READ_RIGHTS
        assert rights & acl.EXECUTE_RIGHTS
        assert rights & acl.WRITE_RIGHTS == 0


@windows_only
def test_effective_rights_expand_group_membership_so_admins_can_write():  # [REAL-ACL]
    """Records the verified limitation that shapes M-G.4 qualification.

    The DACL grants the *user* only read+execute, but also grants Administrators full
    control. If the running user is an admin, the OS-evaluated effective access
    includes write -- proving the audit expands group membership, and proving the
    source policy must be audited against the real NON-ADMIN worker SID.
    """
    me = _me()
    with _tree(_source_sddl(me)) as path:
        rights = acl.effective_rights(path, me)
        if rights & acl.WRITE_RIGHTS:
            with pytest.raises(acl.AclError):
                acl.assert_no_write(path, me)       # correctly refuses: admin can write
        else:
            pytest.skip("running account is not an Administrators member; "
                        "group-expansion effect not observable here")


@windows_only
def test_source_policy_rejects_untrusted_writer():  # [REAL-ACL]
    me = _me()
    with _tree(_source_sddl(me, f"(A;OICI;FA;;;{STRANGER})")) as path:
        with pytest.raises(acl.AclError):
            acl.assert_source_policy(path, worker_sid=me, untrusted_sids=[STRANGER])


@windows_only
def test_source_policy_rejects_broad_group_grant():  # [REAL-ACL]
    me = _me()
    with _tree(_source_sddl(me, "(A;OICI;FA;;;WD)")) as path:   # WD = Everyone
        with pytest.raises(acl.AclError):
            acl.assert_source_policy(path, worker_sid=me, untrusted_sids=[])


@windows_only
def test_source_policy_rejects_worker_without_read():  # [REAL-ACL]
    # SYSTEM/Admins only: the worker identity has no ACE at all -> fail closed.
    with _tree("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)") as path:
        with pytest.raises(acl.AclError):
            acl.assert_source_policy(path, worker_sid=STRANGER)


@windows_only
def test_null_dacl_is_refused():  # [REAL-ACL]
    try:
        ctx = _tree("D:NO_ACCESS_CONTROL")
        with ctx as path:
            with pytest.raises(acl.AclError):
                acl.effective_rights(path, _me())
    except Exception as exc:  # pragma: no cover - SDDL form unsupported here
        pytest.skip(f"NULL-DACL directory could not be created: {type(exc).__name__}")


# ============================================================================
# Source path trust
# ============================================================================
@windows_only
def test_source_trusted_accepts_real_local_directory():  # [REAL-WIN]
    with _tree(_staged_sddl()) as path:
        assert acl.assert_source_trusted(path) == Path(path)


@windows_only
def test_source_trusted_rejects_relative_path():  # [MOCK]
    with pytest.raises(acl.AclError):
        acl.assert_source_trusted(Path("models/det"))


@windows_only
def test_source_trusted_rejects_missing_path():  # [REAL-WIN]
    missing = Path(tempfile.gettempdir()).resolve() / f"ekos-missing-{secrets.token_hex(8)}"
    with pytest.raises(acl.AclError):
        acl.assert_source_trusted(missing)


def _mklink_junction(link: Path, target: Path) -> bool:
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                            capture_output=True, text=True)
    return result.returncode == 0


@windows_only
def test_source_trusted_rejects_junction_at_the_directory():  # [REAL-WIN]
    base = Path(tempfile.gettempdir()).resolve()
    real = base / f"ekos-real-{secrets.token_hex(8)}"
    link = base / f"ekos-link-{secrets.token_hex(8)}"
    real.mkdir()
    try:
        if not _mklink_junction(link, real):
            pytest.skip("junction creation unavailable in this environment")
        with pytest.raises(acl.AclError):
            acl.assert_source_trusted(link)
    finally:
        try:
            link.rmdir()
        except OSError:
            pass
        shutil.rmtree(real, ignore_errors=True)


@windows_only
def test_source_trusted_rejects_junction_in_an_ancestor():  # [REAL-WIN]
    base = Path(tempfile.gettempdir()).resolve()
    real = base / f"ekos-realp-{secrets.token_hex(8)}"
    child = real / "models"
    link = base / f"ekos-linkp-{secrets.token_hex(8)}"
    child.mkdir(parents=True)
    try:
        if not _mklink_junction(link, real):
            pytest.skip("junction creation unavailable in this environment")
        # link/models resolves through a junction ancestor -> must be refused
        with pytest.raises(acl.AclError):
            acl.assert_source_trusted(link / "models")
    finally:
        try:
            link.rmdir()
        except OSError:
            pass
        shutil.rmtree(real, ignore_errors=True)


# ============================================================================
# Parsing helpers
# ============================================================================
@windows_only
def test_dacl_part_ignores_sacl():  # [MOCK]
    sddl = "O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)S:AI(AU;;FA;;;WD)"
    part = acl._dacl_part(sddl)
    assert "(A;;FA;;;SY)" in part and "AU" not in part


@windows_only
def test_describe_requires_a_real_path():  # [MOCK]
    with pytest.raises(acl.AclError):
        acl.describe(Path(tempfile.gettempdir()) / f"ekos-nope-{secrets.token_hex(6)}")


# ============================================================================
# Staging integration: the private-ACL audit is enforced and fails closed
# ============================================================================
def _tiny_source():
    """A real source dir with one file; returns (dir, {name: sha256})."""
    from hashlib import sha256
    base = Path(tempfile.gettempdir()).resolve()
    src = base / f"ekos-src-{secrets.token_hex(10)}"
    src.mkdir()
    payload = b"ekos-synthetic-model-bytes"
    (src / "weights.bin").write_bytes(payload)
    return src, {"weights.bin": sha256(payload).hexdigest()}


@windows_only
def test_staging_succeeds_and_staged_tree_is_private():  # [REAL-ACL]
    from tide.document_pilot.model_staging import staged_models
    src, sums = _tiny_source()
    try:
        with staged_models({"detection": (src, sums)}) as staged:
            path = staged["detection"]
            assert path.is_dir()
            # the audit the staging path now performs, re-asserted independently here
            acl.assert_staged_private(path, expected_owner_sid=_me())
            assert acl.effective_rights(path, STRANGER) == 0
    finally:
        shutil.rmtree(src, ignore_errors=True)


@windows_only
def test_staging_fails_closed_when_staged_tree_is_not_private(monkeypatch):  # [MOCK wiring]
    from tide.document_pilot import model_staging
    from tide.document_pilot.model_staging import ModelStagingError, staged_models
    src, sums = _tiny_source()

    def _not_private(path, *, expected_owner_sid, require_protected=True, allowed_extra_sids=()):
        raise acl.AclError("synthetic: staged tree grants an unexpected principal")

    monkeypatch.setattr(acl, "assert_staged_entry_private", _not_private)
    try:
        with pytest.raises(ModelStagingError, match="not private"):
            with staged_models({"detection": (src, sums)}):
                pass
    finally:
        shutil.rmtree(src, ignore_errors=True)


@windows_only
def test_staging_acl_audit_can_be_disabled_explicitly():  # [REAL-ACL]
    # The audit is on by default; the opt-out exists only for callers that have
    # already proven privacy another way. Default-on is asserted by the test above.
    from tide.document_pilot.model_staging import staged_models
    src, sums = _tiny_source()
    try:
        with staged_models({"detection": (src, sums)}, verify_private_acl=False) as staged:
            assert staged["detection"].is_dir()
    finally:
        shutil.rmtree(src, ignore_errors=True)


# ============================================================================
# Deferred: the production source tree and a second real account
# ============================================================================
@windows_only
def test_production_source_tree_audit_is_deferred():  # [DEFERRED]
    pytest.skip("auditing the real production model source tree requires provisioning "
                "(elevated ACL set) and a second non-admin account; M-G.4 manual step")
