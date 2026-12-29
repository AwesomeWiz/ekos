"""M-H acceptance: lifecycle, restart, failure recovery and cleanup (single account).

These are the M-H acceptance rows that can be qualified **honestly without provisioned
distinct identities**: process-lifecycle ownership, restart cycles, orphan-freedom under
abnormal termination, and staging cleanup on failure. They use real Windows Job Objects,
real child processes, real named pipes and a real NTFS staging tree.

What these tests deliberately do NOT establish, and must never be cited as establishing:

* **cross-account isolation** - every principal here is the same account;
* **SCM-driven restart** - the service is not registered, so the restart tested here is an
  in-process host restart on the same pipe name, which exercises the listener and handle
  lifecycle but not the Service Control Manager;
* **real OCR** - every payload is synthetic; no model is loaded and `APPROVED_MODELS`
  stays empty.

Labels: [REAL-CHILD] real child processes; [REAL-WIN] real kernel objects;
        [REAL-FS] real NTFS tree; [MOCK] logic-level.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")

# Import-time guard: the Windows imports below bind native libraries at import, which
# fails collection on the ubuntu-latest CI runner (see
# tests/test_document_pilot_ci_linux_collection.py).
if sys.platform != "win32":  # pragma: no cover - CI runs this branch on Linux
    pytest.skip("Windows-only: real Job Objects, child processes and NTFS staging",
                allow_module_level=True)

from tide.document_pilot.model_staging import ModelStagingError, staged_models
from tide.document_pilot.ocr_worker import broker as B
from tide.document_pilot.ocr_worker import model_acl, win32, winjob, winspawn

_SLEEPER = f'"{sys.executable}" -c "import time;time.sleep(30)"'


_PIPES_KEPT: list = []


def _spawn_sleeper():
    """A real suspended child with one inheritable handle (winspawn requires a non-empty list)."""
    pipe = win32.create_anonymous_pipe()
    pipe.set_inheritable(read=True, write=False)
    _PIPES_KEPT.append(pipe)
    proc = winspawn.spawn_with_handles(_SLEEPER, [pipe.read_handle], suspended=True,
                                       env=None, cwd=B._WORKER_ENTRY_ROOT)
    return proc, pipe


def _discard(proc, pipe):
    try:
        proc.terminate()
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.close()
    except Exception:  # noqa: BLE001
        pass


# ============================================================================
# H5 / §8.9 - orphan freedom under abnormal termination
# ============================================================================
@windows_only
def test_repeated_launch_teardown_cycles_leave_no_surviving_process():  # [REAL-CHILD]
    """Ten full launch/teardown cycles must leave zero survivors.

    A single-cycle test cannot distinguish "terminated" from "terminated this time"; a
    leak that only shows under repetition is exactly the orphan class M-G.1 §8.9 names.
    """
    pids = []
    for _ in range(10):
        job = winjob.JobObject()
        job.set_limits(kill_on_close=True, process_memory_bytes=256 * 1024 * 1024)
        proc, pipe = _spawn_sleeper()
        try:
            job.assign(proc.process_handle)
            proc.resume()
            pids.append(proc.pid)
            job.close()                      # kill-on-close teardown
            assert proc.wait(5000), "worker survived broker teardown"
        finally:
            _discard(proc, pipe)
    # Every pid must be gone. A reused pid would still be a *different* process, so this
    # asserts absence of the original, which is what orphan-freedom means.
    time.sleep(0.3)
    survivors = [pid for pid in pids if _pid_is_alive_as_sleeper(pid)]
    assert not survivors, f"orphaned workers survived: {survivors}"


def _pid_is_alive_as_sleeper(pid: int) -> bool:
    """True only if the pid is alive AND is still a python sleeper (not a reused pid)."""
    out = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, timeout=30).stdout.strip()
    return "python" in out.lower()


@windows_only
def test_job_handle_lifetime_is_explicit_not_garbage_collected():  # [REAL-CHILD]
    """Records VERIFIED behaviour: dropping the last Python reference does NOT kill the job.

    ``winjob.JobObject`` defines no ``__del__``, so garbage-collecting the wrapper leaves
    the underlying kernel handle open and kill-on-close does **not** fire. I initially
    expected the opposite and the test failed; the implementation is right and the
    expectation was wrong, so the real behaviour is recorded here rather than silently
    assumed either way.

    Why this is sound: orphan-freedom does not depend on the GC. The worker still dies
    when the broker *process* dies, because the OS closes every handle then - which is
    what `test_document_pilot_ocr_broker.py::test_real_broker_crash_kill_on_job_close`
    proves with a real broker process. Explicit lifetime is also the safer design: a
    worker must not be killed by an unrelated collection pause.

    The practical consequence for reviewers: a broker that *leaks* a JobObject wrapper
    in-process keeps that job alive until the broker exits. That is bounded and
    acceptable, but it means an in-process leak does not self-heal.
    """
    job = winjob.JobObject()
    job.set_limits(kill_on_close=True)
    proc, pipe = _spawn_sleeper()
    try:
        job.assign(proc.process_handle)
        proc.resume()
        time.sleep(0.2)
        assert proc.exit_code() is None, "child exited early"

        del job
        import gc
        gc.collect()
        time.sleep(0.5)
        assert proc.exit_code() is None, (
            "child died on GC; if JobObject gained a finalizer, update this test and the "
            "orphan-freedom reasoning in the M-H handover report")

        # The property that DOES hold: an explicit close kills the worker.
        job2 = winjob.JobObject()
        job2.set_limits(kill_on_close=True)
        proc2, pipe2 = _spawn_sleeper()
        try:
            job2.assign(proc2.process_handle)
            proc2.resume()
            time.sleep(0.2)
            job2.close()
            assert proc2.wait(5000), "explicit close() failed to kill the worker"
        finally:
            _discard(proc2, pipe2)
    finally:
        _discard(proc, pipe)


@windows_only
def test_job_accounting_reports_zero_active_after_teardown():  # [REAL-WIN]
    job = winjob.JobObject()
    job.set_limits(kill_on_close=False)
    proc, pipe = _spawn_sleeper()
    try:
        job.assign(proc.process_handle)
        proc.resume()
        time.sleep(0.2)
        active, total, _ = job.accounting()
        assert active >= 1 and total >= 1
        job.terminate(1)
        assert proc.wait(5000)
        time.sleep(0.2)
        active_after, total_after, _ = job.accounting()
        assert active_after == 0, "job still reports active processes after teardown"
        assert total_after >= total, "total accounting went backwards"
    finally:
        job.close()
        _discard(proc, pipe)


# ============================================================================
# H5 - staging failure recovery and cleanup
# ============================================================================
def _source_tree(body: bytes = b"model-bytes"):
    base = Path(tempfile.gettempdir()).resolve()
    src = base / f"ekos-mh-src-{secrets.token_hex(10)}"
    src.mkdir()
    (src / "weights.bin").write_bytes(body)
    return src, {"weights.bin": sha256(body).hexdigest()}


@windows_only
def test_staging_leaves_no_tree_behind_when_verification_fails():  # [REAL-FS]
    """A failed staging run must not leave a partially staged tree on disk."""
    src, sums = _source_tree()
    wrong = {"weights.bin": sha256(b"something-else").hexdigest()}
    staged_root_seen: list[Path] = []
    try:
        with pytest.raises(ModelStagingError):
            with staged_models({"detection": (src, wrong)}) as staged:
                staged_root_seen.append(staged["detection"])
        # Nothing was yielded, and no ekos staging tree is left under TEMP.
        assert staged_root_seen == []
        leftovers = list(Path(tempfile.gettempdir()).glob("ekos-*stag*"))
        assert not leftovers, f"staging residue left behind: {leftovers}"
    finally:
        shutil.rmtree(src, ignore_errors=True)


@windows_only
def test_staged_tree_is_removed_after_a_successful_session():  # [REAL-FS]
    src, sums = _source_tree()
    try:
        with staged_models({"detection": (src, sums)}) as staged:
            root = staged["detection"]
            assert root.is_dir()
        assert not root.exists(), "staged tree outlived its context manager"
        assert not root.parent.exists(), "staging root outlived its context manager"
    finally:
        shutil.rmtree(src, ignore_errors=True)


@windows_only
def test_staging_is_reentrant_across_sequential_sessions():  # [REAL-FS]
    """Ten sequential staging sessions must each succeed and each clean up."""
    src, sums = _source_tree()
    roots = []
    try:
        for _ in range(10):
            with staged_models({"detection": (src, sums)}) as staged:
                root = staged["detection"]
                assert (root / "weights.bin").read_bytes() == b"model-bytes"
                roots.append(root)
            assert not root.exists()
        assert len(set(roots)) == len(roots), "staging reused a directory name"
    finally:
        shutil.rmtree(src, ignore_errors=True)


@windows_only
def test_staged_tree_stays_private_through_a_whole_session():  # [REAL-ACL]
    """The ACL audit holds for the duration, not only at entry (D6 regression at session scope)."""
    stranger = "S-1-5-21-777-888-999-4242"
    src, sums = _source_tree()
    try:
        with staged_models({"detection": (src, sums)}) as staged:
            root = staged["detection"]
            me = win32.current_user_sid()
            for _ in range(3):
                model_acl.assert_staged_entry_private(root, expected_owner_sid=me)
                model_acl.assert_staged_entry_private(root / "weights.bin",
                                                     expected_owner_sid=me,
                                                     require_protected=False)
                assert model_acl.effective_rights(root, stranger) == 0
                assert model_acl.effective_rights(root / "weights.bin", stranger) == 0
                time.sleep(0.05)
    finally:
        shutil.rmtree(src, ignore_errors=True)


# ----------------------------------------------------------------------------
# NOTE: the service-host restart-cycle tests live in
# tests/test_document_pilot_ocr_service_host.py, beside the broker fakes they need.
#
# They were briefly here and imported `_host`/`_catalog`/`WORKER_SID` from that module.
# Under the hosted CI gate's `--import-mode=importlib` (see verify_team.py) that
# cross-test-module import made the interpreter abort with STATUS_STACK_BUFFER_OVERRUN
# (0xC0000409) once the host threads and native handles existed twice over. Importing one
# test module from another is not safe under that import mode, so the tests were moved
# rather than the fixtures duplicated.
# ----------------------------------------------------------------------------
