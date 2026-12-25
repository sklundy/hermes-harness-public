# TIMESTAMP START 2026-12-24T19:27:31-05:00 | REVISION R000134
"""Optional native POSIX compatibility fixture; no real model or external endpoint."""
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

HOST=Path(__file__).resolve().parents[1]
CORE=HOST.parent/"core"
sys.path[:0]=[str(CORE),str(HOST/"server"),str(HOST/"receiver")]
from hermes_bound_bridge import BoundBridge,make_proof,canon,pipe_runner,STANDING_TASKS
from broker import Refusal
from test_hermes_bound_bridge import group_signal_supported
import host
MODEL="fixture/local-standing"

class CountingBackend(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        self.server.calls+=1
        if self.path!="/v1/chat/completions":
            self.send_error(404);return
        raw=self.rfile.read(int(self.headers["Content-Length"]))
        body=json.loads(raw)
        self.server.scope_ok=(body.get("model")==MODEL and not body.get("tools") and not body.get("functions"))
        # TIMESTAMP START 2026-12-24T21:10:33-05:00 | REVISION R000153
        # Synthetic credential tests check the exact request header without
        # recording the header or exposing any real provider credential.
        if getattr(self.server,"fixture_key",None):
            self.server.scope_ok = self.server.scope_ok and self.headers.get("Authorization")=="Bearer "+self.server.fixture_key
        # TIMESTAMP END 2026-12-24T21:10:33-05:00 | REVISION R000153
        if not self.server.scope_ok:
            self.send_error(400);return
        if self.server.failure:
            self.send_error(503);return
        if body.get("stream"):
            def event(part,stop=None):
                message=dict(id="fixture",object="chat.completion.chunk",created=int(time.time()),model=MODEL,
                    choices=[dict(index=0,delta=part,finish_reason=stop)])
                return ("data: "+json.dumps(message)+"\n\n").encode()
            response=event({"role":"assistant","content":"One blossom."})+event({},"stop")+b"data: [DONE]\n\n"
            typ="text/event-stream"
        else:
            response=json.dumps(dict(id="fixture",object="chat.completion",created=int(time.time()),model=MODEL,
                choices=[dict(index=0,message=dict(role="assistant",content="One blossom."),finish_reason="stop")])).encode()
            typ="application/json"
        self.send_response(200);self.send_header("Content-Type",typ);self.send_header("Content-Length",str(len(response)));self.end_headers();self.wfile.write(response)

# This code is only invoked with a synthetic task and fixture model in this test.
# It is not a standalone adapter, does not receive a coordinator key, and is never installed.
# TIMESTAMP START 2026-12-24T20:53:22-05:00 | REVISION R000150
CHILD=r"""import json,sys
sys.path[:0]=[sys.argv[1],sys.argv[2]]
from standing_receiver import invoke_standing
raw=sys.stdin.readline(16385)
if not raw.endswith('\n'):raise ValueError('bounded frame required')
result=invoke_standing(raw,source=sys.argv[3],expected_model='fixture/local-standing',
                       expected_port=int(sys.argv[4]))
print(json.dumps(result),flush=True)
"""
# TIMESTAMP END 2026-12-24T20:53:22-05:00 | REVISION R000150

# TIMESTAMP START 2026-12-24T20:53:22-05:00 | REVISION R000150
class StandingPreflight(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.src=Path(self.tmp.name)
        (self.src/"run_agent.py").write_text("raise RuntimeError('fixture must not import upstream')",encoding="utf-8")
        self.item=dict(kind="summarize",task=STANDING_TASKS["summarize"],text="Synthetic.")
        self.meta=dict(dispatch="d"*64,payload_sha=hashlib.sha256(canon(self.item)).hexdigest(),epoch=1,expires=time.time()+100)
        self.raw=canon(dict(self.item,port=12345,standing=self.meta)).decode()
    def check(self,**kwargs):
        from standing_receiver import invoke_standing
        opts=dict(source=self.src,expected_model=MODEL,expected_port=12345);opts.update(kwargs)
        return invoke_standing(self.raw,**opts)
    def test_mismatched_target_before_import_or_permit(self):
        with self.assertRaisesRegex(ValueError,"endpoint does not match"):
            self.check(expected_port=12346)
    def test_invalid_expected_target_before_import_or_permit(self):
        for invalid in (True,0,65536,"12345"):
            with self.assertRaisesRegex(ValueError,"verified local endpoint"):
                self.check(expected_port=invalid)
    def test_partial_transport_before_import_or_permit(self):
        with self.assertRaisesRegex(ValueError,"complete trusted transport"):
            self.check(emit_ready=lambda _:None)
    def test_bad_payload_before_import_or_permit(self):
        self.raw=self.raw.replace("Synthetic.","Changed.")
        with self.assertRaisesRegex(ValueError,"payload mismatch"):
            self.check()
    def test_no_unisolated_runtime_before_import_or_permit(self):
        from unittest.mock import patch
        with patch.dict(os.environ,{"HERMES_DISABLE_PLUGINS":"0"}):
            with self.assertRaisesRegex(ValueError,"isolated local worker settings"):
                self.check()
# TIMESTAMP END 2026-12-24T20:53:22-05:00 | REVISION R000150

@unittest.skipUnless(os.name=="posix" and os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional installed official-agent POSIX permit fixture")
class BoundUpstream(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)/"isolated";self.home.mkdir(mode=0o700)
        self.server=HTTPServer(("127.0.0.1",0),CountingBackend)
        self.server.calls=0;self.server.failure=False;self.server.scope_ok=False
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.key=b"synthetic-only-proof-key-32bytes!";self.dispatch="d"*64;self.expires=time.time()+150
        self.item=dict(kind="summarize",task=STANDING_TASKS["summarize"],text="The flower blooms.")
        self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,
            allow_job=lambda f:f["dispatch"]==self.dispatch and f["epoch"]==1 and time.time()<f["expires"]<=self.expires)
        self.addCleanup(self.bridge.close)
        self.src=Path(os.environ["HLJ_TEST_HERMES_ROOT"]).resolve(strict=True)
        self.python=self.src/"venv/bin/python3"
        self.assertTrue(self.python.is_file())
        self.env=host.environment(self.home,self.home)
        self.env.update(HERMES_HOME=str(self.home/"hermes"),HERMES_DISABLE_PLUGINS="1",HERMES_IGNORE_RULES="1",HERMES_SKIP_DOTENV="1",
          HERMES_SKIP_UPDATE_CHECK="1",HERMES_QUIET="1",HF_HUB_OFFLINE="1",NO_PROXY="*",DO_NOT_TRACK="1",OTEL_SDK_DISABLED="true")
    def register(self):
        facts=dict(dispatch=self.dispatch,payload_sha=hashlib.sha256(canon(self.item)).hexdigest(),epoch=1,expires=self.expires,phase="register")
        return self.bridge.register(self.dispatch,self.item,1,self.expires,make_proof(self.key,facts,time.time()))
    def run_job(self,stop=False):
        runner=pipe_runner([str(self.python),"-IB","-c",CHILD,str(CORE),str(HOST/"receiver"),str(self.src),str(self.server.server_port)],
                           self.env,self.home,expected_model=MODEL,port=self.server.server_port,startup_timeout=45,inference_timeout=45,
                           keep_running=self.bridge.allowed)
        outcomes=[];thread=threading.Thread(target=lambda:outcomes.append(self.bridge.work_one(runner)));thread.start()
        seen=[];until=time.monotonic()+100
        while thread.is_alive() and time.monotonic()<until:
            facts=self.bridge.status(self.dispatch)["challenge"]
            if facts and facts["phase"] not in seen:
                seen.append(facts["phase"])
                if stop:self.bridge.cancel(self.dispatch)
                else:self.bridge.submit_proof(make_proof(self.key,facts,time.time()))
            thread.join(.03)
        thread.join(2);self.assertFalse(thread.is_alive(),"test worker did not settle")
        self.assertEqual(len(outcomes),1)
        return outcomes[0],seen,runner
    # TIMESTAMP START 2026-12-24T22:10:34-05:00 | REVISION R000163
    def assert_no_replay(self,runner):
        if self.bridge.cleanup_unverified():
            with self.assertRaises(Refusal):self.bridge.work_one(runner)
        else:self.assertIsNone(self.bridge.work_one(runner))
    # TIMESTAMP END 2026-12-24T22:10:34-05:00 | REVISION R000163
    def test_01_one_request_and_replay(self):
        success_proof_expected=sys.platform=='darwin' or group_signal_supported()
        self.register();out,seen,runner=self.run_job()
        self.assertEqual(seen,["first-inference","final-egress"]);self.assertEqual(self.server.calls,1);self.assertTrue(self.server.scope_ok)
        if success_proof_expected:
            self.assertEqual(out["state"],"REVIEW");self.assertEqual(self.bridge.read_result(self.dispatch)["text"],"One blossom.")
        else:
            self.assertEqual(out["state"],"HELD_AMBIGUOUS");self.assertIsNone(out["receipt"])
            print("Native process-group cleanup unavailable: actual single request verified, positive receipt held")
        self.assertNotEqual(self.register()["state"],"QUEUED");self.assert_no_replay(runner);self.assertEqual(self.server.calls,1)
    def test_02_backend_503_is_not_retried(self):
        self.server.failure=True;self.register();out,seen,runner=self.run_job()
        self.assertEqual(seen,["first-inference","final-egress"]);self.assertEqual(self.server.calls,1);self.assertTrue(self.server.scope_ok)
        self.assertEqual(out["state"],"HELD_AMBIGUOUS");self.assertIsNone(out["receipt"])
        self.assert_no_replay(runner);self.assertEqual(self.server.calls,1)
    def test_03_pre_egress_stop(self):
        self.register();out,seen,runner=self.run_job(stop=True)
        self.assertEqual(seen,["first-inference"]);self.assertEqual(self.server.calls,0)
        # TIMESTAMP START 2026-12-24T22:10:34-05:00 | REVISION R000163
        if self.bridge.cleanup_unverified():
            self.assertEqual(out["state"],"HELD_AMBIGUOUS")
            print("STOP before permit: zero requests, native cleanup unverified; held")
        else:self.assertEqual(out["state"],"HELD_CANCELLED")
        self.assertIsNone(out["receipt"]);self.assert_no_replay(runner)
        # TIMESTAMP END 2026-12-24T22:10:34-05:00 | REVISION R000163

# TIMESTAMP START 2026-12-24T21:10:33-05:00 | REVISION R000153
@unittest.skipUnless(os.name=="posix" and os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional pinned managed-host integration with synthetic endpoint")
class BoundManagedHost(BoundUpstream):
    """Real contained host/receiver/agent, injected synthetic runtime proof only."""
    def run_job(self,stop=False,drift=False):
        from unittest.mock import patch
        import standing_host as sh
        key="synthetic-fixture-key"
        self.server.fixture_key=key
        binding=sh.RuntimeBinding(str(self.python),str(self.src),MODEL,self.server.server_port,
                                  "a"*64,"b"*64,key)
        changed=sh.RuntimeBinding(binding.python,binding.source,binding.model,binding.port,
                                  binding.fingerprint,"c"*64,key)
        spec=dict(engine="Hermes llama.cpp",port=0,model=MODEL,fingerprint=binding.fingerprint,root=str(self.src))
        def allowed(meta,selected):
            return (meta["dispatch"]==self.dispatch and meta["epoch"]==1 and
                    selected==spec and time.time()<self.expires)
        probes=[]
        def probe(selected):
            self.assertEqual(selected,spec);probes.append(1)
            return changed if drift and len(probes)>=3 else binding
        outcomes=[];seen=[]
        state=self.home/"host-state";state.mkdir(mode=0o700)
        with patch.object(sh,"managed_probe",side_effect=probe),patch.object(sh.perm,"STATE",state):
            runner=sh.managed_runner(spec,bridge=self.bridge,owner_allows=allowed,exclusive_worker=True)
            thread=threading.Thread(target=lambda:outcomes.append(self.bridge.work_one(runner)))
            thread.start();until=time.monotonic()+100
            while thread.is_alive() and time.monotonic()<until:
                facts=self.bridge.status(self.dispatch)["challenge"]
                if facts and facts["phase"] not in seen:
                    seen.append(facts["phase"])
                    if stop:self.bridge.cancel(self.dispatch)
                    else:self.bridge.submit_proof(make_proof(self.key,facts,time.time()))
                thread.join(.03)
            thread.join(2)
            self.assertFalse(thread.is_alive(),"managed standing worker did not settle")
        self.assertEqual(len(outcomes),1)
        self.assertEqual(list(state.glob("standing-*")),[],"isolated child work not released")
        return outcomes[0],seen,runner
    def test_04_managed_identity_change_after_burn_zero_requests(self):
        self.register();out,seen,runner=self.run_job(drift=True)
        self.assertEqual(seen,["first-inference","final-egress"])
        self.assertEqual(out["state"],"HELD_AMBIGUOUS");self.assertIsNone(out["receipt"])
        self.assertEqual(self.server.calls,0);self.assert_no_replay(runner)
# TIMESTAMP END 2026-12-24T21:10:33-05:00 | REVISION R000153

if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T19:27:31-05:00 | REVISION R000134
