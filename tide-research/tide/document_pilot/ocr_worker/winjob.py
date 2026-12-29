"""M-E: Windows Job Object ownership for OCR workers.

The broker creates and owns one Job Object per worker. Verified empirically on this
machine during M-E bring-up (struct sizes JOBOBJECT_EXTENDED_LIMIT_INFORMATION=144,
BASIC_LIMIT=64, BASIC_ACCOUNTING=48; kill-on-job-close terminates a real assigned
child; memory limits round-trip through Query; CPU hard-cap accepted).

Limits configured:
* ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`` — closing the broker's job handle (or the
  broker process dying) terminates the worker: the broker is the sole terminator.
* per-process and aggregate job **memory** limits.
* optional CPU **rate** hard cap (a share of CPU, not a wall-clock bound).

**Not configured:** ``JOB_OBJECT_LIMIT_ACTIVE_PROCESS``. M-D reported PaddleX
process behaviour as UNQUALIFIED, so the active-process limit stays disabled; see
``set_limits``' refusal to accept ``active_process`` and the M-E doc.

CPU-rate and CPU-time are process-scheduling limits, NOT wall-clock timeouts; the
broker's wall-clock watchdog (``broker``) is a separate mechanism.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

_SIZE_T = ctypes.c_size_t
_ULONGLONG = ctypes.c_ulonglong
_ULONG_PTR = ctypes.c_size_t
_LPVOID = wintypes.LPVOID

_JobObjectBasicAccountingInformation = 1
_JobObjectExtendedLimitInformation = 9
_JobObjectCpuRateControlInformation = 15

_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_LIMIT_PROCESS_MEMORY = 0x00000100
_LIMIT_JOB_MEMORY = 0x00000200
_LIMIT_ACTIVE_PROCESS = 0x00000008   # deliberately never set (UNQUALIFIED)
_CPU_RATE_ENABLE = 0x1
_CPU_RATE_HARD_CAP = 0x4


class JobError(OSError):
    """A Job Object operation failed. Messages carry no secrets/paths."""


class _BASIC_LIMIT(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
                ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER), ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", _SIZE_T), ("MaximumWorkingSetSize", _SIZE_T),
                ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", _ULONG_PTR),
                ("PriorityClass", wintypes.DWORD), ("SchedulerClass", wintypes.DWORD)]


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, _ULONGLONG) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                          "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _EXTENDED_LIMIT(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BASIC_LIMIT), ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", _SIZE_T), ("JobMemoryLimit", _SIZE_T),
                ("PeakProcessMemoryUsed", _SIZE_T), ("PeakJobMemoryUsed", _SIZE_T)]


class _BASIC_ACCOUNTING(ctypes.Structure):
    _fields_ = [("TotalUserTime", wintypes.LARGE_INTEGER), ("TotalKernelTime", wintypes.LARGE_INTEGER),
                ("ThisPeriodTotalUserTime", wintypes.LARGE_INTEGER),
                ("ThisPeriodTotalKernelTime", wintypes.LARGE_INTEGER), ("TotalPageFaultCount", wintypes.DWORD),
                ("TotalProcesses", wintypes.DWORD), ("ActiveProcesses", wintypes.DWORD),
                ("TotalTerminatedProcesses", wintypes.DWORD)]


class _CPU_RATE(ctypes.Structure):
    _fields_ = [("ControlFlags", wintypes.DWORD), ("CpuRate", wintypes.DWORD)]


def _load():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [_LPVOID, wintypes.LPCWSTR]
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, _LPVOID, wintypes.DWORD]
    k.SetInformationJobObject.restype = wintypes.BOOL
    k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, _LPVOID, wintypes.DWORD,
                                            ctypes.POINTER(wintypes.DWORD)]
    k.QueryInformationJobObject.restype = wintypes.BOOL
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.AssignProcessToJobObject.restype = wintypes.BOOL
    k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.TerminateJobObject.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


_K32 = _load()
_INVALID = ctypes.c_void_p(-1).value


class JobObject:
    """A broker-owned Job Object. Closing it (or broker death) kills its workers."""

    def __init__(self):
        handle = _K32.CreateJobObjectW(None, None)
        if not handle or handle == _INVALID:
            raise JobError("job object could not be created")
        self._handle = handle
        self._closed = False

    @property
    def handle(self) -> int:
        return self._handle

    def set_limits(self, *, kill_on_close: bool = True, process_memory_bytes: int | None = None,
                   job_memory_bytes: int | None = None, cpu_rate_percent: float | None = None,
                   active_process: None = None) -> None:
        """Configure justified limits. ``active_process`` is refused: the PaddleX
        active-process count is UNQUALIFIED (M-D), so that limit is never set here."""
        if active_process is not None:
            raise JobError("active-process limit is UNQUALIFIED and must not be set in M-E")
        ext = _EXTENDED_LIMIT()
        flags = 0
        if kill_on_close:
            flags |= _LIMIT_KILL_ON_JOB_CLOSE
        if process_memory_bytes is not None:
            if type(process_memory_bytes) is not int or process_memory_bytes <= 0:
                raise JobError("invalid per-process memory limit")
            flags |= _LIMIT_PROCESS_MEMORY
            ext.ProcessMemoryLimit = process_memory_bytes
        if job_memory_bytes is not None:
            if type(job_memory_bytes) is not int or job_memory_bytes <= 0:
                raise JobError("invalid job memory limit")
            flags |= _LIMIT_JOB_MEMORY
            ext.JobMemoryLimit = job_memory_bytes
        ext.BasicLimitInformation.LimitFlags = flags
        if not _K32.SetInformationJobObject(self._handle, _JobObjectExtendedLimitInformation,
                                            ctypes.byref(ext), ctypes.sizeof(ext)):
            raise JobError("job extended limits could not be set")
        if cpu_rate_percent is not None:
            if not (0 < cpu_rate_percent <= 100):
                raise JobError("cpu rate percent out of range")
            cpu = _CPU_RATE()
            cpu.ControlFlags = _CPU_RATE_ENABLE | _CPU_RATE_HARD_CAP
            cpu.CpuRate = int(round(cpu_rate_percent * 100))  # units of 0.01%
            if not _K32.SetInformationJobObject(self._handle, _JobObjectCpuRateControlInformation,
                                                ctypes.byref(cpu), ctypes.sizeof(cpu)):
                raise JobError("job cpu rate control could not be set")

    def limit_flags(self) -> int:
        ext = _EXTENDED_LIMIT()
        ret = wintypes.DWORD()
        if not _K32.QueryInformationJobObject(self._handle, _JobObjectExtendedLimitInformation,
                                              ctypes.byref(ext), ctypes.sizeof(ext), ctypes.byref(ret)):
            raise JobError("job limits could not be queried")
        return int(ext.BasicLimitInformation.LimitFlags)

    def active_process_limit_enabled(self) -> bool:
        return bool(self.limit_flags() & _LIMIT_ACTIVE_PROCESS)

    def assign(self, process_handle: int) -> None:
        if not _K32.AssignProcessToJobObject(self._handle, wintypes.HANDLE(process_handle)):
            raise JobError("process could not be assigned to the job")

    def accounting(self) -> tuple[int, int, int]:
        """(active_processes, total_processes, total_terminated_processes)."""
        info = _BASIC_ACCOUNTING()
        ret = wintypes.DWORD()
        if not _K32.QueryInformationJobObject(self._handle, _JobObjectBasicAccountingInformation,
                                              ctypes.byref(info), ctypes.sizeof(info), ctypes.byref(ret)):
            raise JobError("job accounting could not be queried")
        return info.ActiveProcesses, info.TotalProcesses, info.TotalTerminatedProcesses

    def terminate(self, exit_code: int = 1) -> None:
        if not self._closed:
            _K32.TerminateJobObject(self._handle, exit_code)

    def close(self) -> None:
        """Close the job handle. With kill-on-close set, this terminates the worker."""
        if not self._closed:
            self._closed = True
            _K32.CloseHandle(wintypes.HANDLE(self._handle))
