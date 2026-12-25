# TIMESTAMP START 2026-12-24T19:43:11-05:00 | REVISION R000139
"""Bounded loopback IPC fixture primitives. Not a native dispatch adapter."""
import hmac
import json
import math
import re
import socket
import time
from backend_contract import strict_json

HEX64=re.compile(r"[a-f0-9]{64}\Z")
MAX_FRAME=8192

def _loopback(sock):
    if sock.family!=socket.AF_INET or sock.getpeername()[0]!="127.0.0.1" or sock.getsockname()[0]!="127.0.0.1":
        raise ValueError("loopback peer required")

def _remaining(deadline):
    if type(deadline) not in (int,float) or not math.isfinite(deadline):raise ValueError("invalid deadline")
    left=deadline-time.monotonic()
    if left<=0:raise TimeoutError("fixture deadline expired")
    return left

def send_frame(sock,value,deadline):
    _loopback(sock)
    raw=json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")+b"\n"
    if not 0<len(raw)<=MAX_FRAME:raise ValueError("frame bound")
    sent=0
    while sent<len(raw):
        sock.settimeout(_remaining(deadline));n=sock.send(raw[sent:])
        if n<=0:raise ConnectionError("fixture connection closed")
        sent+=n
    _remaining(deadline)

def receive_frame(sock,deadline):
    _loopback(sock);buf=bytearray()
    while True:
        sock.settimeout(_remaining(deadline));raw=sock.recv(min(4096,MAX_FRAME+1-len(buf)))
        if not raw:raise ConnectionError("incomplete fixture frame")
        buf.extend(raw)
        if len(buf)>MAX_FRAME:raise ValueError("frame bound")
        if b"\n" in buf:
            if buf.count(b"\n")!=1 or not buf.endswith(b"\n"):raise ValueError("pipelined fixture frame")
            _remaining(deadline)
            value=strict_json(bytes(buf[:-1]))
            if type(value) is not dict:raise ValueError("object frame required")
            return value

def authenticate_ready(frame,token):
    if (type(frame) is not dict or set(frame)!={"ready","token","nonce"} or frame["ready"] is not True
        or type(token) is not str or not HEX64.fullmatch(token) or type(frame["token"]) is not str
        or not HEX64.fullmatch(frame["token"]) or not hmac.compare_digest(frame["token"],token)
        or type(frame["nonce"]) is not str or not HEX64.fullmatch(frame["nonce"])):
        raise ValueError("fixture session authentication failed")
    return frame["nonce"]
# TIMESTAMP END 2026-12-24T19:43:11-05:00 | REVISION R000139
