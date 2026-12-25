# TIMESTAMP START 2026-12-24T16:56:29-05:00 | REVISION R000107
"""Windows-only synthetic Job Object fence. Never enables native dispatch."""
import ctypes as C
import os
import subprocess
import sys
import time
from pathlib import Path

NATIVE_DISPATCH_ENABLED = False


def fixture_environment(root, system_root):
    """Minimal UTF-16LE environment; no inherited credentials or PATH."""
    root, system_root = str(root), str(system_root)
    if not root or not system_root or "\0" in root + system_root or "=" in root + system_root:
        raise ValueError("invalid fixture environment")
    pairs = {"SystemRoot": system_root, "TEMP": root, "TMP": root}
    return "\0".join(f"{name}={pairs[name]}" for name in sorted(pairs, key=str.casefold)) + "\0\0"


def _supported():
    return os.name == "nt" and C.sizeof(C.c_void_p) == 8


class _Job:
    """Owned handles for one fixture only. No general model/command interface."""
    # TIMESTAMP START 2026-12-24T20:31:57-05:00 | REVISION R000148
    def __init__(self, root, child_code, *, inject_membership_failure=False):
    # TIMESTAMP END 2026-12-24T20:31:57-05:00 | REVISION R000148
        if not _supported():
            raise RuntimeError("Windows x64 native fixture required; no dispatch")
        from ctypes import wintypes as W
        self.k = C.WinDLL("kernel32", use_last_error=True)
        self.job = self.process = self.thread = None
        self.closed = False
        self.started = False
        size = C.c_size_t
        ptr = C.c_void_p
        class Basic(C.Structure):
            _fields_ = [("PerProcessUserTimeLimit", C.c_longlong),
                        ("PerJobUserTimeLimit", C.c_longlong), ("LimitFlags", W.DWORD),
                        ("MinimumWorkingSetSize", size), ("MaximumWorkingSetSize", size),
                        ("ActiveProcessLimit", W.DWORD), ("Affinity", size),
                        ("PriorityClass", W.DWORD), ("SchedulingClass", W.DWORD)]
        class Counters(C.Structure):
            _fields_ = [(n, C.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount",
                          "OtherOperationCount", "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]
        class Extended(C.Structure):
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", Counters),
                        ("ProcessMemoryLimit", size), ("JobMemoryLimit", size),
                        ("PeakProcessMemoryUsed", size), ("PeakJobMemoryUsed", size)]
        class Accounting(C.Structure):
            _fields_ = [(n, C.c_longlong) for n in ("TotalUserTime", "TotalKernelTime",
                        "ThisPeriodTotalUserTime", "ThisPeriodTotalKernelTime")] + [
                        (n, W.DWORD) for n in ("TotalPageFaultCount", "TotalProcesses",
                        "ActiveProcesses", "TotalTerminatedProcesses")]
        class Startup(C.Structure):
            _fields_ = [("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR),
                        ("lpTitle", W.LPWSTR)] + [(n, W.DWORD) for n in ("dwX", "dwY", "dwXSize",
                        "dwYSize", "dwXCountChars", "dwYCountChars", "dwFillAttribute", "dwFlags")] + [
                        ("wShowWindow", W.WORD), ("cbReserved2", W.WORD), ("lpReserved2", ptr),
                        ("hStdInput", W.HANDLE), ("hStdOutput", W.HANDLE), ("hStdError", W.HANDLE)]
        class StartupEx(C.Structure):
            _fields_ = [("StartupInfo", Startup), ("lpAttributeList", ptr)]
        class ProcessInfo(C.Structure):
            _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE), ("dwProcessId", W.DWORD),
                        ("dwThreadId", W.DWORD)]
        if (C.sizeof(Basic), C.sizeof(Extended), C.sizeof(Accounting),
                C.sizeof(StartupEx), C.sizeof(ProcessInfo)) != (64, 144, 48, 112, 24):
            raise RuntimeError("unexpected Windows ABI")
        self.Accounting = Accounting
        def bind(name, args, result):
            f = getattr(self.k, name)
            f.argtypes = args
            f.restype = result
        H, D, B = W.HANDLE, W.DWORD, W.BOOL
        bind("CreateJobObjectW", [ptr, W.LPCWSTR], H)
        bind("SetInformationJobObject", [H, C.c_int, ptr, D], B)
        bind("InitializeProcThreadAttributeList", [ptr, D, D, C.POINTER(size)], B)
        bind("UpdateProcThreadAttribute", [ptr, D, size, ptr, size, ptr, ptr], B)
        bind("DeleteProcThreadAttributeList", [ptr], None)
        bind("CreateProcessW", [W.LPCWSTR, W.LPWSTR, ptr, ptr, B, D, ptr, W.LPCWSTR,
                                C.POINTER(Startup), C.POINTER(ProcessInfo)], B)
        bind("IsProcessInJob", [H, H, C.POINTER(B)], B)
        bind("ResumeThread", [H], D)
        bind("TerminateJobObject", [H, W.UINT], B)
        bind("TerminateProcess", [H, W.UINT], B)
        bind("WaitForSingleObject", [H, D], D)
        bind("GetExitCodeProcess", [H, C.POINTER(D)], B)
        bind("QueryInformationJobObject", [H, C.c_int, ptr, D, C.POINTER(D)], B)
        bind("CloseHandle", [H], B)
        self.DWORD = D
        root = Path(root).resolve(strict=True)
        # TIMESTAMP START 2026-12-24T20:31:57-05:00 | REVISION R000148
        # Windows venv launchers may redirect through a second process. Use the
        # same actual base interpreter as this fixture so the OS-owned child PID
        # remains the pipe endpoint; never relax mutual process identification.
        exe=Path(sys.executable).resolve(strict=True)
        # TIMESTAMP END 2026-12-24T20:31:57-05:00 | REVISION R000148
        if not root.is_dir() or not exe.is_file() or exe.suffix.lower() != ".exe":
            raise ValueError("fixture paths invalid")
        block = C.create_unicode_buffer(fixture_environment(root, os.environ["SystemRoot"]))
        command = C.create_unicode_buffer(subprocess.list2cmdline(
            [str(exe), "-I", "-S", "-c", child_code, str(root)]))
        attrs = None
        initialized = False
        try:
            self.job = self.k.CreateJobObjectW(None, None)
            self._ok(self.job, "CreateJobObjectW")
            limits = Extended()
            limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE; no breakaway
            self._ok(self.k.SetInformationJobObject(self.job, 9, C.byref(limits), C.sizeof(limits)),
                     "SetInformationJobObject")
            n = size()
            if self.k.InitializeProcThreadAttributeList(None, 1, 0, C.byref(n)) or C.get_last_error() != 122:
                raise RuntimeError("attribute size probe failed")
            if not 0 < n.value <= 65536:
                raise RuntimeError("invalid attribute size")
            attrs = (ptr * ((n.value + C.sizeof(ptr) - 1) // C.sizeof(ptr)))()
            self._ok(self.k.InitializeProcThreadAttributeList(attrs, 1, 0, C.byref(n)), "Initialize attributes")
            initialized = True
            jobs = (H * 1)(self.job)
            self._ok(self.k.UpdateProcThreadAttribute(attrs, 0, 0x0002000D, C.byref(jobs),
                      C.sizeof(jobs), None, None), "atomic job enrollment")
            si = StartupEx()
            si.StartupInfo.cb = C.sizeof(si)
            si.lpAttributeList = C.cast(attrs, ptr)
            pi = ProcessInfo()
            self._ok(self.k.CreateProcessW(str(exe), command, None, None, False,
                     0x80000 | 0x4 | 0x400, C.cast(block, ptr), str(root),
                     C.byref(si.StartupInfo), C.byref(pi)), "CreateProcessW")
            self.process, self.thread = pi.hProcess, pi.hThread
            belongs = B()
            self._ok(self.k.IsProcessInJob(self.process, self.job, C.byref(belongs)), "IsProcessInJob")
            if not belongs.value or inject_membership_failure:
                raise RuntimeError("membership not verified before resume")
            # Exactly one initial suspension must be removed.
            if self.k.ResumeThread(self.thread) != 1:
                raise RuntimeError("unexpected resume result")
            self.started = True
        except BaseException:
            # Membership failure may leave a suspended process outside the job.
            # Terminate only its exact owned handle; then terminate the job as well.
            try:
                if self.process and not self.started:
                    if self.k.WaitForSingleObject(self.process, 0) != 0:
                        self._ok(self.k.TerminateProcess(self.process, 1), "Terminate suspended process")
                        if self.k.WaitForSingleObject(self.process, 5000) != 0:
                            raise RuntimeError("uncertain suspended process termination")
            finally:
                self.close()
            raise
        finally:
            if initialized:
                self.k.DeleteProcThreadAttributeList(attrs)

    @staticmethod
    def _ok(value, operation):
        if not value:
            raise OSError(C.get_last_error(), operation)

    def active(self):
        if not self.job or self.closed:
            raise RuntimeError("no live owned job")
        count = self.Accounting()
        returned = self.DWORD()
        self._ok(self.k.QueryInformationJobObject(self.job, 1, C.byref(count),
                 C.sizeof(count), C.byref(returned)), "QueryInformationJobObject")
        if returned.value != C.sizeof(count):
            raise RuntimeError("unexpected accounting length")
        return count.ActiveProcesses

    def await_empty(self, timeout=5):
        end = time.monotonic() + timeout
        while True:
            # TIMESTAMP START 2026-12-24T19:56:31-05:00 | REVISION R000142
            # Job accounting can reach zero before the direct process handle
            # signals; independently require both before releasing its cwd.
            if self.active() == 0:
                require_exit = self.k.WaitForSingleObject(self.process, 0) if self.process else 0
                if require_exit == 0:
                    return
                if require_exit != 258:  # WAIT_TIMEOUT
                    raise RuntimeError("uncertain owned process exit")
            # TIMESTAMP END 2026-12-24T19:56:31-05:00 | REVISION R000142
            if time.monotonic() >= end:
                raise RuntimeError("uncertain job termination")
            time.sleep(0.025)

    def exit_code(self):
        if self.k.WaitForSingleObject(self.process, 0) != 0:
            raise RuntimeError("process not confirmed exited")
        code = self.DWORD()
        self._ok(self.k.GetExitCodeProcess(self.process, C.byref(code)), "GetExitCodeProcess")
        return code.value

    def close(self):
        if self.closed:
            return
        # Always close every owned handle, even if explicit cleanup fails.
        # Kill-on-close is backup containment, not proof of a completed STOP.
        error = None
        try:
            # TIMESTAMP START 2026-12-24T19:56:31-05:00 | REVISION R000142
            if self.job:
                if self.active():
                    self._ok(self.k.TerminateJobObject(self.job, 1), "TerminateJobObject")
                self.await_empty()
            # TIMESTAMP END 2026-12-24T19:56:31-05:00 | REVISION R000142
        except BaseException as exc:
            error = exc
        finally:
            for handle in (self.thread, self.process, self.job):
                if handle and not self.k.CloseHandle(handle) and error is None:
                    error = OSError(C.get_last_error(), "CloseHandle")
            self.closed = True
            self.thread = self.process = self.job = None
        if error is not None:
            raise error


# Fixed fixture scripts, no user or model supplied commands or input.
_CHILD = """import pathlib,subprocess,sys,time
root=pathlib.Path(sys.argv[1])
p=subprocess.Popen([sys.executable,'-I','-S','-c',
    'import pathlib,sys,time; r=pathlib.Path(sys.argv[1]); (r/"ready").write_text("ready"); time.sleep(6); (r/"late").write_text("late")',
    str(root)],cwd=str(root),close_fds=True)
p.wait()
"""
_BREAKAWAY = """import pathlib,subprocess,sys
root=pathlib.Path(sys.argv[1])
try:
    p=subprocess.Popen([sys.executable,'-I','-S','-c','pass'],creationflags=0x01000000,close_fds=True)
except OSError as e:
    (root/'breakaway').write_text(str(e.winerror))
else:
    p.wait()
    (root/'breakaway').write_text('ALLOWED')
"""
def _fixture(root, mode="tree", *, inject_failure=False):
    if mode not in ("tree", "breakaway"):
        raise ValueError("unknown fixed fixture")
    return _Job(root, _CHILD if mode == "tree" else _BREAKAWAY,
                inject_membership_failure=inject_failure)


if __name__ == "__main__":
    # Crash-supervisor fixture is intentionally not general job dispatch.
    if len(sys.argv) != 3 or sys.argv[1] != "--crash-fixture":
        raise SystemExit("fixture only")
    job = _fixture(sys.argv[2])
    try:
        job.await_empty(15)
    finally:
        job.close()
# TIMESTAMP END 2026-12-24T16:56:29-05:00 | REVISION R000107
