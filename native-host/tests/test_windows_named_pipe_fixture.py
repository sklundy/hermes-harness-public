# TIMESTAMP START 2026-12-24T19:53:51-05:00 | REVISION R000141
"""Native Windows process-bound local named-pipe fixture, not a dispatch adapter."""
import ctypes as C
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
# TIMESTAMP START 2026-12-24T20:21:06-05:00 | REVISION R000145
import hashlib
import threading
import time
# TIMESTAMP END 2026-12-24T20:21:06-05:00 | REVISION R000145

HOST=Path(__file__).resolve().parents[1];CORE=HOST.parent/"core"
sys.path[:0]=[str(CORE),str(HOST/"server")]
from windows_job import _Job,_supported
import permissions_local as perm

# No job payload, coordinator key, token, or user data is placed on disk.
# The child's one-byte synthetic effect needs the actual server PID and permit.
CHILD=r"""import ctypes as C,json,pathlib,sys
from ctypes import wintypes as W
root=pathlib.Path(sys.argv[1]); cfg=json.loads((root/'pipe.json').read_bytes())
k=C.WinDLL('kernel32',use_last_error=True)
def bind(n,a,r):
 f=getattr(k,n);f.argtypes=a;f.restype=r;return f
H=W.HANDLE;D=W.DWORD;B=W.BOOL;P=C.c_void_p
create=bind('CreateFileW',[W.LPCWSTR,D,D,P,D,D,H],H)
peer=bind('GetNamedPipeServerProcessId',[H,C.POINTER(D)],B)
read=bind('ReadFile',[H,P,D,C.POINTER(D),P],B)
close=bind('CloseHandle',[H],B)
h=create(cfg['pipe'],0xC0000000,0,None,3,0x00110000,None)
if h in (None,C.c_void_p(-1).value):raise OSError(C.get_last_error(),'open pipe')
try:
 pid=D()
 if not peer(h,C.byref(pid)) or pid.value!=cfg['server_pid']:raise SystemExit(17)
 b=C.create_string_buffer(1);n=D()
 if not read(h,b,1,C.byref(n),None) or n.value!=1 or b.raw!=b'P':raise SystemExit(18)
 with (root/'effect').open('xb') as f:f.write(b'one synthetic effect')
finally:close(h)
"""

# TIMESTAMP START 2026-12-24T20:21:06-05:00 | REVISION R000145
class PipeHarness:
    pipe_mode=0x00000008
    # The broker fixtures use message mode; ordinary one-byte fixtures retain byte mode.
# TIMESTAMP END 2026-12-24T20:21:06-05:00 | REVISION R000145
    # TIMESTAMP START 2026-12-24T21:16:26-05:00 | REVISION R000154
    def setUp(self):
        sys.path.insert(0,str(HOST/"receiver"))
        from windows_message_pipe import WindowsMessagePipe
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=perm.private_dir(Path(self.tmp.name)/"owner-only")
        self.transport=WindowsMessagePipe(mode=self.pipe_mode)
        self.addCleanup(self.transport.close)
        self.name=self.transport.name;self.f=self.transport.f;self.types=self.transport.types
    def make_pipe(self):return self.transport._make_pipe()
    def connect(self):return self.transport.connect()
    def require_child(self,job):return self.transport.require_child(job.process)
    def peer_pid(self):return self.transport.peer_pid()
    def permit(self):return self.transport.write_bytes(b"P")
    def spawn(self,server_pid=None,code=CHILD):
        perm.new_file(self.root/"pipe.json",json.dumps(
            {"pipe":self.name,"server_pid":os.getpid() if server_pid is None else server_pid}).encode())
        job=_Job(self.root,code);self.addCleanup(job.close);return job
    # TIMESTAMP END 2026-12-24T21:16:26-05:00 | REVISION R000154

# TIMESTAMP START 2026-12-24T20:21:06-05:00 | REVISION R000145
@unittest.skipUnless(_supported(),"Native Windows x64 fixture only")
class WindowsNamedPipeFixture(PipeHarness,unittest.TestCase):
# TIMESTAMP END 2026-12-24T20:21:06-05:00 | REVISION R000145
    def test_verified_mutual_process_identity(self):
        job=self.spawn();self.connect();self.require_child(job)
        self.assertFalse((self.root/"effect").exists());self.permit()
        job.await_empty(5);self.assertEqual(job.exit_code(),0)
        self.assertEqual((self.root/"effect").read_bytes(),b"one synthetic effect")

    def test_stop_before_permit(self):
        job=self.spawn();self.connect();self.require_child(job)
        job.close();self.assertTrue(job.closed)
        self.assertFalse((self.root/"effect").exists())

    def test_same_user_wrong_client_pid(self):
        job=self.spawn(code="import time; time.sleep(30)")
        impostor=self.f.CreateFile(self.name,0xC0000000,0,None,3,0x00110000,None)
        self.addCleanup(impostor.Close);self.connect()
        self.assertEqual(self.peer_pid(),os.getpid())
        with self.assertRaises(ValueError):self.require_child(job)
        job.close();self.assertFalse((self.root/"effect").exists())

    def test_wrong_server_pid_refusal(self):
        job=self.spawn(server_pid=0)
        job.await_empty(5);self.assertEqual(job.exit_code(),17)
        self.assertFalse((self.root/"effect").exists())

    def test_first_instance_only(self):
        with self.assertRaises(self.types.error):self.make_pipe()

# TIMESTAMP START 2026-12-24T20:21:06-05:00 | REVISION R000145
# Exact synthetic effect only. Real provider, general commands, credentials and
# persistent dispatch remain out of scope. The actual bound broker is exercised.
BOUND_CHILD=r"""import ctypes as C,json,pathlib,secrets,sys,time,os,hashlib
# TIMESTAMP START 2026-12-24T21:21:05-05:00 | REVISION R000155
root=pathlib.Path(sys.argv[1]); cfg=json.loads((root/'pipe.json').read_bytes())
sys.path.insert(0,cfg['receiver'])
from windows_message_client import WindowsMessageClient
client=WindowsMessageClient(cfg['pipe'],cfg['server_pid'])
send=client.send
recv_raw=client.recv_raw
recv=client.recv
try:
 # TIMESTAMP END 2026-12-24T21:21:05-05:00 | REVISION R000155
 meta=cfg['meta'];nonce=secrets.token_hex(32)
 official=cfg.get('official')
 if official:
  # TIMESTAMP START 2026-12-24T20:53:22-05:00 | REVISION R000150
  os.environ.update(HOME=str(root),USERPROFILE=str(root),HERMES_HOME=str(root/'hermes'),
      HERMES_DISABLE_PLUGINS='1',HERMES_IGNORE_RULES='1',HERMES_SKIP_DOTENV='1',
      HERMES_SKIP_UPDATE_CHECK='1',HERMES_QUIET='1',HF_HUB_OFFLINE='1',
      NO_PROXY='*',DO_NOT_TRACK='1',OTEL_SDK_DISABLED='true')
  sys.path[:0]=[official['receiver'],official['core']]
  from standing_receiver import invoke_standing
  from backend_contract import STANDING_TASKS
  fixed=dict(kind='summarize',task=STANDING_TASKS['summarize'],text='The flower blooms.')
  raw=json.dumps(dict(fixed,port=official['port'],standing=meta),ensure_ascii=False,sort_keys=True,separators=(',',':'))
  ready_frames=[]
  def emit(frame):ready_frames.append(frame);send(frame)
  def read_permit(_):return recv_raw()
  result=invoke_standing(raw,source=official['src'],expected_model=official['model'],
                         expected_port=official['port'],read_permit=read_permit,emit_ready=emit)
  send(dict(dispatch=meta['dispatch'],payload_sha=meta['payload_sha'],epoch=meta['epoch'],
            nonce=ready_frames[0]['nonce'],status='done',**result))
  raise SystemExit(0)
  # TIMESTAMP END 2026-12-24T20:53:22-05:00 | REVISION R000150
 ready=dict(dispatch=meta['dispatch'],payload_sha=meta['payload_sha'],epoch=meta['epoch'],
            nonce=nonce,deadline=min(meta['expires'],time.time()+45),standing_ready=True)
 if cfg['variant']=='wrong-epoch':ready['epoch']+=1
 send(ready)
 permit={k:v for k,v in ready.items() if k!='standing_ready'};permit['permit']='invoke'
 if recv()!=permit or time.time()>=ready['deadline']:raise SystemExit(18)
 (root/'permit-received').write_bytes(b'exact synthetic permit')
 if cfg['variant']=='mid-stop':time.sleep(20)
 with (root/'effect').open('xb') as f:f.write(b'one synthetic effect')
 result=dict(model='fixture/windows',tools=0,text='One blossom.')
 send(dict(dispatch=meta['dispatch'],payload_sha=meta['payload_sha'],epoch=meta['epoch'],
           nonce=nonce,status='done',**result))
 if cfg['variant']=='trailing':send(dict(extra=True))
# TIMESTAMP START 2026-12-24T21:21:05-05:00 | REVISION R000155
finally:client.close()
# TIMESTAMP END 2026-12-24T21:21:05-05:00 | REVISION R000155
"""

@unittest.skipUnless(_supported(),"Native Windows x64 bound broker fixture only")
class WindowsBoundPipeFixture(PipeHarness,unittest.TestCase):
    pipe_mode=0x0000000E # TYPE_MESSAGE | READMODE_MESSAGE | REJECT_REMOTE_CLIENTS
    def setUp(self):
        super().setUp()
        from hermes_bound_bridge import BoundBridge,make_proof,canon,STANDING_TASKS
        self.canon=canon;self.make_proof=make_proof
        self.key=b"synthetic-only-proof-key-32bytes!"
        self.dispatch="d"*64;self.expires=time.time()+120
        self.item=dict(kind="summarize",task=STANDING_TASKS["summarize"],text="The flower blooms.")
        self.bridge=BoundBridge(self.root/"queue.sqlite",self.key,exclusive_worker=True,
            allow_job=lambda f:f["dispatch"]==self.dispatch and f["epoch"]==1 and time.time()<f["expires"]<=self.expires)
        self.addCleanup(self.bridge.close)
    def register(self):
        facts=dict(dispatch=self.dispatch,payload_sha=hashlib.sha256(self.canon(self.item)).hexdigest(),
                   epoch=1,expires=self.expires,phase="register")
        return self.bridge.register(self.dispatch,self.item,1,self.expires,self.make_proof(self.key,facts,time.time()))
    # TIMESTAMP START 2026-12-24T21:16:26-05:00 | REVISION R000154
    def message(self,keep=lambda:True,timeout=5):return self.transport.read_message(keep,timeout)
    def write_message(self,value,keep):return self.transport.write_message(value,keep)
    def end_of_stream(self):return self.transport.end_of_stream()
    # TIMESTAMP END 2026-12-24T21:16:26-05:00 | REVISION R000154
    # TIMESTAMP START 2026-12-24T20:25:39-05:00 | REVISION R000147
    def run_job(self,variant="positive",stop=False,official=None):
        self.register();results=[];errors=[];proofs=[]
        timeout=45 if official else 5
        model=official["model"] if official else "fixture/windows"
        # TIMESTAMP END 2026-12-24T20:25:39-05:00 | REVISION R000147
        def runner(item,meta,boundary):
            self.assertEqual(item,self.item)
            # TIMESTAMP START 2026-12-24T20:25:39-05:00 | REVISION R000147
            # TIMESTAMP START 2026-12-24T21:21:05-05:00 | REVISION R000155
            server_pid=os.getpid()+1 if variant=="wrong-server" else os.getpid()
            perm.new_file(self.root/"pipe.json",self.canon(dict(pipe=self.name,server_pid=server_pid,
                receiver=str(HOST/"receiver"),meta=meta,variant=variant,official=official)))
            # TIMESTAMP END 2026-12-24T21:21:05-05:00 | REVISION R000155
            # TIMESTAMP END 2026-12-24T20:25:39-05:00 | REVISION R000147
            # TIMESTAMP START 2026-12-24T20:31:57-05:00 | REVISION R000148
            # The child adds the pinned venv dependencies only after its socket
            # fence is active. Do not launch the Windows venv redirector.
            job=_Job(self.root,BOUND_CHILD)
            stage="connect"
            try:
                self.connect()
                stage="peer-identity"
                self.require_child(job)
                stage="ready"
                frame=self.message(self.bridge.allowed,timeout=timeout)
                stage="permit-and-result"
            # TIMESTAMP END 2026-12-24T20:31:57-05:00 | REVISION R000148
                def send(_):
                    if variant=="pre-send-failure":raise OSError("synthetic post-burn pre-send failure")
                    permit={k:v for k,v in frame.items() if k!="standing_ready"};permit["permit"]="invoke"
                    self.write_message(permit,self.bridge.allowed)
                    result=self.message(self.bridge.allowed,timeout=timeout)
                    expected=dict(dispatch=meta["dispatch"],payload_sha=meta["payload_sha"],epoch=meta["epoch"],
                                  nonce=frame["nonce"],status="done",model=model,tools=0,text="One blossom.")
                    if result!=expected:raise ValueError("result identity mismatch")
                    job.await_empty(5)
                    if job.exit_code()!=0:raise ValueError("child exit not verified")
                    self.end_of_stream()
                    return self.canon({k:result[k] for k in ("model","tools","text")})
                return boundary(frame,send)
            # TIMESTAMP START 2026-12-24T20:31:57-05:00 | REVISION R000148
            except BaseException as exc:
                if official:
                    # Synthetic fixture diagnostic only, no payloads, credentials,
                    # exception text, or runtime paths in the receipt.
                    print(f"Official fixture boundary: {stage}/{type(exc).__name__}",flush=True)
                raise
            # TIMESTAMP END 2026-12-24T20:31:57-05:00 | REVISION R000148
            # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
            finally:
                job.close()
                boundary.confirm_cleanup()
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
        def worker():
            try:results.append(self.bridge.work_one(runner))
            except BaseException as exc:errors.append(exc)
        thread=threading.Thread(target=worker);thread.start();end=time.monotonic()+(110 if official else 25);cancelled=False
        while thread.is_alive() and time.monotonic()<end:
            facts=self.bridge.status(self.dispatch)["challenge"]
            if facts and facts["phase"] not in proofs:
                proofs.append(facts["phase"])
                if stop:self.bridge.cancel(self.dispatch);cancelled=True
                else:self.bridge.submit_proof(self.make_proof(self.key,facts,time.time()))
            if variant=="mid-stop" and not cancelled and (self.root/"permit-received").exists():
                self.bridge.cancel(self.dispatch);cancelled=True
            thread.join(.02)
        self.assertFalse(thread.is_alive(),"bound native worker did not settle")
        self.assertEqual(errors,[]);self.assertEqual(len(results),1)
        return results[0],proofs,runner
    def test_bound_positive_and_replay(self):
        out,proofs,runner=self.run_job()
        self.assertEqual(proofs,["first-inference","final-egress"])
        self.assertEqual(out["state"],"REVIEW")
        self.assertEqual(self.bridge.read_result(self.dispatch)["text"],"One blossom.")
        self.assertEqual((self.root/"effect").read_bytes(),b"one synthetic effect")
        self.assertNotEqual(self.register()["state"],"QUEUED");self.assertIsNone(self.bridge.work_one(runner))
    def test_bound_pre_burn_stop(self):
        out,proofs,runner=self.run_job(stop=True)
        self.assertEqual(proofs,["first-inference"]);self.assertEqual(out["state"],"HELD_CANCELLED")
        self.assertFalse((self.root/"permit-received").exists());self.assertFalse((self.root/"effect").exists())
        self.assertIsNone(self.bridge.work_one(runner))
    def test_bound_wrong_epoch_no_effect(self):
        out,proofs,runner=self.run_job("wrong-epoch")
        self.assertEqual(proofs,[]);self.assertNotEqual(out["state"],"REVIEW")
        self.assertFalse((self.root/"effect").exists());self.assertIsNone(self.bridge.work_one(runner))
    # TIMESTAMP START 2026-12-24T21:21:05-05:00 | REVISION R000155
    def test_bound_wrong_parent_no_effect(self):
        out,proofs,runner=self.run_job("wrong-server")
        self.assertEqual(proofs,[]);self.assertNotEqual(out["state"],"REVIEW")
        self.assertFalse((self.root/"effect").exists());self.assertIsNone(self.bridge.work_one(runner))
    # TIMESTAMP END 2026-12-24T21:21:05-05:00 | REVISION R000155
    def test_bound_after_burn_pre_send_failure_no_retry(self):
        out,proofs,runner=self.run_job("pre-send-failure")
        self.assertEqual(proofs,["first-inference","final-egress"]);self.assertEqual(out["state"],"HELD_AMBIGUOUS")
        self.assertFalse((self.root/"effect").exists());self.assertIsNone(self.bridge.work_one(runner))
    def test_bound_trailing_message_held(self):
        out,proofs,runner=self.run_job("trailing")
        self.assertEqual(proofs,["first-inference","final-egress"]);self.assertEqual(out["state"],"HELD_AMBIGUOUS")
        self.assertTrue((self.root/"effect").exists());self.assertIsNone(self.bridge.work_one(runner))
    def test_bound_midflight_stop_held(self):
        out,proofs,runner=self.run_job("mid-stop")
        self.assertEqual(proofs,["first-inference","final-egress"]);self.assertEqual(out["state"],"HELD_AMBIGUOUS")
        self.assertTrue((self.root/"permit-received").exists());self.assertFalse((self.root/"effect").exists())
        self.assertIsNone(self.bridge.work_one(runner))
# TIMESTAMP END 2026-12-24T20:21:06-05:00 | REVISION R000145

# TIMESTAMP START 2026-12-24T20:25:39-05:00 | REVISION R000147
    def official_backend(self,failure=False):
        from http.server import HTTPServer
        from test_bound_upstream import CountingBackend,MODEL
        src=Path(os.environ["HLJ_TEST_HERMES_ROOT"]).resolve(strict=True)
        self.assertTrue((src/"venv"/"Scripts"/"python.exe").is_file())
        # TIMESTAMP START 2026-12-24T20:31:57-05:00 | REVISION R000148
        self.assertEqual(Path(sys.executable).resolve(),Path(sys._base_executable).resolve(),
                         "official compatibility driver must be the base interpreter")
        # TIMESTAMP END 2026-12-24T20:31:57-05:00 | REVISION R000148
        server=HTTPServer(("127.0.0.1",0),CountingBackend)
        server.calls=0;server.failure=failure;server.scope_ok=False
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        return server,dict(src=str(src),receiver=str(HOST/"receiver"),core=str(CORE),
                           model=MODEL,port=server.server_port)
    # TIMESTAMP START 2026-12-24T21:26:31-05:00 | REVISION R000156
    # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
    def test_managed_constructor_uncertainty_does_not_confirm_cleanup(self):
        from unittest.mock import patch
        import windows_standing_host as wh
        from standing_host import RuntimeBinding
        self.register()
        binding=RuntimeBinding("fixture-python","fixture-source","fixture/windows",12345,"a"*64,"b"*64,"synthetic-key")
        selected=dict(engine="Hermes llama.cpp",port=0,model=binding.model,
                      fingerprint=binding.fingerprint,root="fixture")
        with patch.object(wh,"managed_probe",return_value=binding),patch.object(wh,"base_identity",return_value=("fixture",)),patch.object(wh.perm,"STATE",self.root),patch.object(wh,"_Job",side_effect=RuntimeError("fixture uncertain constructor")):
            runner=wh.managed_windows_runner(selected,bridge=self.bridge,owner_allows=lambda *_:True,
                                           exclusive_worker=True)
            r=self.bridge.work_one(runner)
        self.assertEqual(r["state"],"HELD_AMBIGUOUS")
        self.assertTrue(self.bridge.cleanup_unverified())
        self.assertIsNone(r["receipt"])
        self.assertFalse(list(self.root.glob("standing-win-*")))
    # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
    def run_managed(self,stop=False,drift=False,failure=False):
        from unittest.mock import patch
        import windows_standing_host as wh
        from standing_host import RuntimeBinding
        server,config=self.official_backend(failure)
        key="synthetic-fixture-key";server.fixture_key=key
        src=Path(config["src"])
        binding=RuntimeBinding(str(src/"venv/Scripts/python.exe"),str(src),config["model"],
            config["port"],"a"*64,"b"*64,key)
        changed=RuntimeBinding(binding.python,binding.source,binding.model,binding.port,
            binding.fingerprint,"c"*64,key)
        selected=dict(engine="Hermes llama.cpp",port=0,model=binding.model,
            fingerprint=binding.fingerprint,root=str(src))
        self.register();out=[];errors=[];seen=[];probes=[]
        def probe(spec):
            self.assertEqual(spec,selected);probes.append(1)
            return changed if drift and len(probes)>=4 else binding
        def owner(meta,spec):
            return meta["dispatch"]==self.dispatch and meta["epoch"]==1 and spec==selected
        with patch.object(wh,"managed_probe",side_effect=probe),patch.object(wh.perm,"STATE",self.root):
            runner=wh.managed_windows_runner(selected,bridge=self.bridge,owner_allows=owner,
                exclusive_worker=True,startup_timeout=45,inference_timeout=45)
            def worker():
                try:out.append(self.bridge.work_one(runner))
                except BaseException as exc:errors.append(exc)
            thread=threading.Thread(target=worker);thread.start();end=time.monotonic()+110
            while thread.is_alive() and time.monotonic()<end:
                facts=self.bridge.status(self.dispatch)["challenge"]
                if facts and facts["phase"] not in seen:
                    seen.append(facts["phase"])
                    if stop:self.bridge.cancel(self.dispatch)
                    else:self.bridge.submit_proof(self.make_proof(self.key,facts,time.time()))
                thread.join(.02)
            self.assertFalse(thread.is_alive());self.assertEqual(errors,[]);self.assertEqual(len(out),1)
            self.assertIsNone(self.bridge.work_one(runner))
        self.assertFalse(list(self.root.glob("standing-win-*")))
        return out[0],seen,server

    @unittest.skipUnless(os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional pinned managed Windows Agent")
    def test_managed_windows_once(self):
        out,seen,server=self.run_managed()
        self.assertEqual(seen,["first-inference","final-egress"]);self.assertEqual(server.calls,1)
        self.assertTrue(server.scope_ok);self.assertEqual(out["state"],"REVIEW")
        self.assertEqual(self.bridge.read_result(self.dispatch)["text"],"One blossom.")
        self.assertNotEqual(self.register()["state"],"QUEUED");self.assertEqual(server.calls,1)

    @unittest.skipUnless(os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional pinned managed Windows Agent")
    def test_managed_windows_stop(self):
        out,seen,server=self.run_managed(stop=True)
        self.assertEqual(seen,["first-inference"]);self.assertEqual(server.calls,0)
        self.assertEqual(out["state"],"HELD_CANCELLED")

    @unittest.skipUnless(os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional pinned managed Windows Agent")
    def test_managed_windows_drift_zero_calls(self):
        out,seen,server=self.run_managed(drift=True)
        self.assertEqual(seen,["first-inference","final-egress"]);self.assertEqual(server.calls,0)
        self.assertEqual(out["state"],"HELD_AMBIGUOUS")

    @unittest.skipUnless(os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional pinned managed Windows Agent")
    def test_managed_windows_503(self):
        out,seen,server=self.run_managed(failure=True)
        self.assertEqual(seen,["first-inference","final-egress"]);self.assertEqual(server.calls,1)
        self.assertTrue(server.scope_ok);self.assertEqual(out["state"],"HELD_AMBIGUOUS")
    # TIMESTAMP END 2026-12-24T21:26:31-05:00 | REVISION R000156
    @unittest.skipUnless(os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional pinned official Windows Agent")
    def test_official_one_permit_replay(self):
        server,config=self.official_backend()
        out,proofs,runner=self.run_job(official=config)
        self.assertEqual(proofs,["first-inference","final-egress"])
        self.assertEqual(server.calls,1);self.assertTrue(server.scope_ok)
        self.assertEqual(out["state"],"REVIEW")
        self.assertEqual(self.bridge.read_result(self.dispatch)["text"],"One blossom.")
        self.assertNotEqual(self.register()["state"],"QUEUED")
        self.assertIsNone(self.bridge.work_one(runner));self.assertEqual(server.calls,1)
    @unittest.skipUnless(os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional pinned official Windows Agent")
    def test_official_pre_permit_stop_zero_requests(self):
        server,config=self.official_backend()
        out,proofs,runner=self.run_job(stop=True,official=config)
        self.assertEqual(proofs,["first-inference"]);self.assertEqual(server.calls,0)
        self.assertEqual(out["state"],"HELD_CANCELLED");self.assertIsNone(self.bridge.work_one(runner))
    @unittest.skipUnless(os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional pinned official Windows Agent")
    def test_official_503_no_retry(self):
        server,config=self.official_backend(failure=True)
        out,proofs,runner=self.run_job(official=config)
        self.assertEqual(proofs,["first-inference","final-egress"])
        self.assertEqual(server.calls,1);self.assertTrue(server.scope_ok)
        self.assertEqual(out["state"],"HELD_AMBIGUOUS");self.assertIsNone(self.bridge.work_one(runner))
        self.assertEqual(server.calls,1)
# TIMESTAMP END 2026-12-24T20:25:39-05:00 | REVISION R000147

if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T19:53:51-05:00 | REVISION R000141
