# TIMESTAMP START 2026-12-24T21:51:18-05:00 | REVISION R000160
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"receiver"))
from managed_tick import ManagedTick
from hermes_bound_bridge import BoundBridge

class ExistingWorker(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.flags=dict(lease=True,host=True,idle=True,active=False,ready=True,owner=True,enabled=True,key=True,grant=True,reconciled=True,watchdog=True)
        self.bridge=BoundBridge(Path(self.tmp.name)/"queue.sqlite",b"test-only-key".ljust(32,b"!"),
            exclusive_worker=True,allow_job=lambda _:self.flags["grant"],
            key_live=lambda:self.flags["key"],enabled=lambda:self.flags["enabled"])
        self.addCleanup(self.bridge.close)
        self.spec=dict(engine="Hermes llama.cpp",port=0,model="fixture/local",fingerprint="a"*64,root="/fixture")
        self.options=dict(lease_live=lambda:self.flags["lease"],host_running=lambda:self.flags["host"],
            ordinary_idle=lambda:self.flags["idle"],ordinary_active=lambda:self.flags["active"],
            readiness=lambda _:self.flags["ready"],owner_allows=lambda *_:self.flags["owner"],
            reconciled=lambda:self.flags["reconciled"],watchdog_live=lambda:self.flags["watchdog"])
    def create(self):return ManagedTick(self.bridge,self.spec,**self.options)
    def test_no_lease_no_adapter(self):
        for k in ("lease","host","enabled","key","watchdog"):
            self.flags[k]=False
            with self.assertRaises(PermissionError):self.create()
            self.flags[k]=True
        self.flags["active"]=True
        with self.assertRaises(PermissionError):self.create()
    def test_paused_ordinary_idle_and_readiness(self):
        tick=self.create()
        with patch.object(self.bridge,"work_one") as work,patch.object(self.bridge,"has_queued",return_value=True):
            self.flags["lease"]=False
            self.assertEqual(tick.tick()["state"],"HELD_RECONCILE_REQUIRED")
            self.flags["lease"]=True;self.flags["idle"]=False
            self.assertEqual(tick.tick()["state"],"DEFER_ORDINARY_QUEUE")
            self.flags["idle"]=True;self.flags["ready"]=False
            self.assertEqual(tick.tick()["state"],"DEFER_RUNTIME_NOT_READY")
            work.assert_not_called()
    def test_idle_no_runner(self):
        tick=self.create()
        with patch.object(self.bridge,"work_one") as work:
            self.assertEqual(tick.tick()["state"],"IDLE")
            work.assert_not_called()
    def test_wrong_thread_not_a_second_worker(self):
        tick=self.create();results=[]
        def other():
            try:tick.tick()
            except PermissionError:results.append("refused")
        with patch.object(self.bridge,"work_one") as work:
            t=threading.Thread(target=other);t.start();t.join(3)
            self.assertEqual(results,["refused"]);work.assert_not_called()
    def test_owner_lease_key_scope_stay_live(self):
        tick=self.create()
        self.assertTrue(tick._scope({},self.spec))
        for k in ("lease","host","owner","enabled","key","grant"):
            self.flags[k]=False;self.assertFalse(tick._scope({},self.spec));self.flags[k]=True
        self.assertFalse(tick._scope({},dict(self.spec,model="other")))
        self.spec["model"]="mutated";self.assertFalse(tick._scope({},self.spec))
    def test_one_call_no_fallback_and_reentrant_refused(self):
        tick=self.create();capture=[]
        def work(runner,keep_running):
            self.assertTrue(keep_running())
            with self.assertRaises(PermissionError):tick.tick()
            self.flags["host"]=False;self.assertFalse(keep_running())
            return {"state":"HELD_AMBIGUOUS"}
        def factory(spec,**kw):
            self.assertEqual(spec,self.spec);self.assertTrue(kw["exclusive_worker"])
            capture.append(kw["owner_allows"]);return object()
        target="managed_tick.managed_runner" if os.name=="posix" else "windows_standing_host.managed_windows_runner"
        with patch(target,side_effect=factory) as f,patch.object(self.bridge,"has_queued",return_value=True),patch.object(self.bridge,"work_one",side_effect=work) as w:
            self.assertEqual(tick.tick()["state"],"HELD_AMBIGUOUS")
            self.assertEqual(f.call_count,1);self.assertEqual(w.call_count,1)
            self.assertFalse(capture[0]({},self.spec))
    # TIMESTAMP START 2026-12-24T22:01:06-05:00 | REVISION R000161
    def test_read_only_callback_error_does_not_crash_queue(self):
        tick=self.create()
        with patch.object(self.bridge,"has_queued",side_effect=TimeoutError),patch.object(self.bridge,"work_one") as work:
            self.assertEqual(tick.tick()["state"],"HELD_HOST_CHECK_UNAVAILABLE")
            self.assertTrue(tick.can_run_ordinary());work.assert_not_called()
        self.flags["reconciled"]=False
        self.assertFalse(tick.can_run_ordinary())
        self.assertEqual(tick.tick()["state"],"HELD_RECONCILE_REQUIRED")

    def test_unexpected_bridge_exception_latches_both_routes(self):
        tick=self.create()
        target="managed_tick.managed_runner" if os.name=="posix" else "windows_standing_host.managed_windows_runner"
        with patch(target,return_value=object()),patch.object(self.bridge,"has_queued",return_value=True),patch.object(self.bridge,"work_one",side_effect=RuntimeError) as work:
            self.assertEqual(tick.tick()["state"],"HELD_RECONCILE_REQUIRED")
            self.assertFalse(tick.can_run_ordinary())
            self.assertEqual(tick.tick()["state"],"HELD_RECONCILE_REQUIRED")
            self.assertEqual(work.call_count,1)
        self.flags["reconciled"]=False
        replacement=self.create()
        self.assertFalse(replacement.can_run_ordinary())

    def test_ordinary_interlock_ignores_standing_disable_but_not_ambiguity(self):
        tick=self.create();self.flags["enabled"]=False
        self.assertTrue(tick.can_run_ordinary())
        self.assertEqual(tick.tick()["state"],"HELD_HOST_NOT_AUTHORIZED")
        self.flags["enabled"]=True
        target="managed_tick.managed_runner" if os.name=="posix" else "windows_standing_host.managed_windows_runner"
        with patch(target,return_value=object()),patch.object(self.bridge,"has_queued",return_value=True),patch.object(self.bridge,"work_one",return_value={"state":"HELD_AMBIGUOUS"}) as work:
            self.assertEqual(tick.tick()["state"],"HELD_AMBIGUOUS")
            self.assertFalse(tick.can_run_ordinary())
            self.assertEqual(tick.tick()["state"],"HELD_RECONCILE_REQUIRED")
            self.assertEqual(work.call_count,1)
    # TIMESTAMP END 2026-12-24T22:01:06-05:00 | REVISION R000161
    # TIMESTAMP START 2026-12-24T22:10:34-05:00 | REVISION R000163
    def test_durable_cleanup_marker_blocks_rebound_worker_despite_callback(self):
        import hashlib,time
        from hermes_bound_bridge import canon,make_proof,STANDING_TASKS,BoundBridge
        dispatch="d"*64;expires=time.time()+100
        item=dict(kind="summarize",task=STANDING_TASKS["summarize"],text="Synthetic.")
        p=make_proof(self.bridge.key,dict(dispatch=dispatch,payload_sha=hashlib.sha256(canon(item)).hexdigest(),
            epoch=1,expires=expires,phase="register"),time.time())
        self.bridge.register(dispatch,item,1,expires,p)
        self.bridge.gate.mark_cleanup_uncertain(dispatch)
        # New bridge simulates a restart; the old owner's optimistic callback
        # does not remove the durable marker.
        reopened=BoundBridge(self.bridge.path,self.bridge.key,exclusive_worker=True,allow_job=lambda _:True)
        self.addCleanup(reopened.close)
        tick=ManagedTick(reopened,self.spec,**self.options)
        self.assertTrue(reopened.cleanup_unverified());self.assertFalse(tick.can_run_ordinary())
        self.assertEqual(tick.tick()["state"],"HELD_RECONCILE_REQUIRED")

    def test_unavailable_marker_read_is_hold(self):
        tick=self.create()
        with patch.object(self.bridge,"cleanup_unverified",return_value=True):
            self.assertFalse(tick.can_run_ordinary())
            self.assertEqual(tick.tick()["state"],"HELD_RECONCILE_REQUIRED")
    # TIMESTAMP END 2026-12-24T22:10:34-05:00 | REVISION R000163
    # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
    def test_watchdog_is_required_but_disabled_standing_does_not_stop_ordinary(self):
        tick=self.create();self.flags["watchdog"]=False
        self.assertTrue(tick.can_run_ordinary())
        self.assertEqual(tick.tick()["state"],"HELD_HOST_NOT_AUTHORIZED")
        self.assertFalse(tick._scope({},self.spec))

    def test_late_readiness_holds_before_spawn_and_no_retry(self):
        opts=dict(self.options,readiness=lambda _:time.sleep(.03) or True,
                  readiness_budget_seconds=.005)
        tick=ManagedTick(self.bridge,self.spec,**opts)
        with patch.object(self.bridge,"has_queued",return_value=True),patch.object(self.bridge,"work_one") as work:
            self.assertEqual(tick.tick()["state"],"HELD_HOST_CHECK_UNAVAILABLE")
            work.assert_not_called()
        self.assertTrue(tick.can_run_ordinary())

    def test_late_owner_callback_cannot_authorize_permit(self):
        opts=dict(self.options,owner_allows=lambda *_:time.sleep(.03) or True,
                  callback_budget_seconds=.01)
        tick=ManagedTick(self.bridge,self.spec,**opts)
        self.assertFalse(tick._scope({},self.spec))
    # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
    def test_truthy_not_proof(self):
        self.flags["lease"]=1
        with self.assertRaises(PermissionError):self.create()
if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T21:51:18-05:00 | REVISION R000160
