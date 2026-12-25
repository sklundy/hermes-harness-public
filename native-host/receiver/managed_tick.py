# TIMESTAMP START 2026-12-24T21:51:18-05:00 | REVISION R000160
"""In-process integration seam for the existing exclusive worker's loop.

Never opens a service, acquires a new worker lease, creates an owner grant,
chooses a model, loads a plugin on its own, or starts a second queue/thread.
All callbacks are supplied by the trusted existing owner-controlled host,
never a task, board comment, model, network requester, or untrusted plugin.
"""
import os
import threading
# TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
import math,time
# TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
from standing_host import require,managed_runner
from hermes_bound_bridge import BoundBridge

NATIVE_DISPATCH_ENABLED=False

class ManagedTick:
    def __init__(self,bridge,spec,*,lease_live,host_running,ordinary_idle,
                 ordinary_active,readiness,owner_allows,reconciled,watchdog_live,
                 callback_budget_seconds=5,readiness_budget_seconds=30):
        require(type(bridge) is BoundBridge,"existing bound bridge required")
        require(type(spec) is dict and set(spec)=={"engine","port","model","fingerprint","root"}
                and spec["engine"]=="Hermes llama.cpp"
                and type(spec["port"]) is int and spec["port"]==0,
                "explicit managed runtime required")
        require(all(callable(f) for f in (lease_live,host_running,ordinary_idle,
            ordinary_active,readiness,owner_allows,reconciled,watchdog_live)),"trusted host callbacks required")
        # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
        for v,maximum in ((callback_budget_seconds,10),(readiness_budget_seconds,60)):
            require(type(v) in (int,float) and math.isfinite(v) and 0<v<=maximum,
                    "bounded independent host checks required")
        self.watchdog_live=watchdog_live
        self.callback_budget=callback_budget_seconds;self.readiness_budget=readiness_budget_seconds
        # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
        self.bridge=bridge;self.spec=dict(spec)
        self.lease_live=lease_live;self.host_running=host_running
        self.ordinary_idle=ordinary_idle;self.ordinary_active=ordinary_active
        self.readiness=readiness;self.owner_allows=owner_allows
        # Construct only from the existing worker thread while its real exclusive
        # lease is held. The caller must prove that lease, not pass a truthy flag.
        self.thread=threading.current_thread()
        self.in_tick=False
        # TIMESTAMP START 2026-12-24T22:01:06-05:00 | REVISION R000161
        self.reconciled=reconciled
        self._reconcile_required=False
        # Host callback must prove durable prior attempts and process cessation,
        # including after a restart; this object cannot clear a prior hold.
        # TIMESTAMP END 2026-12-24T22:01:06-05:00 | REVISION R000161
        require(self._live(),"existing worker not authorized")

    # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
    def _bounded(self,callback,budget=None):
        """Reject late local observations; not a hard interrupt of Python code.

        The independent host watchdog must remain live for native admission.
        A hung callback is not made safe by starting a competing thread.
        """
        start=time.monotonic()
        result=callback()
        if time.monotonic()-start>(self.callback_budget if budget is None else budget):
            raise TimeoutError("host verification exceeded its finite observation budget")
        return result

    def _live(self):
        try:
            return (threading.current_thread() is self.thread
                and self._bounded(lambda:self.watchdog_live() is True
                    and self.lease_live() is True and self.host_running() is True
                    and self.ordinary_active() is False and self.bridge.enabled() is True
                    and self.bridge.key_live() is True
                    and self.watchdog_live() is True) is True)
        except Exception:return False
    # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
    # TIMESTAMP START 2026-12-24T22:01:06-05:00 | REVISION R000161
    def can_run_ordinary(self):
        """Existing host must respect this interlock before its ordinary tick.

        Ordinary work can continue with standing mode disabled; an unresolved
        native cleanup or result, however, requires proof before either route.
        """
        # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
        try:return (threading.current_thread() is self.thread and not self.in_tick
            and not self._reconcile_required
            and self._bounded(lambda:self.bridge.cleanup_unverified() is False
                and self.reconciled() is True and self.lease_live() is True
                and self.host_running() is True) is True)
        # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
        except Exception:return False

    def _held(self):
        self._reconcile_required=True
        return {"state":"HELD_RECONCILE_REQUIRED"}
    # TIMESTAMP END 2026-12-24T22:01:06-05:00 | REVISION R000161

    def _scope(self,meta,spec):
        try:
            # TIMESTAMP START 2026-12-24T22:24:01-05:00 | REVISION R000165
            return (self._live() and spec==self.spec
                and self._bounded(lambda:self.bridge.allow_job(dict(meta)) is True
                    and self.owner_allows(dict(meta),dict(spec)) is True) is True
                and self._live())
            # TIMESTAMP END 2026-12-24T22:24:01-05:00 | REVISION R000165
        except Exception:return False

    def tick(self):
        """One synchronous attempt; the caller alone controls its existing loop.

        Return a held/deferred status without taking an ordinary job or adding
        another worker. The bridge owns durable result/replay reconciliation.
        No alternate runner, automatic retry, or resource escalation here.
        """
        require(threading.current_thread() is self.thread and not self.in_tick,
                "one existing worker thread required")
        # TIMESTAMP START 2026-12-24T22:01:06-05:00 | REVISION R000161
        if self._reconcile_required or not self.can_run_ordinary():
            return {"state":"HELD_RECONCILE_REQUIRED"}
        if not self._live():return {"state":"HELD_HOST_NOT_AUTHORIZED"}
        # Preflight is read-only and can fail without terminating the ordinary
        # loop. The caller applies backoff, never claims idle on a failed read.
        try:
            if self._bounded(self.ordinary_idle) is not True:return {"state":"DEFER_ORDINARY_QUEUE"}
            if self._bounded(self.bridge.has_queued) is not True:return {"state":"IDLE"}
            if self._bounded(lambda:self.readiness(dict(self.spec)),self.readiness_budget) is not True:return {"state":"DEFER_RUNTIME_NOT_READY"}
            if not self._live() or self._bounded(self.ordinary_idle) is not True:
                return {"state":"HELD_HOST_CHANGED"}
        except Exception:return {"state":"HELD_HOST_CHECK_UNAVAILABLE"}
        self.in_tick=True
        try:
            try:
                if os.name=="posix":
                    factory=managed_runner
                elif os.name=="nt":
                    from windows_standing_host import managed_windows_runner
                    factory=managed_windows_runner
                else:return {"state":"HELD_UNSUPPORTED_PLATFORM"}
                runner=factory(dict(self.spec),bridge=self.bridge,owner_allows=self._scope,
                               exclusive_worker=True)
            except Exception:return {"state":"HELD_RUNTIME_PREPARATION_UNAVAILABLE"}
            # Once work_one is entered, an unexpected exception or an ambiguous
            # native result may imply unfinished effects. Freeze both routes;
            # no automatic retry or new claim. Host must independently reconcile
            # and construct a new authorized tick after exact cessation is known.
            try:result=self.bridge.work_one(runner,keep_running=self._live)
            except Exception:return self._held()
            if result is None:return {"state":"IDLE_OR_BUSY"}
            if type(result) is not dict or result.get("state") not in (
                    "REVIEW","HELD_CANCELLED","HELD_PROOF_UNAVAILABLE","HELD_EXPIRED_OR_DRIFT"):
                self._reconcile_required=True
                if type(result) is not dict or result.get("state") not in (
                        "HELD_AMBIGUOUS","FAILED_AMBIGUOUS_RESTART"):
                    return self._held()
            return result
        # TIMESTAMP END 2026-12-24T22:01:06-05:00 | REVISION R000161
        finally:self.in_tick=False
# TIMESTAMP END 2026-12-24T21:51:18-05:00 | REVISION R000160
