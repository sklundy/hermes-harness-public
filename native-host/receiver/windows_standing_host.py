# TIMESTAMP START 2026-12-24T21:26:31-05:00 | REVISION R000156
"""Contained Windows managed host, not a service or dispatch permission.

Only the existing exclusive authorized worker may use this component. The
one-shot local key and job travel only through the process-bound private pipe.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from standing_host import require,managed_probe,perm,host
# TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
from hermes_bound_bridge import canon,parse_result,NativeCleanupUncertain
# TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
from backend_contract import strict_json
from windows_job import _Job,_supported
from windows_message_pipe import WindowsMessagePipe
from windows_message_client import WindowsMessageClient

NATIVE_DISPATCH_ENABLED=False
HERE=Path(__file__).resolve().parent

def base_identity(binding):
    """Fail closed unless the installed venv uses this exact base interpreter."""
    require(_supported(),"native Windows x64 worker required")
    src=Path(binding.source)
    venv=src/"venv"
    exe=venv/"Scripts"/"python.exe"
    cfg=venv/"pyvenv.cfg"
    for path in (exe,cfg,Path(sys.executable),Path(sys._base_executable)):
        host.no_reparse(path)
    require(exe.resolve(strict=True)==Path(binding.python).resolve(strict=True)
            and exe.is_file(),"exact installed venv required")
    require(cfg.is_file() and 0<cfg.stat().st_size<=16384,"venv binding required")
    raw=cfg.read_bytes()
    values={}
    for line in raw.decode("utf-8-sig",errors="strict").splitlines():
        if "=" not in line:continue
        k,v=(x.strip() for x in line.split("=",1))
        require(k not in values,"duplicate venv binding")
        values[k]=v
    base=Path(sys.executable).resolve(strict=True)
    require(base==Path(sys._base_executable).resolve(strict=True)
            and base== (Path(values.get("home",""))/"python.exe").resolve(strict=True),
            "base interpreter does not match installed venv")
    if values.get("executable"):
        require(base==Path(values["executable"]).resolve(strict=True),"venv executable differs")
    st=base.stat()
    return (str(base),st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,
            hashlib.sha256(raw).hexdigest())

def child_main(name,server_pid):
    # Earlier bootstrap has set the private HOME and disabled all plugin/rule
    # entrypoints. No task-provided code, executable, credential or payload
    # is put on the command line or inherited from the ambient environment.
    from standing_receiver import invoke_standing
    client=WindowsMessageClient(name,server_pid)
    try:
        cfg=client.recv()
        require(set(cfg)=={"source","model","port","key","job"},"exact child configuration required")
        ready=[]
        def emit(frame):
            require(not ready,"one readiness frame required")
            ready.append(frame);client.send(frame)
        def read_permit(_):
            # Parent enforces the absolute deadline and contained child stop.
            return client.recv_raw()
        result=invoke_standing(cfg["job"],source=cfg["source"],expected_model=cfg["model"],
            expected_port=cfg["port"],local_key=cfg["key"],emit_ready=emit,read_permit=read_permit)
        require(len(ready)==1,"missing readiness receipt")
        frame=ready[0]
        client.send(dict(dispatch=frame["dispatch"],payload_sha=frame["payload_sha"],
            epoch=frame["epoch"],nonce=frame["nonce"],status="done",**result))
    finally:client.close()

def managed_windows_runner(spec,*,bridge,owner_allows,exclusive_worker,
                           startup_timeout=360,inference_timeout=660):
    require(_supported() and exclusive_worker is True and callable(owner_allows)
        and callable(getattr(bridge,"allowed",None)),"verified existing Windows worker required")
    require(type(spec) is dict and type(startup_timeout) in (float,int) and 0<startup_timeout<=360
        and type(inference_timeout) in (float,int) and 0<inference_timeout<=660,"bounded runtime required")
    spec=dict(spec)
    def run(item,meta,at_boundary):
        def allowed():
            return bridge.allowed() is True and owner_allows(dict(meta),dict(spec)) is True
        require(allowed(),"owner authority or lease unavailable")
        binding=managed_probe(spec);base=base_identity(binding)
        def verify():
            require(allowed() and managed_probe(spec)==binding and base_identity(binding)==base,
                    "standing authority or runtime changed")
        root=perm.private_dir(perm.STATE)
        # mkdtemp's protection is checked before transmitting any private data.
        with tempfile.TemporaryDirectory(prefix="standing-win-",dir=root) as work:
            work=perm.private_dir(Path(work))
            require(allowed(),"owner authority expired before preparation")
            pipe=WindowsMessagePipe()
            # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
            job=None;construction_attempted=False
            # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
            try:
                # Trusted constants only. Secrets and job content are excluded.
                code=("import os,sys,pathlib;root=pathlib.Path.cwd();"
                    "os.environ.update(HOME=str(root),USERPROFILE=str(root),HERMES_HOME=str(root/'hermes'),"
                    "HERMES_DISABLE_PLUGINS='1',HERMES_IGNORE_RULES='1',HERMES_SKIP_DOTENV='1',"
                    "HERMES_SKIP_UPDATE_CHECK='1',HERMES_QUIET='1',HF_HUB_OFFLINE='1',"
                    "NO_PROXY='*',DO_NOT_TRACK='1',OTEL_SDK_DISABLED='true');"
                    f"sys.path.insert(0,{str(HERE)!r});"
                    "from windows_standing_host import child_main;"
                    f"child_main({pipe.name!r},{os.getpid()})")
                # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
                construction_attempted=True
                job=_Job(work,code)
                # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
                deadline=time.monotonic()+startup_timeout
                def remaining():
                    n=deadline-time.monotonic()
                    require(n>0 and allowed(),"startup deadline or authority expired")
                    return n
                pipe.connect(allowed,remaining());pipe.require_child(job.process)
                verify()
                # Bounded exact initial frame goes only to that owned child.
                raw=canon(dict(item,port=binding.port,standing=meta)).decode("utf-8")
                config=dict(source=binding.source,model=binding.model,port=binding.port,key=binding.key,job=raw)
                pipe.write_message(config,allowed,remaining())
                frame=pipe.read_message(allowed,remaining())
                verify()
                def send(_):
                    verify() # after durable burn, before exact permit
                    permit={k:v for k,v in frame.items() if k!="standing_ready"};permit["permit"]="invoke"
                    seconds=min(inference_timeout,frame["deadline"]-time.time())
                    require(seconds>0,"permit expired")
                    pipe.write_message(permit,lambda:allowed() and time.time()<frame["deadline"],seconds)
                    result=pipe.read_message(allowed,inference_timeout)
                    expected=dict(dispatch=meta["dispatch"],payload_sha=meta["payload_sha"],epoch=meta["epoch"],
                                  nonce=frame["nonce"],status="done")
                    require(set(result)==set(expected)|{"model","tools","text"}
                            and all(result[k]==v for k,v in expected.items()),"result identity mismatch")
                    out=parse_result(canon({k:result[k] for k in ("model","tools","text")}),binding.model)
                    job.await_empty(5)
                    require(job.exit_code()==0,"contained child exit not verified")
                    pipe.end_of_stream()
                    verify()
                    return out
                return at_boundary(frame,send)
            finally:
                # TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
                try:
                    try:
                        if job is not None:job.close()
                    finally:pipe.close()
                except Exception as exc:raise NativeCleanupUncertain("owned Windows cleanup unverified") from exc
                # TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
                # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
                # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
                # An exception from the constructor may leave suspended child
                # cleanup uncertain. Closing a pipe proves no process cessation.
                if construction_attempted and job is None:
                    raise NativeCleanupUncertain("Windows construction did not supply an owned handle")
                if callable(getattr(at_boundary,"confirm_cleanup",None)):
                    at_boundary.confirm_cleanup()
                # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
                # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
    return run
# TIMESTAMP END 2026-12-24T21:26:31-05:00 | REVISION R000156
