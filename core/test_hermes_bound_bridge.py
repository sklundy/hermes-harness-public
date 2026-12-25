# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
import os
# TIMESTAMP START 2026-12-24T14:22:06-05:00 | REVISION R000078
import hashlib,json,sys,tempfile,threading,time,unittest,subprocess,signal
from pathlib import Path
from broker import Refusal
# TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
from hermes_bound_bridge import BoundBridge,make_proof,canon,pipe_runner,STANDING_TASKS,NativeCleanupUncertain
# TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
def group_signal_supported():
    # Probe exactly the exited-but-unreaped PID state, never an arbitrary PID.
    proc=subprocess.Popen([sys.executable,"-c","pass"],start_new_session=True)
    try:
        os.waitid(os.P_PID,proc.pid,os.WEXITED|os.WNOWAIT)
        try:os.killpg(proc.pid,signal.SIGTERM);return True
        except ProcessLookupError:return True
        except PermissionError:return False
    finally:proc.wait(timeout=3)
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.key=b"a"*32;self.d="d"*64;self.exp=time.time()+120
        # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
        self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,allow_job=lambda facts: facts["dispatch"]==self.d and facts["epoch"]==1 and time.time()<facts["expires"]<=self.exp)
        # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
        self.item={"kind":"summarize","task":STANDING_TASKS["summarize"],"text":"The flower blooms."}
    def tearDown(self):self.bridge.close();self.tmp.cleanup()
    def proof(self):
        return make_proof(self.key,{"dispatch":self.d,"payload_sha":hashlib.sha256(canon(self.item)).hexdigest(),"epoch":1,"expires":self.exp,"phase":"register"},time.time())
    def register(self):return self.bridge.register(self.d,self.item,1,self.exp,self.proof())
    # TIMESTAMP START 2026-12-24T15:10:47-05:00 | REVISION R000087
    def test_cancel_during_warmup_has_truthful_terminal_state(self):
        self.register();running=threading.Event();stopped=threading.Event();out=[]
        def runner(*_):
            # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
            running.set();self.assertTrue(stopped.wait(5));_[2].confirm_cleanup()
            raise RuntimeError("fixture child terminated")
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
        t=threading.Thread(target=lambda:out.append(self.bridge.work_one(runner)));t.start()
        self.assertTrue(running.wait(2));self.bridge.cancel(self.d);stopped.set();t.join(5)
        self.assertEqual(out[0]["state"],"HELD_CANCELLED");self.assertIsNone(out[0]["receipt"])
    def test_cancel_after_burn_preserves_ambiguity(self):
        self.register();running=threading.Event();stopped=threading.Event();out=[]
        def runner(*_):
            self.bridge.gate.db.execute("UPDATE bound_jobs SET state='BURNED' WHERE dispatch=?",(self.d,))
            running.set();self.assertTrue(stopped.wait(5));_[2].confirm_cleanup()
            raise RuntimeError("fixture effect unknown")
        t=threading.Thread(target=lambda:out.append(self.bridge.work_one(runner)));t.start()
        self.assertTrue(running.wait(2));self.bridge.cancel(self.d);stopped.set();t.join(5)
        self.assertEqual(out[0]["state"],"HELD_AMBIGUOUS")
    def test_signed_proof_still_expires_in_ten_seconds(self):
        p=self.proof();facts=p["facts"]
        self.assertTrue(self.bridge.valid(facts,p))
        old=make_proof(self.key,facts,time.time()-11)
        self.assertFalse(self.bridge.valid(facts,old))
    # TIMESTAMP END 2026-12-24T15:10:47-05:00 | REVISION R000087
    # TIMESTAMP START 2026-12-24T19:30:44-05:00 | REVISION R000135
    def test_cancel_during_first_proof_wait_does_not_issue_permit(self):
        self.register();sent=[];out=[]
        def runner(item,meta,boundary):
            frame={k:meta[k] for k in ("dispatch","payload_sha","epoch")}
            frame.update(nonce="c"*64,deadline=time.time()+30,standing_ready=True)
            def send(data):sent.append(data);raise AssertionError("STOP must not issue a permit")
            # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
            try:return boundary(frame,send)
            finally:boundary.confirm_cleanup()
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
        thread=threading.Thread(target=lambda:out.append(self.bridge.work_one(runner)));thread.start()
        until=time.monotonic()+5
        while time.monotonic()<until and not self.bridge.status(self.d)["challenge"]:thread.join(.02)
        self.assertEqual(self.bridge.status(self.d)["challenge"]["phase"],"first-inference")
        self.bridge.cancel(self.d);thread.join(3)
        self.assertFalse(thread.is_alive());self.assertEqual(sent,[])
        self.assertEqual(out[0]["state"],"HELD_CANCELLED");self.assertIsNone(out[0]["receipt"])
        self.assertIsNone(self.bridge.work_one(runner))
    # TIMESTAMP END 2026-12-24T19:30:44-05:00 | REVISION R000135
    def test_wrong_mac_no_job(self):
        p=self.proof();p["mac"]="0"*64
        with self.assertRaises(Refusal):self.bridge.register(self.d,self.item,1,self.exp,p)
    @unittest.skipUnless(os.name=="posix","native POSIX pipe fixture")
    def test_synthetic_child_real_pipe_two_proofs(self):
        # The actual test process may run in a sandbox that denies process
        # group signals. Independently probe only this disposable child.
        success_proof_expected=sys.platform=='darwin' or group_signal_supported()
        self.register()
        child=("import json,sys; from backend_contract import standing_frame,standing_barrier;"
               "sys.stderr.write('x'*262144);sys.stderr.flush();"
               "job,meta=standing_frame(sys.stdin.readline()); standing_barrier(meta);"
               "print(json.dumps({'model':'fixture-local','tools':0,'text':'One blossom.'}),flush=True)")
        runner=pipe_runner([sys.executable,"-c",child],None,None,expected_model="fixture-local",startup_timeout=10,inference_timeout=10)
        outcomes=[];thread=threading.Thread(target=lambda:outcomes.append(self.bridge.work_one(runner)));thread.start()
        seen=[]
        until=time.monotonic()+12
        while thread.is_alive() and time.monotonic()<until:
            facts=self.bridge.status(self.d)["challenge"]
            if facts and facts["phase"] not in seen:
                bad=make_proof(b"x"*32,facts,time.time())
                with self.assertRaises(Refusal):self.bridge.submit_proof(bad)
                self.bridge.submit_proof(make_proof(self.key,facts,time.time()));seen.append(facts["phase"])
            thread.join(.03)
        thread.join(2)
        self.assertEqual(seen,["first-inference","final-egress"])
        if success_proof_expected:
            self.assertEqual(outcomes[0]["state"],"REVIEW");self.assertEqual(self.bridge.read_result(self.d)["text"],"One blossom.")
        else:
            self.assertEqual(outcomes[0]["state"],"HELD_AMBIGUOUS");self.assertIsNone(outcomes[0]["receipt"])
            print("Native group cleanup unavailable; positive receipt held as required")
        # TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
        if success_proof_expected:self.assertIsNone(self.bridge.work_one(runner))
        else:
            self.assertTrue(self.bridge.gate.cleanup_unverified())
            with self.assertRaises(Refusal):self.bridge.work_one(runner)
        # TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
    def test_no_child_ready_no_inference(self):
        self.register()
        # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
        def runner(item,meta,boundary):
            boundary.confirm_cleanup() # synthetic fixture did not spawn
            raise RuntimeError("synthetic cold startup failure")
        # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
        r=self.bridge.work_one(runner)
        self.assertEqual(r["state"],"HELD_AMBIGUOUS")
        self.assertIsNone(self.bridge.work_one(runner))

    @unittest.skipUnless(os.name=="posix","native POSIX pipe fixture")
    def test_partial_ready_frame_watchdog(self):
        self.register()
        child="import sys,time; sys.stdout.write('{');sys.stdout.flush();time.sleep(1)"
        runner=pipe_runner([sys.executable,"-c",child],None,None,expected_model="fixture-local",startup_timeout=.25)
        start=time.monotonic();r=self.bridge.work_one(runner)
        self.assertLess(time.monotonic()-start,4);self.assertEqual(r["state"],"HELD_AMBIGUOUS")
    # TIMESTAMP START 2026-12-24T16:29:36-05:00 | REVISION R000103
    @unittest.skipUnless(os.name=="posix","native POSIX pipe fixture")
    def test_oversized_result_stops_before_child_finishes(self):
        self.register()
        child=("import json,sys,time; from backend_contract import standing_frame,standing_barrier;"
               "job,meta=standing_frame(sys.stdin.readline()); standing_barrier(meta);"
               "sys.stdout.write('x'*1000000);sys.stdout.flush();time.sleep(1)")
        runner=pipe_runner([sys.executable,"-c",child],None,None,expected_model="fixture-local",startup_timeout=5,inference_timeout=15)
        outcomes=[];start=time.monotonic();thread=threading.Thread(target=lambda:outcomes.append(self.bridge.work_one(runner)));thread.start()
        seen=[]
        while thread.is_alive() and time.monotonic()-start<8:
            facts=self.bridge.status(self.d)["challenge"]
            if facts and facts["phase"] not in seen:
                self.bridge.submit_proof(make_proof(self.key,facts,time.time()));seen.append(facts["phase"])
            thread.join(.02)
        thread.join(2);self.assertFalse(thread.is_alive())
        self.assertLess(time.monotonic()-start,10);self.assertEqual(outcomes[0]["state"],"HELD_AMBIGUOUS")
        self.assertIsNone(outcomes[0]["receipt"])
    @unittest.skipUnless(os.name=="posix","native POSIX pipe fixture")
    def test_duplicate_ready_json_refused_before_proof(self):
        self.register();child="import sys;sys.stdin.readline();print('{\"nonce\":1,\"nonce\":2}',flush=True)"
        runner=pipe_runner([sys.executable,"-c",child],None,None,expected_model="fixture-local",startup_timeout=2)
        r=self.bridge.work_one(runner);self.assertEqual(r["state"],"HELD_AMBIGUOUS");self.assertIsNone(r["receipt"])
    @unittest.skipUnless(os.name=="posix","native POSIX process-tree fixture")
    def test_exited_leader_descendant_is_fenced(self):
        if not group_signal_supported():self.skipTest("native group cleanup permission unavailable")
        self.register();marker=Path(self.tmp.name)/"late-effect"
        # A finite grandchild inherits stdout, sleeps, then writes only inside
        # this test's temp directory if it was not fenced. No real worker.
        tail="import time,pathlib,sys;time.sleep(1.2);pathlib.Path(sys.argv[1]).write_text('late')"
        child="import subprocess,sys;sys.stdin.readline();subprocess.Popen([sys.executable,'-c',"+repr(tail)+","+repr(str(marker))+"]);sys.exit(0)"
        runner=pipe_runner([sys.executable,"-c",child],None,None,expected_model="fixture-local",startup_timeout=.35)
        start=time.monotonic();r=self.bridge.work_one(runner)
        self.assertEqual(r["state"],"HELD_AMBIGUOUS")
        self.assertLess(time.monotonic()-start,2)
        time.sleep(1.3);self.assertFalse(marker.exists(),"orphan produced a late effect")
    # TIMESTAMP END 2026-12-24T16:29:36-05:00 | REVISION R000103
    # TIMESTAMP START 2026-12-24T14:30:02-05:00 | REVISION R000080
    def test_legacy_signed_result_without_cleanup_is_held(self):
        self.register();job=self.bridge.gate.row(self.d);raw=canon({"model":"fixture","tools":0,"text":"saved result"})
        sha=hashlib.sha256(raw).hexdigest();proof=make_proof(self.key,self.bridge.result_facts(job,sha),time.time())
        self.bridge.gate.db.execute("UPDATE bound_jobs SET state='BURNED' WHERE dispatch=?",(self.d,))
        self.bridge.gate.db.execute("UPDATE bound_payloads SET result=?,result_proof=? WHERE dispatch=?",(raw,json.dumps(proof),self.d))
        # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
        self.bridge.close();self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,allow_job=lambda facts: facts["dispatch"]==self.d and facts["epoch"]==1 and time.time()<facts["expires"]<=self.exp)
        # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
        self.assertEqual(self.bridge.status(self.d)["state"],"FAILED_AMBIGUOUS_RESTART")
        self.assertTrue(self.bridge.cleanup_unverified())
        with self.assertRaises(Refusal):self.bridge.read_result(self.d)
        with self.assertRaises(Refusal):self.bridge.work_one(lambda *_:self.fail("must not regenerate"))
    # TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
    def test_unproved_cleanup_overrides_prepermit_cancel_and_is_durable(self):
        self.register()
        def runner(*_):
            self.bridge.cancel(self.d)
            self.bridge.gate.hold(self.d,"HELD_CANCELLED")
            raise NativeCleanupUncertain("fixture cleanup not proved")
        r=self.bridge.work_one(runner)
        self.assertEqual(r["state"],"HELD_AMBIGUOUS");self.assertIsNone(r["receipt"])
        self.assertTrue(self.bridge.gate.cleanup_unverified())
        self.assertEqual(self.register()["state"],"HELD_AMBIGUOUS")
        self.bridge.close()
        self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,allow_job=lambda _:True)
        self.assertTrue(self.bridge.gate.cleanup_unverified())
        other="a"*64
        proof=make_proof(self.key,{"dispatch":other,"payload_sha":hashlib.sha256(canon(self.item)).hexdigest(),
            "epoch":1,"expires":self.exp,"phase":"register"},time.time())
        with self.assertRaises(Refusal):self.bridge.register(other,self.item,1,self.exp,proof)
        with self.assertRaises(Refusal):self.bridge.work_one(lambda *_:self.fail("must not re-dispatch"))

    def test_signed_result_cannot_override_cleanup_hold_after_restart(self):
        self.register();job=self.bridge.gate.row(self.d);raw=canon({"model":"fixture","tools":0,"text":"saved result"})
        sha=hashlib.sha256(raw).hexdigest();proof=make_proof(self.key,self.bridge.result_facts(job,sha),time.time())
        self.bridge.gate.db.execute("UPDATE bound_jobs SET state='REVIEW',receipt=? WHERE dispatch=?",(sha,self.d))
        self.bridge.gate.db.execute("UPDATE bound_payloads SET result=?,result_proof=? WHERE dispatch=?",(raw,json.dumps(proof),self.d))
        self.bridge.gate.mark_cleanup_uncertain(self.d)
        self.bridge.close()
        self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,allow_job=lambda _:True)
        self.assertEqual(self.bridge.status(self.d)["state"],"HELD_AMBIGUOUS")
        self.assertIsNone(self.bridge.status(self.d)["receipt"])
        self.assertTrue(self.bridge.gate.cleanup_unverified())
        with self.assertRaises(Refusal):self.bridge.read_result(self.d)
        self.assertEqual(self.bridge.gate.db.execute("SELECT result FROM bound_payloads WHERE dispatch=?",(self.d,)).fetchone()[0],raw)
    # TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
    # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
    def test_pre_spawn_marker_survives_restart_and_refuses_new_claim(self):
        self.register();self.bridge.gate.begin_native(self.d)
        self.assertTrue(self.bridge.cleanup_unverified())
        self.bridge.close()
        self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,allow_job=lambda _:True)
        self.assertTrue(self.bridge.cleanup_unverified())
        self.assertEqual(self.bridge.status(self.d)["state"],"FAILED_AMBIGUOUS_RESTART")
        with self.assertRaises(Refusal):self.bridge.work_one(lambda *_:self.fail("must not invoke"))

    def test_result_invisible_before_cleanup_and_concurrent_stop(self):
        for stop in (False,True):
            with self.subTest(stop=stop):
                if stop:
                    self.bridge.close();self.d="f"*64
                    self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,allow_job=lambda _:True)
                self.register();staged=threading.Event();cleanup=threading.Event();out=[];errors=[]
                def runner(item,meta,boundary):
                    frame={k:meta[k] for k in ("dispatch","payload_sha","epoch")}
                    frame.update(nonce="c"*64,deadline=time.time()+30,standing_ready=True)
                    boundary(frame,lambda _:canon(dict(model="fixture",tools=0,text="synthetic result")))
                    staged.set()
                    self.assertTrue(cleanup.wait(5))
                    boundary.confirm_cleanup()
                def worker():
                    try:out.append(self.bridge.work_one(runner))
                    except Exception as exc:errors.append(exc)
                t=threading.Thread(target=worker);t.start();seen=set();until=time.monotonic()+5
                while not staged.is_set() and time.monotonic()<until:
                    facts=self.bridge.status(self.d)["challenge"]
                    if facts and facts["phase"] not in seen:
                        seen.add(facts["phase"]);self.bridge.submit_proof(make_proof(self.key,facts,time.time()))
                    t.join(.02)
                self.assertTrue(staged.is_set())
                self.assertEqual(self.bridge.status(self.d)["state"],"BURNED")
                self.assertIsNone(self.bridge.status(self.d)["receipt"])
                self.assertTrue(self.bridge.cleanup_unverified())
                with self.assertRaises(Refusal):self.bridge.read_result(self.d)
                if stop:self.bridge.cancel(self.d)
                cleanup.set();t.join(5)
                self.assertFalse(t.is_alive());self.assertEqual(errors,[]);self.assertEqual(len(out),1)
                self.assertFalse(self.bridge.cleanup_unverified())
                if stop:
                    self.assertEqual(out[0]["state"],"HELD_AMBIGUOUS")
                    with self.assertRaises(Refusal):self.bridge.read_result(self.d)
                    self.bridge.close()
                    self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,allow_job=lambda _:True)
                    with self.assertRaises(Refusal):self.bridge.read_result(self.d)
                else:
                    self.assertEqual(out[0]["state"],"REVIEW")
                    self.assertEqual(self.bridge.read_result(self.d)["text"],"synthetic result")
    # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
    def test_tampered_result_not_recovered(self):
        self.register();job=self.bridge.gate.row(self.d);raw=canon({"text":"saved result"})
        sha=hashlib.sha256(raw).hexdigest();proof=make_proof(self.key,self.bridge.result_facts(job,sha),time.time())
        self.bridge.gate.db.execute("UPDATE bound_jobs SET state='BURNED' WHERE dispatch=?",(self.d,))
        self.bridge.gate.db.execute("UPDATE bound_payloads SET result=?,result_proof=? WHERE dispatch=?",(b"tampered",json.dumps(proof),self.d))
        # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
        self.bridge.close();self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",self.key,exclusive_worker=True,allow_job=lambda facts: facts["dispatch"]==self.d and facts["epoch"]==1 and time.time()<facts["expires"]<=self.exp)
        # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
        self.assertEqual(self.bridge.status(self.d)["state"],"FAILED_AMBIGUOUS_RESTART")
    # TIMESTAMP END 2026-12-24T14:30:02-05:00 | REVISION R000080
# TIMESTAMP END 2026-12-24T14:22:06-05:00 | REVISION R000078
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092

# TIMESTAMP START 2026-12-24T23:03:30-05:00 | REVISION R000166
class DarwinNaturalCleanupTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform=="darwin","native Darwin process census")
    def test_natural_exit_singleton_reap_without_signal(self):
        import hermes_bound_bridge as h
        from unittest.mock import patch
        p=subprocess.Popen([sys.executable,"-IB","-c","import time;time.sleep(.35)"],start_new_session=True)
        try:
            ready=h._darwin_ready_census(p)
            os.waitid(os.P_PID,p.pid,os.WEXITED|os.WNOWAIT)
            with patch.object(h.os,"killpg",side_effect=AssertionError("normal path must never signal")):
                h._finish_darwin_natural(p,ready,lambda:True)
            self.assertEqual(p.returncode,0)
        finally:
            if p.returncode is None:p.wait(timeout=3)
    @unittest.skipUnless(sys.platform=="darwin","native Darwin descendant census")
    def test_live_descendant_at_exit_refuses_natural_cleanup(self):
        import hermes_bound_bridge as h
        child="import time,subprocess,sys;time.sleep(.35);subprocess.Popen([sys.executable,'-IB','-c','import time;time.sleep(1.3)'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)"
        p=subprocess.Popen([sys.executable,"-IB","-c",child],start_new_session=True)
        try:
            ready=h._darwin_ready_census(p)
            os.waitid(os.P_PID,p.pid,os.WEXITED|os.WNOWAIT)
            with self.assertRaises(Refusal):h._finish_darwin_natural(p,ready,lambda:True)
            self.assertIsNone(p.returncode)
            # Finite descendant self-terminates; this is fixture teardown,
            # not a retry or a production receipt.
            time.sleep(1.6)
        finally:p.wait(timeout=3)
    def test_kernel_count_and_errno_fail_closed(self):
        import ctypes,hermes_bound_bridge as h
        from unittest.mock import patch
        class Probe:
            def __init__(self,count,pid,error):self.count=count;self.pid=pid;self.error=error
            def __call__(self,group,members,size):
                self_size=ctypes.sizeof(ctypes.c_int)*128
                if size!=self_size:raise AssertionError("buffer byte size expected")
                members[0]=self.pid;ctypes.set_errno(self.error);return self.count
        from types import SimpleNamespace
        for count,pid,error in ((0,74,0),(128,74,0),(2,74,0),(1,75,0),(1,74,1),(-1,74,0),(1,0,0),(4,74,0)):
            with self.subTest(count=count,pid=pid,error=error),patch.object(h.sys,"platform","darwin"),patch.object(ctypes,"CDLL",return_value=SimpleNamespace(proc_listpgrppids=Probe(count,pid,error))):
                with self.assertRaises(Refusal):h._darwin_group_singleton(74)
        with patch.object(h.sys,"platform","darwin"),patch.object(ctypes,"CDLL",return_value=SimpleNamespace(proc_listpgrppids=Probe(1,74,0))):
            self.assertIs(h._darwin_group_singleton(74),True)
    @unittest.skipUnless(sys.platform=="darwin","native Darwin cancellation")
    def test_cancel_cleanup_denial_never_uses_natural_proof(self):
        import hermes_bound_bridge as h
        from unittest.mock import patch
        p=subprocess.Popen([sys.executable,"-IB","-c","import sys;sys.exit(2)"],start_new_session=True)
        try:
            os.waitid(os.P_PID,p.pid,os.WEXITED|os.WNOWAIT)
            with patch.object(h.os,"killpg",side_effect=PermissionError("fixture denial")),patch.object(h,"_darwin_group_singleton",side_effect=AssertionError("not a cancellation fallback")):
                with self.assertRaises(Refusal):h._finish_owned_group(p)
        finally:
            if p.returncode is None:p.wait(timeout=3)
# TIMESTAMP END 2026-12-24T23:03:30-05:00 | REVISION R000166
