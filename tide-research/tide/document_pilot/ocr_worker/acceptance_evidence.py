"""M-H preparation: read-only acceptance-evidence collection and requirement traceability.

This module exists so that whatever M-H's approved scope turns out to be, the *evidence
machinery* is already in place and does not have to be invented under time pressure. It
is deliberately scope-independent: it adds **no** product feature, **no** new security
mechanism and **no** new authority. It only:

* reads environment facts that decide whether a qualification run is even possible,
* runs the existing M-G.1 §8 matrix via :mod:`qualify_cross_account` (the canonical
  authority — this module never re-implements a check or a verdict),
* traces every §8 requirement to the module and tests that implement it, and
* emits a timestamped, machine-readable evidence bundle plus a readable report.

**Strictly read-only.** It creates no account, registers no service, grants no privilege,
changes no ACL and executes no ``sc.exe`` command. Account probing uses
``LookupAccountNameW``, which resolves names without modifying anything; a name that does
not resolve is reported as absent, which is itself the evidence M-G.0 needs.

Run as a script for a reproducible local snapshot::

    python -m tide.document_pilot.ocr_worker.acceptance_evidence
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
import datetime as _dt
import json
import platform
import sys

from . import qualify_cross_account as q
from . import win32

#: Requirement traceability: M-G.1 §8 item -> (implementing module, test module, note).
#: Kept in this module so it is version-controlled next to the code it describes and can
#: be machine-checked (see tests/test_document_pilot_ocr_audit_fixes.py and the M-H
#: traceability test). "evidence_level" is the level the project may claim TODAY.
@dataclass(frozen=True)
class Trace:
    item: str
    requirement: str
    implementation: str
    tests: str
    evidence_level: str
    blocker: str = ""


REQUIREMENT_TRACE: tuple[Trace, ...] = (
    Trace("E1", "A != B != W from live tokens",
          "qualify_cross_account.assert_distinct_identities / CrossAccountQualifier"
          ".check_distinct_identities; win32.process_token_sid",
          "test_document_pilot_ocr_cross_account.py; test_document_pilot_ocr_audit_fixes.py",
          "MOCK_TESTED",
          "needs three live, provisioned identities"),
    Trace("E2", "Authorized IPC round trip A -> W",
          "parent_engine / worker_main / transport",
          "test_document_pilot_ocr_parent_engine.py; test_document_pilot_ocr_transport.py",
          "REAL_SINGLE_ACCOUNT",
          "real pipes, one account"),
    Trace("E3", "Unauthorized control pipe refused (DACL + peer SID)",
          "win32.build_pipe_sddl; broker.serve_control_connection; "
          "service_host.BrokerServiceHost",
          "test_document_pilot_ocr_service_host.py", "MOCK_TESTED",
          "needs a second distinct local account"),
    Trace("E4", "Unauthorized data pipe refused (DACL + peer SID)",
          "win32.build_pipe_sddl; worker_main data-pipe server",
          "test_document_pilot_ocr_worker.py", "MOCK_TESTED",
          "needs a second distinct local account"),
    Trace("E5", "Peer verification reads the peer process-token SID",
          "win32.PipeConnection.peer_sid / verify_peer_sid",
          "test_document_pilot_ocr_transport.py; test_document_pilot_ocr_audit_fixes.py",
          "REAL_SINGLE_ACCOUNT",
          "mechanism proven on real pipes; rejection of a DIFFERENT account unproven"),
    Trace("E6", "Worker cannot reach parent; inherited handles are exactly three",
          "winspawn.spawn_with_handles (PROC_THREAD_ATTRIBUTE_HANDLE_LIST)",
          "test_document_pilot_ocr_token_launch.py; test_document_pilot_ocr_broker.py",
          "REAL_SINGLE_ACCOUNT",
          "handle restriction proven for real; cross-account denial unproven"),
    Trace("E7", "Parent cannot terminate the worker",
          "qualify_cross_account.check_parent_cannot_terminate_worker",
          "test_document_pilot_ocr_cross_account.py; test_document_pilot_ocr_audit_fixes.py",
          "IMPLEMENTED",
          "ACTIVELY DISPROVEN same-account: PROCESS_TERMINATE is GRANTED"),
    Trace("E8", "Broker can terminate the worker",
          "broker.Broker / win32 Job Object teardown",
          "test_document_pilot_ocr_broker.py", "REAL_SINGLE_ACCOUNT",
          "needs the broker running as its own service identity"),
    Trace("E9", "No orphans: broker death and SCM restart leave zero workers",
          "broker Job Object kill-on-close; service_host.request_stop",
          "test_document_pilot_ocr_broker.py; test_document_pilot_ocr_service_host.py",
          "REAL_SINGLE_ACCOUNT",
          "SCM-driven restart NOT exercised (service deliberately not registered)"),
    Trace("E10", "Model policy: non-admin denied; worker stages and loads",
          "model_acl.assert_source_policy / assert_staged_entry_private; model_staging",
          "test_document_pilot_ocr_model_acl.py; test_document_pilot_ocr_audit_fixes.py",
          "REAL_SINGLE_ACCOUNT",
          "audited on isolated temp trees with a non-admin stand-in; production tree and "
          "real worker SID unqualified"),
)


@dataclass(frozen=True)
class AccountFact:
    """Whether a Windows principal name resolves on this machine (read-only probe)."""

    name: str
    resolves: bool
    sid: str = ""
    error: str = ""


@dataclass(frozen=True)
class EnvironmentFacts:
    collected_at: str
    hostname_known: bool
    os_version: str
    python_version: str
    current_user_sid: str
    accounts: tuple[AccountFact, ...] = ()


#: Principals a real qualification run depends on. Probed, never created.
REQUIRED_PRINCIPALS = ("NT SERVICE\\EkosOcrBroker", "EkosOcrWorker")

#: Stand-ins used when a required principal does not exist. They are syntactically valid
#: and pairwise distinct so the matrix reports "no live token SID was observed" (an
#: absence of evidence) rather than "identities are collapsed" (a disproof) — the two
#: must not be confused in an acceptance document. Neither names a real principal.
UNPROVISIONED_BROKER_SID = "S-1-0-0"
UNPROVISIONED_WORKER_SID = "S-1-0-1"


def probe_account(name: str) -> AccountFact:
    """Resolve a principal name to a SID without changing anything. Never raises."""
    try:
        sid = win32.account_sid(name)
    except Exception as exc:  # noqa: BLE001 - absence is the evidence, not an error
        return AccountFact(name=name, resolves=False, error=type(exc).__name__)
    return AccountFact(name=name, resolves=bool(sid), sid=sid or "")


def collect_environment(*, principals=REQUIRED_PRINCIPALS) -> EnvironmentFacts:
    """Read-only environment snapshot. The hostname is deliberately NOT recorded."""
    try:
        current = win32.current_user_sid()
    except Exception:  # pragma: no cover - token unavailable
        current = ""
    return EnvironmentFacts(
        collected_at=_dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        # Recorded as a boolean only: the evidence bundle is shareable, so it must not
        # carry the operator's machine name or any other personal identifier.
        hostname_known=bool(platform.node()),
        os_version=platform.platform(terse=True),
        python_version=sys.version.split()[0],
        current_user_sid=current,
        accounts=tuple(probe_account(name) for name in principals),
    )


@dataclass(frozen=True)
class EvidenceBundle:
    environment: EnvironmentFacts
    checks: tuple[dict, ...]
    verdict_qualified: bool
    missing_required_checks: tuple[str, ...]
    failed_checks: tuple[str, ...]
    principals_provisioned: bool = False
    trace: tuple[Trace, ...] = field(default=REQUIREMENT_TRACE)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=False)


def collect(*, parent_sid: str | None = None, broker_sid: str | None = None,
            worker_sid: str | None = None, worker_pid: int | None = None,
            observed_worker_sid: str | None = None,
            observed_broker_sid: str | None = None) -> EvidenceBundle:
    """Collect a full evidence bundle.

    Identity arguments default to the probed accounts (absent ones become obviously
    unprovisioned placeholders), so an unprovisioned machine yields an honest
    NOT-QUALIFIED bundle rather than an error or a flattering one.
    """
    environment = collect_environment()
    resolved = {fact.name: fact.sid for fact in environment.accounts if fact.resolves}
    parent = parent_sid or environment.current_user_sid or UNPROVISIONED_BROKER_SID
    broker = broker_sid or resolved.get("NT SERVICE\\EkosOcrBroker") or UNPROVISIONED_BROKER_SID
    worker = worker_sid or resolved.get("EkosOcrWorker") or UNPROVISIONED_WORKER_SID

    qualifier = q.CrossAccountQualifier(
        parent_sid=parent, broker_sid=broker, worker_sid=worker, worker_pid=worker_pid,
        observed_worker_sid=observed_worker_sid, observed_broker_sid=observed_broker_sid)
    checks = qualifier.run()
    return EvidenceBundle(
        environment=environment,
        checks=tuple(asdict(c) for c in checks),
        verdict_qualified=q.is_cross_account_qualified(checks),
        missing_required_checks=q.missing_required_checks(checks),
        failed_checks=tuple(c.id for c in checks if c.status == q.STATUS_FAIL),
        principals_provisioned=all(fact.resolves for fact in environment.accounts),
    )


def render_markdown(bundle: EvidenceBundle) -> str:
    """A report that can be pasted into an acceptance document unmodified."""
    env = bundle.environment
    lines = ["# Document Pilot acceptance evidence", "",
             f"- Collected (UTC): `{env.collected_at}`",
             f"- OS: `{env.os_version}`  Python: `{env.python_version}`",
             f"- Collector SID: `{env.current_user_sid}`", "",
             "## Required principals", "",
             "| Principal | Resolves | SID |", "| --- | --- | --- |"]
    for fact in env.accounts:
        lines.append(f"| `{fact.name}` | {'yes' if fact.resolves else '**no**'} "
                     f"| `{fact.sid or '-'}` |")
    lines += ["", "## M-G.1 §8 acceptance matrix", "",
              "| Item | Status | Detail |", "| --- | --- | --- |"]
    for check in bundle.checks:
        lines.append(f"| {check['id']} | `{check['status']}` | {check['detail']} |")
    lines += ["", "## Requirement traceability", "",
              "| Item | Requirement | Implementation | Tests | Evidence today | Blocker |",
              "| --- | --- | --- | --- | --- | --- |"]
    for trace in bundle.trace:
        lines.append(f"| {trace.item} | {trace.requirement} | `{trace.implementation}` "
                     f"| `{trace.tests}` | **{trace.evidence_level}** | {trace.blocker} |")
    lines += ["", "## Verdict", ""]
    if not bundle.principals_provisioned:
        lines.append("- Required principals are **not provisioned on this machine**, so the "
                     "identity-dependent checks report an *absence of evidence*, not a "
                     "passed or failed boundary.")
    if bundle.failed_checks:
        lines.append(f"- FAILED (disproved): {', '.join(bundle.failed_checks)}")
    if bundle.missing_required_checks:
        lines.append("- Required checks never run: "
                     + ", ".join(bundle.missing_required_checks))
    lines.append(f"- **cross-account isolation: "
                 f"{'QUALIFIED' if bundle.verdict_qualified else 'NOT QUALIFIED'}**")
    if not bundle.verdict_qualified:
        lines.append("- No cross-account isolation claim may be made on this evidence.")
    return "\n".join(lines)


def main(argv=None) -> int:  # pragma: no cover - CLI entry
    argv = list(sys.argv[1:] if argv is None else argv)
    bundle = collect()
    if "--json" in argv:
        print(bundle.to_json())
    else:
        print(render_markdown(bundle))
    return 0 if bundle.verdict_qualified else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
