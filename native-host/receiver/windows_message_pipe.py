# TIMESTAMP START 2026-12-24T21:16:26-05:00 | REVISION R000154
"""One contained Windows local pipe. No listener service or dispatch authority."""
import ctypes as C
import json
import os
import secrets
import time

NATIVE_DISPATCH_ENABLED=False
MESSAGE_MODE=0x0000000E  # TYPE_MESSAGE | READMODE_MESSAGE | REJECT_REMOTE_CLIENTS
_BYTE_FIXTURE=0x00000008  # REJECT_REMOTE_CLIENTS

class WindowsMessagePipe:
    def __init__(self,*,mode=MESSAGE_MODE):
        if os.name!="nt" or C.sizeof(C.c_void_p)!=8 or mode not in (MESSAGE_MODE,_BYTE_FIXTURE):
            raise RuntimeError("verified native Windows pipe required")
        import win32api,win32event,win32file,win32pipe,win32security,pywintypes
        from ctypes import wintypes as W
        self.api=win32api;self.ev=win32event;self.f=win32file;self.p=win32pipe
        self.sec=win32security;self.types=pywintypes;self.mode=mode
        self.closed=False;self.verified=False;self.events=[]
        token=self.sec.OpenProcessToken(self.api.GetCurrentProcess(),8)
        try:sid=self.sec.ConvertSidToStringSid(self.sec.GetTokenInformation(token,self.sec.TokenUser)[0])
        finally:token.Close()
        self.sa=self.types.SECURITY_ATTRIBUTES()
        self.sa.SECURITY_DESCRIPTOR=self.sec.ConvertStringSecurityDescriptorToSecurityDescriptor(
            f"D:P(A;;GA;;;{sid})",1)
        self.sa.bInheritHandle=False
        self.name=r"\\.\pipe\hermes-bound-"+secrets.token_hex(24)
        self.k=C.WinDLL("kernel32",use_last_error=True);self.D=W.DWORD
        self.k.GetNamedPipeClientProcessId.argtypes=[W.HANDLE,C.POINTER(W.DWORD)]
        self.k.GetNamedPipeClientProcessId.restype=W.BOOL
        self.k.GetProcessId.argtypes=[W.HANDLE];self.k.GetProcessId.restype=W.DWORD
        self.pipe=self._make_pipe()

    def _make_pipe(self):
        # First-instance-only, overlapped I/O, one local instance, 8192-byte buffers.
        return self.p.CreateNamedPipe(self.name,0x00000003|0x00080000|0x40000000,
                                      self.mode,1,8192,8192,0,self.sa)

    def close(self):
        if self.closed:return
        self.closed=True;self.verified=False
        try:self.pipe.Close()
        finally:
            for ol in self.events:
                ol.hEvent.Close()
            self.events.clear()

    def event(self):
        if self.closed or len(self.events)>=12:raise ValueError("bounded native pipe operations required")
        ol=self.types.OVERLAPPED();ol.hEvent=self.ev.CreateEvent(None,True,False,None)
        self.events.append(ol)
        return ol

    def wait(self,ol,status,keep_running=lambda:True,timeout=5):
        if type(timeout) not in (int,float) or not 0<timeout<=660:
            raise ValueError("bounded pipe deadline required")
        if status==997:
            end=time.monotonic()+timeout
            while self.ev.WaitForSingleObject(ol.hEvent,50)!=0:
                if time.monotonic()<end and keep_running() is True:continue
                # Drain exactly the cancelled operation without reusing it.
                try:self.f.CancelIoEx(self.pipe,ol)
                except self.types.error as e:
                    if e.winerror!=1168:raise
                if self.ev.WaitForSingleObject(ol.hEvent,5000)!=0:
                    raise TimeoutError("named-pipe cancellation not observed")
                try:self.f.GetOverlappedResult(self.pipe,ol,False)
                except self.types.error:pass
                raise TimeoutError("named-pipe operation timed out or stopped")
        elif status!=0:raise ValueError("unexpected native pipe status")
        if keep_running() is not True:raise TimeoutError("named-pipe operation stopped")
        return self.f.GetOverlappedResult(self.pipe,ol,False)

    def connect(self,keep_running=lambda:True,timeout=5):
        if self.verified:raise ValueError("one connected client required")
        ol=self.event()
        try:status=self.p.ConnectNamedPipe(self.pipe,ol)
        except self.types.error as e:
            if e.winerror==535:
                if keep_running() is not True:raise TimeoutError("stopped")
                return
            if e.winerror!=997:raise
            status=997
        if status==535:
            if keep_running() is not True:raise TimeoutError("stopped")
            return
        self.wait(ol,status or 0,keep_running,timeout)

    def peer_pid(self):
        pid=self.D()
        if not self.k.GetNamedPipeClientProcessId(int(self.pipe),C.byref(pid)):
            raise OSError(C.get_last_error(),"named-pipe client PID")
        return pid.value

    def require_child(self,process_handle):
        # Trust only the exact handle owned by the caller's contained Job Object,
        # not a caller-supplied numeric PID or a task's claim.
        expected=self.k.GetProcessId(process_handle)
        if not expected or self.peer_pid()!=expected:
            raise ValueError("connected process is not the owned child")
        self.verified=True

    def read_message(self,keep=lambda:True,timeout=5):
        if not self.verified or self.mode!=MESSAGE_MODE:raise ValueError("verified message client required")
        from backend_contract import strict_json
        ol=self.event();status,buffer=self.f.ReadFile(self.pipe,8193,ol)
        n=self.wait(ol,status,keep,timeout)
        if not 0<n<=8192:raise ValueError("message bound")
        obj=strict_json(bytes(buffer)[:n])
        if type(obj) is not dict:raise ValueError("object required")
        return obj

    def write_bytes(self,raw,keep=lambda:True,timeout=5):
        if not self.verified or type(raw) is not bytes or not 0<len(raw)<=8192 or keep() is not True:
            raise ValueError("verified bounded child permit required")
        ol=self.event();status,_=self.f.WriteFile(self.pipe,raw,ol)
        if self.wait(ol,status,keep,timeout)!=len(raw):raise ValueError("partial permit")

    def write_message(self,value,keep=lambda:True,timeout=5):
        if self.mode!=MESSAGE_MODE or type(value) is not dict:raise ValueError("message object required")
        raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        self.write_bytes(raw,keep,timeout)

    def end_of_stream(self):
        # Terminal verification is separate from process-tree cleanup, which
        # the owner must already have proved. No additional result is accepted.
        try:self.read_message()
        except self.types.error as exc:
            if exc.winerror in (109,232):return
            raise
        raise ValueError("unexpected additional terminal message")
# TIMESTAMP END 2026-12-24T21:16:26-05:00 | REVISION R000154
