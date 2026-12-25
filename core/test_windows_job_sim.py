# TIMESTAMP START 2026-12-24T17:17:03-05:00 | REVISION R000110
"""Simulated Win32 calls on a 64-bit host. This is NOT native Windows evidence."""
import ctypes as C
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import windows_job as win


class Fn:
    def __init__(self, fn):
        self.fn = fn
        self.argtypes = None
        self.restype = "unset"
    def __call__(self, *args):
        if self.argtypes is None or self.restype == "unset":
            raise AssertionError("missing explicit ctypes signature")
        return self.fn(*args)


class FakeKernel:
    # Above 32 bits so tests detect accidental truncation in the Python path.
    JOB=0x100000011
    PROCESS=0x200000022
    THREAD=0x300000033
    def __init__(self, *, membership=True, create_ok=True, resume_count=1,
                 terminate_ok=True, accounting_ok=True, stuck_after_stop=False):
        self.membership=membership;self.create_ok=create_ok
        self.resume_count=resume_count;self.terminate_ok=terminate_ok
        self.accounting_ok=accounting_ok;self.stuck_after_stop=stuck_after_stop
        self.events=[];self.last_error=0;self.active=0;self.alive=False
        self.closed=[];self.in_job=False;self.attribute=False
        for name in ("CreateJobObjectW","SetInformationJobObject",
                     "InitializeProcThreadAttributeList","UpdateProcThreadAttribute",
                     "DeleteProcThreadAttributeList","CreateProcessW","IsProcessInJob",
                     "ResumeThread","TerminateJobObject","TerminateProcess",
                     "WaitForSingleObject","GetExitCodeProcess","QueryInformationJobObject",
                     "CloseHandle"):
            setattr(self,name,Fn(getattr(self,"_"+name)))
    def _CreateJobObjectW(self,attrs,name):
        assert attrs is None and name is None
        self.events.append("job")
        return self.JOB
    def _SetInformationJobObject(self,job,kind,ptr,size):
        assert job==self.JOB and kind==9 and size==144
        assert ptr._obj.BasicLimitInformation.LimitFlags==0x2000
        self.events.append("kill-on-close")
        return 1
    def _InitializeProcThreadAttributeList(self,attrs,count,flags,n):
        assert count==1 and flags==0
        if attrs is None:
            n._obj.value=128;self.last_error=122
            self.events.append("size-probe")
            return 0
        assert C.addressof(attrs)%C.sizeof(C.c_void_p)==0
        self.events.append("attributes-init")
        return 1
    def _UpdateProcThreadAttribute(self,attrs,flags,attribute,jobs,size,a,b):
        assert flags==0 and attribute==0x0002000D
        assert size==C.sizeof(C.c_void_p) and jobs._obj[0]==self.JOB
        assert a is None and b is None
        self.attribute=True;self.events.append("job-list")
        return 1
    def _DeleteProcThreadAttributeList(self,attrs):
        self.events.append("attributes-delete")
    def _CreateProcessW(self,exe,command,pa,ta,inherit,flags,env,cwd,si,pi):
        assert self.attribute and exe.endswith("python.exe") and C.sizeof(command)>0
        assert pa is None and ta is None and inherit is False
        assert flags==0x80000|0x4|0x400 and si._obj.cb==112
        assert Path(cwd).is_dir()
        self.events.append("create-suspended-atomic")
        if not self.create_ok:
            self.last_error=5;return 0
        self.alive=True;self.in_job=self.membership;self.active=int(self.in_job)
        pi._obj.hProcess=self.PROCESS;pi._obj.hThread=self.THREAD
        pi._obj.dwProcessId=123;pi._obj.dwThreadId=456
        return 1
    def _IsProcessInJob(self,p,j,result):
        assert p==self.PROCESS and j==self.JOB
        result._obj.value=int(self.membership)
        self.events.append("membership")
        return 1
    def _ResumeThread(self,thread):
        assert thread==self.THREAD and self.in_job and self.events[-1]=="membership"
        self.events.append("resume")
        if self.resume_count==1: self.active=2 # modeled child plus grandchild
        return self.resume_count
    def _TerminateJobObject(self,job,exit_code):
        assert job==self.JOB
        self.events.append("terminate-job")
        if not self.terminate_ok:self.last_error=5;return 0
        if not self.stuck_after_stop:self.active=0;self.alive=False
        return 1
    def _TerminateProcess(self,process,code):
        assert process==self.PROCESS
        self.events.append("terminate-owned-process")
        self.alive=False;self.active=0
        return 1
    def _WaitForSingleObject(self,process,timeout):
        assert process==self.PROCESS
        return 258 if self.alive else 0
    def _GetExitCodeProcess(self,process,code):
        assert process==self.PROCESS and not self.alive
        code._obj.value=0
        return 1
    def _QueryInformationJobObject(self,job,kind,ptr,size,returned):
        assert job==self.JOB and kind==1 and size==48
        self.events.append("query-active")
        if not self.accounting_ok:self.last_error=5;return 0
        ptr._obj.ActiveProcesses=self.active;returned._obj.value=size
        return 1
    def _CloseHandle(self,handle):
        assert handle in (self.JOB,self.PROCESS,self.THREAD) and handle not in self.closed
        self.closed.append(handle)
        if handle==self.JOB:self.active=0;self.alive=False # modeled only
        return 1


@unittest.skipUnless(C.sizeof(C.c_void_p)==8,"64-bit simulated ABI required")
class WindowsSimulation(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.exe=self.root/"python.exe";self.exe.write_bytes(b"simulated, never executed")
        self.w=types.ModuleType("ctypes.wintypes")
        for k,v in {"HANDLE":C.c_void_p,"DWORD":C.c_uint32,"BOOL":C.c_int32,
                    "WORD":C.c_uint16,"UINT":C.c_uint32,"LPWSTR":C.c_wchar_p,
                    "LPCWSTR":C.c_wchar_p}.items():setattr(self.w,k,v)

    def simulate(self,k,**kw):
        # Mock only the Windows binding and ABI types, never subprocess or OS actions.
        with patch.object(win,"_supported",return_value=True), \
             patch.object(win.sys,"executable",str(self.exe)), \
             patch.dict(os.environ,{"SystemRoot":r"C:\Windows"}), \
             patch.dict(sys.modules,{"ctypes.wintypes":self.w}), \
             patch.object(C,"wintypes",self.w,create=True), \
             patch.object(C,"WinDLL",return_value=k,create=True), \
             patch.object(C,"get_last_error",side_effect=lambda:k.last_error,create=True):
            return win._fixture(self.root,**kw)

    def test_atomic_enrollment_before_resume(self):
        k=FakeKernel();j=self.simulate(k)
        self.assertEqual(k.events[:7],["job","kill-on-close","size-probe","attributes-init",
                         "job-list","create-suspended-atomic","membership"])
        self.assertEqual(k.events[7],"resume")
        self.assertEqual(k.CreateJobObjectW.restype,C.c_void_p)
        self.assertEqual(j.active(),2)
        j.close()
        self.assertEqual(k.active,0)
        self.assertEqual(k.closed,[k.THREAD,k.PROCESS,k.JOB])

    def test_membership_failure_never_resumes(self):
        k=FakeKernel(membership=False)
        with self.assertRaisesRegex(RuntimeError,"membership not verified"):
            self.simulate(k)
        self.assertNotIn("resume",k.events)
        self.assertIn("terminate-owned-process",k.events)
        self.assertEqual(k.closed,[k.THREAD,k.PROCESS,k.JOB])

    def test_injected_membership_failure_even_in_job(self):
        k=FakeKernel()
        with self.assertRaisesRegex(RuntimeError,"membership not verified"):
            self.simulate(k,inject_failure=True)
        self.assertNotIn("resume",k.events)
        self.assertEqual(k.closed,[k.THREAD,k.PROCESS,k.JOB])

    def test_create_failure_leaks_no_handles(self):
        k=FakeKernel(create_ok=False)
        with self.assertRaises(OSError):self.simulate(k)
        self.assertNotIn("membership",k.events)
        self.assertNotIn("resume",k.events)
        self.assertEqual(k.closed,[k.JOB])
        self.assertIn("attributes-delete",k.events)

    def test_bad_resume_count_terminates_suspended_child(self):
        k=FakeKernel(resume_count=2)
        with self.assertRaisesRegex(RuntimeError,"unexpected resume"):
            self.simulate(k)
        self.assertIn("terminate-owned-process",k.events)
        self.assertEqual(k.closed,[k.THREAD,k.PROCESS,k.JOB])

    def test_failed_stop_is_not_positive_clearance(self):
        k=FakeKernel(terminate_ok=False);j=self.simulate(k)
        with patch.object(C,"get_last_error",side_effect=lambda:k.last_error,create=True):
            with self.assertRaises(OSError):j.close()
        self.assertTrue(j.closed)
        self.assertEqual(k.closed,[k.THREAD,k.PROCESS,k.JOB])
        self.assertIn("terminate-job",k.events)

    def test_stop_timeout_holds_even_when_native_call_replies_success(self):
        k=FakeKernel(stuck_after_stop=True);j=self.simulate(k)
        with patch.object(win.time,"monotonic",side_effect=[0,6]), \
             patch.object(C,"get_last_error",side_effect=lambda:k.last_error,create=True):
            with self.assertRaisesRegex(RuntimeError,"uncertain job termination"):j.close()
        self.assertEqual(k.closed,[k.THREAD,k.PROCESS,k.JOB])
        self.assertTrue(j.closed)

    # TIMESTAMP START 2026-12-24T19:56:31-05:00 | REVISION R000142
    def test_zero_accounting_without_signaled_child_is_held(self):
        k=FakeKernel();j=self.simulate(k)
        k.active=0;self.assertTrue(k.alive)
        with patch.object(win.time,"monotonic",side_effect=[0,6]), \
             patch.object(C,"get_last_error",side_effect=lambda:k.last_error,create=True):
            with self.assertRaisesRegex(RuntimeError,"uncertain job termination"):j.close()
        self.assertTrue(j.closed)
        self.assertEqual(k.closed,[k.THREAD,k.PROCESS,k.JOB])
    # TIMESTAMP END 2026-12-24T19:56:31-05:00 | REVISION R000142

    def test_accounting_failure_closes_and_holds(self):
        k=FakeKernel();j=self.simulate(k);k.accounting_ok=False
        with patch.object(C,"get_last_error",side_effect=lambda:k.last_error,create=True):
            with self.assertRaises(OSError):j.close()
        self.assertEqual(k.closed,[k.THREAD,k.PROCESS,k.JOB])
        self.assertFalse(win.NATIVE_DISPATCH_ENABLED)
# TIMESTAMP END 2026-12-24T17:17:03-05:00 | REVISION R000110
