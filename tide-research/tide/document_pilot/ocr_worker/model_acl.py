"""M-G.4: model source / staged-copy ACL and trust qualification.

Closes M-G.0 blocker **B4** on the *verification* side: nothing in the tree could read
back a security descriptor, so the §6 model-access policy could not be audited. This
module **reads and audits** ACLs and source-path trust and **fails closed** when policy
is not met. It deliberately contains no setter: it never changes an ACL, owner, or any
machine configuration. Setting the production source ACLs remains an elevated
provisioning step (documented, not performed).

Authoritative basis: M-G.1 §6 (filesystem/model-access policy), M-G.0 §3.4 (B4) and
§4 T5/T10, and M-G.1 §7 M-G.4 acceptance — "the §6 policy holds under an
**effective-access audit**". That wording is implemented literally: the audit uses
``GetEffectiveRightsFromAclW``, so the verdict comes from the OS's own evaluation of
the DACL for a trustee, not from parsing strings or trusting an ACE's label.

**Group expansion (verified empirically on this machine, M-G.4 bring-up):**
``GetEffectiveRightsFromAclW`` **does** account for the trustee's group memberships.
A directory whose only ACE for a user granted ``FILE_GENERIC_READ|FILE_GENERIC_EXECUTE``
reported ``FILE_ALL_ACCESS`` for that user because the DACL also granted
``Administrators`` full control and the user is a member. The audit is therefore
*group-aware and accurate* — and, as a direct consequence, **the "worker may not write"
half of the source policy cannot be qualified using an administrator account as the
worker stand-in**. It must be audited against the real, non-admin worker SID (see the
M-G.4 report's manual qualification steps).

Policy audited (M-G.1 §6):

* **Source model directory** — the worker may read+execute; **no non-admin principal
  may write** (so the worker can stage but neither it nor another local user can
  tamper). Admins/SYSTEM retain control by design.
* **Staged copies** — owner is the staging (worker) identity; the DACL is *protected*
  (no inheritance) and grants only SYSTEM, Administrators and that owner.
* **Source path trust** — absolute, local, supported filesystem, not a reparse point,
  no reparse point in any ancestor, and the canonical final path equals the requested
  path (so an ancestor junction cannot silently redirect the source).
"""
from __future__ import annotations

from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import stat

from . import win_fs

_PVOID = ctypes.c_void_p

SE_FILE_OBJECT = 1
OWNER_SECURITY_INFORMATION = 0x00000001
GROUP_SECURITY_INFORMATION = 0x00000002
DACL_SECURITY_INFORMATION = 0x00000004

# Standard + file-specific access rights (winnt.h).
DELETE = 0x00010000
READ_CONTROL = 0x00020000
WRITE_DAC = 0x00040000
WRITE_OWNER = 0x00080000
FILE_READ_DATA = 0x0001
FILE_WRITE_DATA = 0x0002
FILE_APPEND_DATA = 0x0004
FILE_READ_EA = 0x0008
FILE_WRITE_EA = 0x0010
FILE_EXECUTE = 0x0020
FILE_DELETE_CHILD = 0x0040
FILE_READ_ATTRIBUTES = 0x0080
FILE_WRITE_ATTRIBUTES = 0x0100

#: Any right that permits changing content, metadata, the DACL/owner, or deletion.
WRITE_RIGHTS = (FILE_WRITE_DATA | FILE_APPEND_DATA | FILE_WRITE_EA | FILE_WRITE_ATTRIBUTES
                | FILE_DELETE_CHILD | DELETE | WRITE_DAC | WRITE_OWNER)
READ_RIGHTS = FILE_READ_DATA | FILE_READ_EA | FILE_READ_ATTRIBUTES
EXECUTE_RIGHTS = FILE_EXECUTE

SID_SYSTEM = "S-1-5-18"
SID_ADMINISTRATORS = "S-1-5-32-544"
#: Principals allowed to retain full control of model trees by design.
TRUSTED_ADMIN_SIDS = (SID_SYSTEM, SID_ADMINISTRATORS)


class AclError(ValueError):
    """A model ACL or source-trust policy check failed (fail closed). No secrets in messages."""


class _TRUSTEE_W(ctypes.Structure):
    _fields_ = [("pMultipleTrustee", _PVOID), ("MultipleTrusteeOperation", ctypes.c_int),
                ("TrusteeForm", ctypes.c_int), ("TrusteeType", ctypes.c_int),
                ("ptstrName", _PVOID)]


_TRUSTEE_IS_SID = 0
_TRUSTEE_IS_UNKNOWN = 0
_NO_MULTIPLE_TRUSTEE = 0


def _load():
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD,
                                          ctypes.POINTER(_PVOID), ctypes.POINTER(_PVOID),
                                          ctypes.POINTER(_PVOID), ctypes.POINTER(_PVOID),
                                          ctypes.POINTER(_PVOID)]
    adv.GetNamedSecurityInfoW.restype = wintypes.DWORD
    adv.GetEffectiveRightsFromAclW.argtypes = [_PVOID, ctypes.POINTER(_TRUSTEE_W),
                                               ctypes.POINTER(wintypes.DWORD)]
    adv.GetEffectiveRightsFromAclW.restype = wintypes.DWORD
    adv.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_PVOID)]
    adv.ConvertStringSidToSidW.restype = wintypes.BOOL
    adv.ConvertSidToStringSidW.argtypes = [_PVOID, ctypes.POINTER(wintypes.LPWSTR)]
    adv.ConvertSidToStringSidW.restype = wintypes.BOOL
    adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        _PVOID, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(wintypes.ULONG)]
    adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
    adv.IsValidSid.argtypes = [_PVOID]
    adv.IsValidSid.restype = wintypes.BOOL
    k32.LocalFree.argtypes = [wintypes.HLOCAL]
    return adv, k32


_ADV, _K32 = _load()


def _free(pointer) -> None:
    """``LocalFree`` a pointer of any ctypes pointer-ish type (LPWSTR, c_void_p, int)."""
    if pointer is None:
        return
    if isinstance(pointer, int):
        address = pointer
    else:
        address = ctypes.cast(pointer, ctypes.c_void_p).value
    if address:
        _K32.LocalFree(wintypes.HLOCAL(address))


def _sid_to_string(psid) -> str:
    out = wintypes.LPWSTR()
    if not _ADV.ConvertSidToStringSidW(psid, ctypes.byref(out)):
        raise AclError("SID could not be converted")
    try:
        return out.value
    finally:
        _free(out)


def _string_to_sid(sid: str) -> _PVOID:
    # ConvertStringSidToSidW accepts both "S-1-5-18" and the two-letter SDDL aliases
    # ("SY", "BA", "WD", ...) that Windows canonicalises well-known SIDs into when it
    # renders a descriptor, so the audit can resolve either form.
    if not isinstance(sid, str) or not (sid.startswith("S-") or len(sid.strip()) == 2):
        raise AclError("a valid string SID is required (fail closed)")
    psid = _PVOID()
    if not _ADV.ConvertStringSidToSidW(sid.strip(), ctypes.byref(psid)):
        raise AclError("SID could not be parsed")
    return psid


#: SDDL aliases that resolve to the object's owner only at evaluation time, so they
#: cannot be canonicalised to a fixed SID: OW = Owner Rights, CO = Creator Owner.
_OWNER_PLACEHOLDER_ALIASES = ("OW", "CO")


def canonical_sid(name: str, *, owner_sid: str = "") -> str:
    """Canonical upper-case string SID for an SDDL trustee token (alias or raw SID).

    ``OW``/``CO`` resolve to ``owner_sid``, which callers must have already verified.
    """
    token = (name or "").strip()
    if not token:
        raise AclError("empty DACL trustee (fail closed)")
    if token.upper() in _OWNER_PLACEHOLDER_ALIASES:
        if not owner_sid:
            raise AclError("owner-relative ACE found but the owner is unknown (fail closed)")
        return owner_sid.upper()
    psid = _string_to_sid(token)
    try:
        return _sid_to_string(psid).upper()
    finally:
        _free(psid)


@dataclass(frozen=True)
class AclReport:
    """What the OS reports about one path's owner and DACL."""

    path: str
    owner_sid: str
    sddl: str
    protected: bool
    ace_sids: tuple[str, ...]


#: ACE types this parser deliberately refuses. Conditional ACEs (``XA``/``XD``/``XU``/
#: ``ZA``) carry a trailing ``(condition)`` expression and resource-attribute ACEs
#: (``RA``) carry attribute blobs; both nest parentheses. A principal hidden inside such
#: an ACE must never be silently dropped from the audit, so the whole descriptor is
#: rejected instead (M-G audit defect D3).
_UNSUPPORTED_ACE_TYPES = frozenset({"XA", "XD", "XU", "XZ", "ZA", "RA", "SP", "TL", "FL"})


def parse_dacl_aces(dacl_text: str) -> tuple[str, ...]:
    """Trustee tokens of every ACE in a DACL body, or ``AclError`` if any ACE is unparseable.

    Fails closed: unbalanced parentheses, nested parentheses (conditional/resource ACEs),
    too few fields, an empty trustee field, or an ACE type this parser does not model all
    raise rather than yielding a partial principal list that an "unexpected principal"
    check would then wrongly accept.
    """
    aces: list[str] = []
    depth = 0
    start = -1
    for index, char in enumerate(dacl_text):
        if char == "(":
            if depth == 0:
                start = index + 1
            depth += 1
            if depth > 1:
                raise AclError("DACL contains a nested/conditional ACE this audit cannot "
                               "evaluate (fail closed)")
        elif char == ")":
            depth -= 1
            if depth < 0:
                raise AclError("malformed DACL (unbalanced parentheses) — refused")
            if depth == 0:
                aces.append(dacl_text[start:index])
    if depth != 0:
        raise AclError("malformed DACL (unterminated ACE) — refused")
    trustees: list[str] = []
    for ace in aces:
        fields = ace.split(";")
        if len(fields) < 6:
            raise AclError("malformed ACE (too few fields) — refused")
        ace_type = fields[0].strip().upper()
        if ace_type in _UNSUPPORTED_ACE_TYPES:
            raise AclError("DACL contains an ACE type this audit cannot evaluate (fail closed)")
        trustee = fields[5].strip()
        if not trustee:
            raise AclError("malformed ACE (empty trustee) — refused")
        trustees.append(trustee)
    return tuple(trustees)


def _dacl_part(sddl: str) -> str:
    """The ``D:`` section of an SDDL string (up to a following ``S:``)."""
    index = sddl.find("D:")
    if index < 0:
        return ""
    rest = sddl[index + 2:]
    sacl = rest.find("S:")
    return rest if sacl < 0 else rest[:sacl]


def _render_sddl(descriptor, info: int) -> str:
    """Render a security descriptor to SDDL text (seam: patched in tests)."""
    text = wintypes.LPWSTR()
    length = wintypes.ULONG()
    if not _ADV.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor, 1, info, ctypes.byref(text), ctypes.byref(length)):
        raise AclError("security descriptor could not be rendered")
    try:
        return text.value or ""
    finally:
        _free(text)


def describe(path: Path | str) -> AclReport:
    """Read owner + DACL for ``path`` and return a structural report. Fails closed."""
    target = str(path)
    owner = _PVOID()
    dacl = _PVOID()
    descriptor = _PVOID()
    info = OWNER_SECURITY_INFORMATION | GROUP_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION
    status = _ADV.GetNamedSecurityInfoW(target, SE_FILE_OBJECT, info,
                                        ctypes.byref(owner), None, ctypes.byref(dacl),
                                        None, ctypes.byref(descriptor))
    if status != 0 or not descriptor:
        raise AclError(f"security descriptor could not be read (win32 error {status})")
    try:
        owner_sid = _sid_to_string(owner) if owner else ""
        sddl = _render_sddl(descriptor, info)
        dacl_text = _dacl_part(sddl)
        flags = dacl_text.split("(", 1)[0]
        aces = parse_dacl_aces(dacl_text)
        return AclReport(path=target, owner_sid=owner_sid, sddl=sddl,
                         protected="P" in flags, ace_sids=aces)
    finally:
        _free(descriptor)


def effective_rights(path: Path | str, sid: str) -> int:
    """The OS-evaluated effective access mask of ``sid`` on ``path``.

    This is the authoritative audit primitive: Windows evaluates the whole DACL
    (allow/deny ordering included) for the trustee. A principal with no ACE yields 0.
    """
    target = str(path)
    owner = _PVOID()
    dacl = _PVOID()
    descriptor = _PVOID()
    status = _ADV.GetNamedSecurityInfoW(target, SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                                        ctypes.byref(owner), None, ctypes.byref(dacl),
                                        None, ctypes.byref(descriptor))
    if status != 0 or not descriptor:
        raise AclError(f"security descriptor could not be read (win32 error {status})")
    psid = None
    try:
        if not dacl:
            # A NULL DACL grants everyone everything: never acceptable for model trees.
            raise AclError("path has a NULL DACL (grants all access) — refused")
        psid = _string_to_sid(sid)
        trustee = _TRUSTEE_W(None, _NO_MULTIPLE_TRUSTEE, _TRUSTEE_IS_SID, _TRUSTEE_IS_UNKNOWN, psid)
        mask = wintypes.DWORD()
        status = _ADV.GetEffectiveRightsFromAclW(dacl, ctypes.byref(trustee), ctypes.byref(mask))
        if status != 0:
            raise AclError(f"effective rights could not be evaluated (win32 error {status})")
        return int(mask.value)
    finally:
        if psid:
            _free(psid)
        _free(descriptor)


# --- policy assertions ------------------------------------------------------
def assert_can_read(path: Path | str, sid: str) -> None:
    rights = effective_rights(path, sid)
    if rights & READ_RIGHTS != READ_RIGHTS:
        raise AclError("principal cannot read the model path (fail closed)")


def assert_can_read_execute(path: Path | str, sid: str) -> None:
    rights = effective_rights(path, sid)
    if rights & READ_RIGHTS != READ_RIGHTS or not rights & EXECUTE_RIGHTS:
        raise AclError("principal lacks read+execute on the model path (fail closed)")


def assert_no_write(path: Path | str, sid: str) -> None:
    rights = effective_rights(path, sid)
    if rights & WRITE_RIGHTS:
        raise AclError("principal has write/delete access it must not have (fail closed)")


def assert_no_access(path: Path | str, sid: str) -> None:
    rights = effective_rights(path, sid)
    if rights & (READ_RIGHTS | WRITE_RIGHTS | EXECUTE_RIGHTS):
        raise AclError("principal has access it must not have (fail closed)")


def assert_source_policy(path: Path | str, *, worker_sid: str, untrusted_sids=(),
                         allow_write_sids=(), require_protected: bool = True) -> AclReport:
    """M-G.1 §6 source policy: worker reads+executes; **no** non-admin principal may write.

    The no-write half is enforced **universally**, not only for the SIDs a caller happens
    to name: every trustee in the path's own DACL is resolved and audited. Before the
    M-G audit fix (defect D2) this only checked ``untrusted_sids``, so a source tree that
    granted FULL CONTROL to a principal the caller did not know about was accepted —
    exactly the tampering the policy exists to prevent.

    ``untrusted_sids`` are extra principals that must have no write access even if they
    hold no ACE here (e.g. the parent identity). ``allow_write_sids`` are additional
    principals a deployment deliberately permits to write (beyond SYSTEM/Administrators),
    for example a dedicated provisioning identity. ``require_protected`` enforces M-G.1
    §6's "no inheritance surprises" clause (defect D4).
    """
    report = describe(path)
    if require_protected and not report.protected:
        raise AclError("model source DACL is not protected (inheritance allowed) — fail closed")
    assert_can_read_execute(path, worker_sid)
    assert_no_write(path, worker_sid)
    for sid in untrusted_sids:
        assert_no_write(path, sid)

    allowed_writers = {s.upper() for s in TRUSTED_ADMIN_SIDS}
    allowed_writers |= {canonical_sid(s, owner_sid=report.owner_sid) for s in allow_write_sids}
    for raw in report.ace_sids:
        if raw.upper() in ("WD", "AU", "BU", "IU", "WORLD"):
            raise AclError("model source DACL grants a broad group (fail closed)")
        resolved = canonical_sid(raw, owner_sid=report.owner_sid)
        if resolved in allowed_writers:
            continue
        if effective_rights(path, resolved) & WRITE_RIGHTS:
            raise AclError("model source DACL lets a non-admin principal write (fail closed)")
    return report


def assert_staged_entry_private(path: Path | str, *, expected_owner_sid: str,
                                require_protected: bool = True,
                                allowed_extra_sids=()) -> AclReport:
    """M-G.1 §6 staged-copy policy for one entry: owner == staging identity, only
    owner/SYSTEM/Administrators in the DACL, and (for directories) a protected DACL.

    ``require_protected`` is ``False`` for staged **files**: a file created inside a
    protected directory carries that directory's *inherited* (``AI``/``ID``) ACEs rather
    than a protected DACL of its own, so demanding ``P`` there would reject a correctly
    staged file. Owner and principal set are still audited, which is what catches a DACL
    widened after the copy (M-G audit defect D6).
    """
    report = describe(path)
    if not report.owner_sid or report.owner_sid.upper() != expected_owner_sid.upper():
        raise AclError("staged model entry is not owned by the expected staging identity")
    if require_protected and not report.protected:
        raise AclError("staged model tree DACL is not protected (inheritance allowed)")
    allowed = {s.upper() for s in (SID_SYSTEM, SID_ADMINISTRATORS, expected_owner_sid)}
    allowed |= {s.upper() for s in allowed_extra_sids}
    # Windows canonicalises well-known SIDs to SDDL aliases when rendering. "OW"/"CO" are
    # the Owner-Rights and Creator-Owner placeholders, which resolve at evaluation time
    # to the object's owner — asserted above to be the expected staging identity.
    for sid in report.ace_sids:
        resolved = canonical_sid(sid, owner_sid=expected_owner_sid)
        if resolved not in allowed:
            raise AclError("staged model entry grants an unexpected principal")
    return report


def assert_staged_private(path: Path | str, *, expected_owner_sid: str,
                          allowed_extra_sids=()) -> AclReport:
    """Staged-copy policy for a staged **directory** (protected DACL required)."""
    return assert_staged_entry_private(path, expected_owner_sid=expected_owner_sid,
                                       require_protected=True,
                                       allowed_extra_sids=allowed_extra_sids)


# --- source path trust ------------------------------------------------------
def assert_source_trusted(path: Path | str) -> Path:
    """Reject a source directory that could be redirected or sits on an unsupported volume.

    Absolute + local + supported filesystem + not a reparse point (reused from
    ``win_fs``), plus two additions for M-G.4: no reparse point in any **ancestor**,
    and the canonical final path must equal the requested path, so an ancestor
    junction cannot silently substitute a different source tree.
    """
    target = Path(path)
    if not target.is_absolute():
        raise AclError("model source directory must be an absolute path")
    try:
        win_fs.assert_supported_staging_base(target)
    except win_fs.WinFsError as exc:
        raise AclError(f"model source directory is not a supported local directory: {exc}") from None

    for ancestor in list(target.parents):
        try:
            info = os.lstat(ancestor)
        except OSError:
            continue
        attributes = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise AclError("model source path traverses a reparse point")

    handle = win_fs._open_directory_handle(str(target))
    try:
        final = win_fs.handle_final_path(handle)
    finally:
        win_fs._close(handle)
    canonical = final
    for prefix in ("\\\\?\\UNC\\", "\\\\?\\"):
        if canonical.startswith(prefix):
            canonical = canonical[len(prefix):]
            break
    if os.path.normcase(os.path.normpath(canonical)) != os.path.normcase(os.path.normpath(str(target))):
        raise AclError("model source path does not resolve to itself (possible substitution)")
    return target
