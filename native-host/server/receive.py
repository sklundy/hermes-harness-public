# TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
"""Noninteractive forced command for one authorized sender key. No TCP listener."""
import json
import os
from pathlib import Path
import signal
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import private_jobs as private
import server

def main():
    os.umask(0o077)
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    if hasattr(signal,"alarm"):
        signal.alarm(40)
    else:
        import threading
        timer=threading.Timer(40,lambda:os._exit(1))
        timer.daemon=True
        timer.start()
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    error={"protocol":private.COMMAND,"error":"declined"}
    try:
        if os.environ.get("SSH_ORIGINAL_COMMAND")!=private.COMMAND or len(sys.argv)!=2 or sys.stdin.isatty():
            return error
        source, _, destination, _ = os.environ["SSH_CONNECTION"].split()
        private.private_ip(destination)
        raw=sys.stdin.buffer.readline(65537)
        if len(raw)>65536 or not raw.endswith(b"\n"):
            return error
        return private.receive(sys.argv[1],source,json.loads(raw),server.queue,server.helper)
    except Exception:
        # No host paths, secrets, queue diagnostics or exception details cross the boundary.
        return error

if __name__=="__main__":
    print(json.dumps(main(),ensure_ascii=True))
# TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
