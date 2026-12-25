# TIMESTAMP START 2026-12-24T21:21:05-05:00 | REVISION R000155
"""One-shot child-side local Windows message pipe, not a dispatch adapter.

The trusted parent must own the contained child Job Object and enforce the
overall deadline and cancellation. The child never reconnects or retries.
"""
import ctypes as C
import json
import os
from pathlib import Path
import re
import sys

NATIVE_DISPATCH_ENABLED=False
_MAX=8192

class WindowsMessageClient:
    def __init__(self,name,server_pid):
        if os.name!="nt" or C.sizeof(C.c_void_p)!=8:
            raise RuntimeError("native Windows x64 required")
        prefix=r"\\.\pipe\hermes-bound-"
        if (type(name) is not str or not name.startswith(prefix)
                or re.fullmatch("[0-9a-f]{48}",name[len(prefix):]) is None
                or type(server_pid) is not int or not 0<server_pid<=0xffffffff):
            raise ValueError("trusted local parent identity required")
        from ctypes import wintypes as W
        self.k=C.WinDLL("kernel32",use_last_error=True)
        H,D,B,P=W.HANDLE,W.DWORD,W.BOOL,C.c_void_p
        self.D=D
        def bind(n,a,r):
            f=getattr(self.k,n);f.argtypes=a;f.restype=r;return f
        create=bind("CreateFileW",[W.LPCWSTR,D,D,P,D,D,H],H)
        peer=bind("GetNamedPipeServerProcessId",[H,C.POINTER(D)],B)
        mode=bind("SetNamedPipeHandleState",[H,C.POINTER(D),P,P],B)
        self.read=bind("ReadFile",[H,P,D,C.POINTER(D),P],B)
        self.write=bind("WriteFile",[H,P,D,C.POINTER(D),P],B)
        self._close=bind("CloseHandle",[H],B)
        self.handle=None
        # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION; no impersonation.
        h=create(name,0xC0000000,0,None,3,0x00110000,None)
        if h in (None,C.c_void_p(-1).value):
            raise OSError(C.get_last_error(),"open local pipe")
        self.handle=h
        try:
            pid=D();m=D(2)
            if not peer(h,C.byref(pid)) or pid.value!=server_pid:
                raise ValueError("unexpected local server process")
            if not mode(h,C.byref(m),None,None):
                raise OSError(C.get_last_error(),"message-mode pipe required")
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.handle is not None:
            h=self.handle;self.handle=None
            self._close(h)

    def send(self,obj):
        if self.handle is None or type(obj) is not dict:
            raise ValueError("verified pipe and object required")
        raw=json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        if not 0<len(raw)<=_MAX:raise ValueError("message bound")
        b=C.create_string_buffer(raw);n=self.D()
        if not self.write(self.handle,b,len(raw),C.byref(n),None) or n.value!=len(raw):
            raise OSError(C.get_last_error(),"message write failed")

    def recv_raw(self):
        if self.handle is None:raise ValueError("verified pipe required")
        b=C.create_string_buffer(_MAX+1);n=self.D()
        if not self.read(self.handle,b,_MAX+1,C.byref(n),None) or not 0<n.value<=_MAX:
            raise ValueError("invalid or incomplete message")
        return b.raw[:n.value].decode("utf-8",errors="strict")

    def recv(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"core"))
        from backend_contract import strict_json
        obj=strict_json(self.recv_raw())
        if type(obj) is not dict:raise ValueError("message object required")
        return obj
# TIMESTAMP END 2026-12-24T21:21:05-05:00 | REVISION R000155
