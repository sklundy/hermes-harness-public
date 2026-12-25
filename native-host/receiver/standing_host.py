# TIMESTAMP START 2026-12-24T21:02:02-05:00 | REVISION R000152
"""Contained POSIX runner component for an existing, authorized single worker.

Not a service or standalone dispatcher. No owner authority, lease, model selection,
or registration is created here. The caller must supply an independently verified
existing-worker permission check and an exact owner-authorized managed model spec.
"""
from dataclasses import dataclass,field
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(ROOT/"core"),str(HERE.parent/"server")]
from backend_contract import strict_json
from hermes_bound_bridge import pipe_runner
import host
import permissions_local as perm

CONFIG="standing-local.json"
# No new transport is enabled by importing this module.
NATIVE_DISPATCH_ENABLED=False

@dataclass(frozen=True)
class RuntimeBinding:
    python:str
    source:str
    model:str
    port:int
    fingerprint:str
    identity:str
    key:str=field(repr=False)

def require(condition,reason):
    if condition is not True:raise PermissionError(reason)

def managed_probe(spec):
    """Verify the exact managed llama.cpp process, socket, model and installation.

    Other loopback endpoints may forward to cloud and are not enabled here.
    Reads only existing owner configuration; does not start or warm a server.
    """
    import local_model as lm
    require(type(spec) is dict and set(spec)=={"engine","port","model","fingerprint","root"} and
            spec["engine"]=="Hermes llama.cpp" and type(spec["port"]) is int and spec["port"]==0,
            "verified managed Hermes runtime required")
    runtime=lm.installation(spec["root"])
    info=perm.HOME/".hermes/runtimes/llamacpp/server.json"
    before=hashlib.sha256(perm.read_file(info,16384)).hexdigest()
    port,key=lm.endpoint(spec["engine"],spec["port"])
    fingerprint=lm.selected(spec["engine"],spec["port"],spec["model"])
    port_after,key_after=lm.endpoint(spec["engine"],spec["port"])
    after=hashlib.sha256(perm.read_file(info,16384)).hexdigest()
    require(before==after and port==port_after and key==key_after and
            fingerprint==spec["fingerprint"],"managed model runtime changed")
    source=Path(runtime["src"]).resolve(strict=True)
    exe=Path(runtime["python"])
    require(exe.is_absolute() and exe.is_file() and source.is_dir(),"installed agent unavailable")
    src=source/"run_agent.py"
    require(src.is_file() and src.stat().st_size<=8*1024*1024,"installed agent source invalid")
    # Bind the currently verified installation and server receipt. This does
    # not assert a full code signature or replace the owner's trust decision.
    exe_stat=exe.stat()
    facts=[before,str(source),str(exe.resolve(strict=True)),exe_stat.st_dev,exe_stat.st_ino,
           exe_stat.st_size,exe_stat.st_mtime_ns,hashlib.sha256(src.read_bytes()).hexdigest(),fingerprint]
    identity=hashlib.sha256(json.dumps(facts,separators=(",",":")).encode()).hexdigest()
    require(isinstance(key,str) and bool(key) and len(key.encode())<=4096,"managed local credential unavailable")
    return RuntimeBinding(str(exe),str(source),spec["model"],port,fingerprint,identity,key)

def consume_config(root):
    """Consume the owner-only one-shot child configuration, without logging it."""
    root=Path(root).resolve(strict=True)
    path=root/CONFIG
    require(os.name=="posix" and root.stat().st_uid==os.getuid() and not root.stat().st_mode&0o077,
            "protected isolated POSIX root required")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        s=os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and s.st_nlink==1 and
                not s.st_mode&0o077 and 0<s.st_size<=8192,"protected child configuration required")
        with os.fdopen(os.dup(fd),"rb") as stream:data=stream.read(8193)
        now=path.lstat()
        require(len(data)==s.st_size and (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)==
                (now.st_dev,now.st_ino,now.st_size,now.st_mtime_ns),"child configuration changed")
        path.unlink()
        config=strict_json(data)
    finally:os.close(fd)
    require(type(config) is dict and set(config)=={"source","model","port","key"},"invalid child configuration")
    return config

def child_main():
    # Only the contained direct child invokes this entrypoint, no external listener.
    from standing_receiver import invoke_standing
    config=consume_config(Path.cwd())
    raw=sys.stdin.readline(16385)
    require(raw.endswith("\n"),"bounded initial frame required")
    result=invoke_standing(raw,source=config["source"],expected_model=config["model"],
                           expected_port=config["port"],local_key=config["key"])
    print(json.dumps(result,separators=(",",":")),flush=True)

def managed_runner(spec,*,bridge,owner_allows,exclusive_worker):
    """Construct a callable for BoundBridge.work_one, never dispatch a job here."""
    require(os.name=="posix" and exclusive_worker is True and callable(owner_allows) and
            callable(getattr(bridge,"allowed",None)),"verified existing POSIX worker required")
    require(type(spec) is dict,"exact owner-authorized runtime spec required")
    spec=dict(spec)
    def run(item,meta,at_boundary):
        def allowed():
            return bridge.allowed() is True and owner_allows(dict(meta),dict(spec)) is True
        require(allowed(),"owner authorization or worker lease unavailable")
        initial=managed_probe(spec)
        root=perm.private_dir(perm.STATE)
        with tempfile.TemporaryDirectory(prefix="standing-",dir=root) as work:
            work=perm.private_dir(Path(work))
            require(allowed(),"standing authorization expired before preparation")
            env=host.environment(work,work)
            env.update(HERMES_HOME=str(work/"hermes"),HERMES_DISABLE_PLUGINS="1",
                       HERMES_IGNORE_RULES="1",HERMES_SKIP_DOTENV="1",HERMES_SKIP_UPDATE_CHECK="1",
                       HERMES_QUIET="1",HF_HUB_OFFLINE="1",NO_PROXY="*",DO_NOT_TRACK="1",
                       OTEL_SDK_DISABLED="true")
            config=dict(source=initial.source,model=initial.model,port=initial.port,key=initial.key)
            perm.new_file(work/CONFIG,json.dumps(config,separators=(",",":")).encode())
            argv=[initial.python,"-IB","-c",
                  "import sys;sys.path.insert(0,sys.argv[1]);from standing_host import child_main;child_main()",
                  str(HERE)]
            runner=pipe_runner(argv,env,work,expected_model=initial.model,port=initial.port,keep_running=allowed)
            def verify():
                require(allowed() and managed_probe(spec)==initial,"standing authority or runtime changed")
            def checked_boundary(frame,send):
                verify()  # before durable burn
                def checked_send(payload):
                    verify()  # after burn, immediately before the exact permit
                    value=send(payload)
                    verify()  # scope/readback remains valid; otherwise hold ambiguous
                    return value
                return at_boundary(frame,checked_send)
            # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
            if callable(getattr(at_boundary,"confirm_cleanup",None)):
                checked_boundary.confirm_cleanup=at_boundary.confirm_cleanup
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
            return runner(item,meta,checked_boundary)
    return run
# TIMESTAMP END 2026-12-24T21:02:02-05:00 | REVISION R000152
