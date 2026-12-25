# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T14:22:06-05:00 | REVISION R000078
"""Private adapter for an opt-in bound mode within existing queue worker.
No daemon, no network, no credential creation. An existing exclusive worker
owns one bridge; an authorized coordinator supplies short-lived authenticated
proof on the local socket. Native result remains untrusted and review-only.
"""
import hashlib,hmac,json,math,os,select,signal,sqlite3,subprocess,sys,threading,time
from pathlib import Path
from broker import require,Refusal
from standing_queue_gate import StandingQueueGate
from backend_contract import STANDING_TASKS,strict_json
from standing_queue_gate import hex64
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
def make_proof(key,facts,issued):
    return {"facts":facts,"issued":issued,"mac":hmac.new(key,canon({"facts":facts,"issued":issued}),hashlib.sha256).hexdigest()}
# TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
class NativeCleanupUncertain(Refusal):
    """Owned native child cessation or protected handle cleanup not proved."""
# TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
class BoundBridge:
    # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
    def __init__(self,db,key,*,exclusive_worker,allow_job,key_live=lambda:True,enabled=lambda:True):
        require(callable(allow_job),"explicit worker-side dispatch scope required");self.allow_job=allow_job;self.active_meta=None
    # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
        require(isinstance(key,bytes) and len(key)>=32,"explicit private coordinator key required")
        self.key=key;self.key_live=key_live;self.enabled=enabled;self.path=Path(db);self.cv=threading.Condition();self.lock=threading.Lock()
        self.waiting=None;self.mail=None;self.child_frame=None;self.active_probe=lambda:True;self.active_dispatch=None;self.cancelled=set()
        self.gate=StandingQueueGate(self.path,self._verify,exclusive_worker,time.time)
        # TIMESTAMP START 2026-12-24T14:30:02-05:00 | REVISION R000080
        self.gate.db.execute("CREATE TABLE IF NOT EXISTS bound_payloads(dispatch TEXT PRIMARY KEY REFERENCES bound_jobs(dispatch),payload BLOB,result BLOB,result_proof TEXT)")
        require("result_proof" in {r[1] for r in self.gate.db.execute("PRAGMA table_info(bound_payloads)")}, "unverified bound result schema")
        self.recover_results()
        # TIMESTAMP END 2026-12-24T14:30:02-05:00 | REVISION R000080
        self.gate.db.execute("UPDATE bound_payloads SET payload=NULL WHERE dispatch IN(SELECT dispatch FROM bound_jobs WHERE state NOT IN('QUEUED','READY','BURNED'))")
# TIMESTAMP START 2026-12-24T14:30:02-05:00 | REVISION R000080
    def result_facts(self,job,sha):
        return {"phase":"native-result","dispatch":job["dispatch"],"payload_sha":job["payload_sha"],"epoch":job["epoch"],"result_sha":sha}
    def historic_result(self,facts,raw):
        try:
            p=json.loads(raw);issued=p["issued"]
            return (set(p)=={"facts","issued","mac"} and p["facts"]==facts and type(issued) in (int,float) and math.isfinite(issued)
                    and issued<=time.time() and isinstance(p["mac"],str) and hmac.compare_digest(p["mac"],make_proof(self.key,facts,issued)["mac"]))
        except (ValueError,TypeError,KeyError):return False
    # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
    def recover_results(self):
        # A valid legacy proof authenticates the bytes, not native cessation.
        # Only the new atomic post-cleanup receipt transaction can publish.
        self.gate.db.execute("INSERT OR IGNORE INTO bound_receipt_holds SELECT j.dispatch FROM bound_jobs j JOIN bound_payloads p USING(dispatch) WHERE p.result IS NOT NULL AND j.state NOT IN ('REVIEW','REVIEWED')")
    # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
    def stop_pending(self):
        if self.lock.acquire(False):
            try:
                for d, in self.gate.db.execute("SELECT dispatch FROM bound_jobs WHERE state IN ('QUEUED','READY')"):
                    self.gate.hold(d,"HELD_CANCELLED")
                    self.gate.db.execute("UPDATE bound_payloads SET payload=NULL WHERE dispatch=?",(d,))
            finally:self.lock.release()
# TIMESTAMP END 2026-12-24T14:30:02-05:00 | REVISION R000080
    def close(self):self.gate.close()
    def valid(self,facts,proof):
        try:
            issued=proof["issued"]
            return (self.key_live() is True and (facts["phase"] not in ("register","first-inference","final-egress") or self.enabled() is True) and set(proof)=={"facts","issued","mac"} and proof["facts"]==facts
                    and type(issued) in (int,float) and math.isfinite(issued) and 0<=time.time()-issued<=10
                    and isinstance(proof["mac"],str) and hmac.compare_digest(proof["mac"],make_proof(self.key,facts,issued)["mac"]))
        except (TypeError,KeyError,ValueError):return False
    # TIMESTAMP START 2026-12-24T22:10:34-05:00 | REVISION R000163
    def cleanup_unverified(self):
        """Read durable cleanup hold without depending on worker memory.
        Any unavailable state is a hold, not evidence of a clean worker.
        """
        c=None
        try:
            c=sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)
            return c.execute("SELECT 1 FROM bound_cleanup_holds UNION ALL SELECT 1 FROM bound_native_inflight LIMIT 1").fetchone() is not None
        except Exception:return True
        finally:
            if c is not None:c.close()
    # TIMESTAMP END 2026-12-24T22:10:34-05:00 | REVISION R000163
    def has_queued(self):
        if not self.lock.acquire(False):return False
        try:return self.gate.db.execute("SELECT 1 FROM bound_jobs WHERE state='QUEUED'").fetchone() is not None
        finally:self.lock.release()
    # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
    def allowed(self):
        with self.cv:return self.active_dispatch is None or (self.active_dispatch not in self.cancelled and self.active_meta is not None and self.allow_job(self.active_meta) is True)
    # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
    def cancel(self,d):
        # Trusted parent authenticates exact cancellation before calling.
        # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
        with self.cv:
            # Serialize with the post-cleanup final receipt transaction.
            r=self.status(d)
            require(r["state"] in ("QUEUED","READY","BURNED"),"no active standing job to cancel")
            self.cancelled.add(d);self.cv.notify_all()
        # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
        if self.lock.acquire(False):
            try:
                self.gate.hold(d,"HELD_CANCELLED");self.gate.db.execute("UPDATE bound_payloads SET payload=NULL WHERE dispatch=?",(d,))
            finally:self.lock.release()
        return {"cancel_requested":True,"dispatch":d}
    def acknowledge(self,d,receipt):
        require(self.lock.acquire(False),"standing worker busy")
        try:
            r=self.gate.row(d);require(r["state"]=="REVIEW" and r["receipt"]==receipt,"review receipt mismatch")
            self.read_result(d)  # require valid historical native digest/proof before purge
            self.gate.db.execute("BEGIN IMMEDIATE")
            try:
                self.gate.db.execute("UPDATE bound_payloads SET payload=NULL,result=NULL WHERE dispatch=?",(d,))
                self.gate.db.execute("UPDATE bound_jobs SET state='REVIEWED' WHERE dispatch=? AND state='REVIEW'",(d,));self.gate.db.execute("COMMIT")
            except BaseException:self.gate.db.execute("ROLLBACK");raise
            return self.gate.row(d)
        finally:self.lock.release()
    def _verify(self,facts,proof):
        # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
        if self.allow_job(facts) is not True:return False
        if facts["phase"]=="register":return self.valid(facts,proof)
        # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
        frame=self.child_frame
        require(isinstance(frame,dict),"actual child readiness absent")
        exact=dict(facts,child_nonce=frame["nonce"],child_deadline=frame["deadline"])
        deadline=min(facts["deadline"],frame["deadline"])
        with self.cv:
            self.waiting=exact;self.mail=None;self.cv.notify_all()
            try:
                # TIMESTAMP START 2026-12-24T19:30:44-05:00 | REVISION R000135
                # Cancel wakes the proof wait. No permit is emitted on an authenticated STOP.
                while self.mail is None and time.time()<deadline and self.allowed() and self.active_probe() is True and self.key_live() is True and self.enabled() is True:
                    self.cv.wait(max(0,min(.25,deadline-time.time())))
                if facts["dispatch"] in self.cancelled:
                    # This callback runs on the exclusive worker. Only an exact pre-burn READY
                    # job can be marked cancelled here. Final-egress cancellation stays held.
                    if facts["phase"]=="first-inference" and self.gate.row(facts["dispatch"])["state"]=="READY":
                        self.gate.hold(facts["dispatch"],"HELD_CANCELLED")
                    return False
                return self.mail is not None and time.time()<deadline and self.allowed() and self.active_probe() is True and self.key_live() is True and self.enabled() is True and self.valid(exact,self.mail)
                # TIMESTAMP END 2026-12-24T19:30:44-05:00 | REVISION R000135
            finally:self.waiting=None;self.mail=None;self.cv.notify_all()
    def submit_proof(self,proof):
        with self.cv:
            require(self.waiting is not None and self.mail is None,"no current proof challenge")
            # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
            require(self.allow_job(self.waiting) is True and self.valid(self.waiting,proof),"wrong, out-of-scope or stale coordinator proof")
            # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
            self.mail=proof;self.cv.notify_all()
    def register(self,d,item,epoch,expires,proof):
        # Fixed task wording, no caller-controlled prompt variation.
        require(isinstance(item,dict) and set(item)=={"kind","task","text"} and item["kind"] in STANDING_TASKS
                and item["task"]==STANDING_TASKS[item["kind"]] and isinstance(item["text"],str) and 0<len(item["text"].encode())<=2048,"unsupported bound work")
        # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
        payload=canon(item)
        require(self.allow_job({"dispatch":d,"payload_sha":hashlib.sha256(payload).hexdigest(),"epoch":epoch,"expires":expires}) is True,"dispatch outside explicit worker scope")
        # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
        require(self.lock.acquire(False),"standing worker busy; retry later after reconciliation")
        try:
            r=self.gate.register(d,payload,epoch,expires,time.time(),proof)
            if r["state"]=="QUEUED":
                self.gate.db.execute("INSERT OR IGNORE INTO bound_payloads VALUES(?,?,NULL,NULL)",(d,payload))
                stored=self.gate.db.execute("SELECT payload FROM bound_payloads WHERE dispatch=?",(d,)).fetchone()
                require(stored is not None and stored[0]==payload,"standing payload changed")
            return r
        finally:self.lock.release()
    def status(self,d):
        c=sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True)
        try:
            c.row_factory=sqlite3.Row
            row=c.execute("SELECT dispatch,job_id,payload_sha,epoch,expires,state,receipt FROM bound_jobs WHERE dispatch=?",(d,)).fetchone()
            require(row is not None,"unknown dispatch")
            r=dict(row)
            with self.cv:r["challenge"]=dict(self.waiting) if self.waiting and self.waiting["dispatch"]==d else None
            return r
        finally:c.close()
    def read_result(self,d):
        c=sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True)
        try:
            # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
            r=c.execute("SELECT j.state,j.receipt,p.result,p.result_proof,j.payload_sha,j.epoch FROM bound_jobs j JOIN bound_payloads p USING(dispatch) WHERE j.dispatch=? AND j.dispatch NOT IN (SELECT dispatch FROM bound_native_inflight UNION SELECT dispatch FROM bound_cleanup_holds UNION SELECT dispatch FROM bound_receipt_holds)",(d,)).fetchone()
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
            require(r is not None and r[0]=="REVIEW" and isinstance(r[2],bytes) and hashlib.sha256(r[2]).hexdigest()==r[1] and self.historic_result(self.result_facts({"dispatch":d,"payload_sha":r[4],"epoch":r[5]},r[1]),r[3]),"review receipt unavailable")
            return json.loads(r[2])
        finally:c.close()
    def work_one(self,runner,*,keep_running=lambda:True):
        # Called only by the EXISTING queue's one worker loop, after existing
        # readiness and resource checks. Never start another worker/service.
        if not self.lock.acquire(False):return None
        # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
        d=None;self.active_probe=keep_running
        native_started=False;cleanup_confirmed=False;staged_sha=None;worker_thread=threading.current_thread()
        # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
        try:
            require(keep_running() is True,"existing queue paused or stopped")
            # TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
            require(not self.gate.cleanup_unverified(),"prior native cleanup requires independent reconciliation")
            # TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
            r=self.gate.db.execute("SELECT dispatch FROM bound_jobs WHERE state='QUEUED' ORDER BY rowid LIMIT 1").fetchone()
            if r is None:return None
            d=r[0];job=self.gate.row(d)
            # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
            with self.cv:self.active_dispatch=d;self.active_meta=job
            # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
            require(self.allowed(),"standing job cancelled")
            payload_row=self.gate.db.execute("SELECT payload FROM bound_payloads WHERE dispatch=?",(d,)).fetchone()
            require(payload_row is not None and isinstance(payload_row[0],bytes),"bound source unavailable")
            p=payload_row[0];meta={k:job[k] for k in ("dispatch","payload_sha","epoch","expires")}
            # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
            self.gate.begin_native(d);native_started=True
            def confirm_cleanup():
                nonlocal cleanup_confirmed
                require(threading.current_thread() is worker_thread and not cleanup_confirmed,
                        "exact native cleanup callback required")
                cleanup_confirmed=True
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
            def at_boundary(frame,send):
                require(isinstance(frame,dict) and set(frame)=={"dispatch","payload_sha","epoch","nonce","deadline","standing_ready"} and frame["standing_ready"] is True
                        and all(frame[k]==meta[k] for k in ("dispatch","payload_sha","epoch"))
                        and hex64(frame["nonce"]) and type(frame["deadline"]) in (int,float) and math.isfinite(frame["deadline"])
                        and time.time()<frame["deadline"]<=min(meta["expires"],time.time()+90),"native ready frame mismatch")
                self.child_frame=frame
                ready=self.gate.ready(d,p,time.time())
                # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
                def native_invocation(data):
                    require(self.allow_job(job) is True and self.allowed() and keep_running() is True,"worker scope expired or cancelled before permit")
                # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
                    # Child permit is sent only once after durable burn and
                    # both freshly authenticated coordinator proofs.
                    # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
                    nonlocal staged_sha
                    raw=send(data)
                    require(isinstance(raw,bytes) and 0<len(raw)<=8192,"invalid native receipt")
                    sha=hashlib.sha256(raw).hexdigest();proof=make_proof(self.key,self.result_facts(job,sha),time.time())
                    self.gate.db.execute("UPDATE bound_payloads SET result=?,result_proof=?,payload=NULL WHERE dispatch=?",(raw,json.dumps(proof),d))
                    staged_sha=sha
                    return raw
                return self.gate.invoke_once(d,p,ready["challenge"],time.time(),None,native_invocation,defer_review=True)
            at_boundary.confirm_cleanup=confirm_cleanup
            runner(json.loads(p),meta,at_boundary)
            require(cleanup_confirmed,"native cessation not verified")
            # Do not make signed content visible until the whole trusted runner
            # has returned and current STOP/owner/lease/key checks hold.
            with self.cv:
                allowed=(self.allowed() and keep_running() is True and self.key_live() is True
                         and self.enabled() is True and self.allow_job(job) is True
                         and time.time()<job["expires"])
                if not allowed or staged_sha is None:
                    self.gate.hold(d,"HELD_AMBIGUOUS")
                    self.gate.finish_native(d)
                else:self.gate.finish_native(d,staged_sha)
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
            return self.gate.row(d)
        # TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
        except Exception as exc:
            if d is not None and (isinstance(exc,NativeCleanupUncertain) or native_started and not cleanup_confirmed):
                self.gate.mark_cleanup_uncertain(d)
                self.gate.db.execute("UPDATE bound_payloads SET payload=NULL WHERE dispatch=?",(d,))
                return self.gate.row(d)
            # TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
            if d is not None:
                # Before-permit or post-permit unknown: no automatic retry.
                # Actual child/model cessation proof must come from coordinator.
                # TIMESTAMP START 2026-12-24T15:10:47-05:00 | REVISION R000087
                # STOP before any gate burn is a verified cancellation of
                # this native attempt; after BURNED, preserve uncertainty.
                with self.cv:cancelled=d in self.cancelled
                state=self.gate.row(d)["state"]
                self.gate.hold(d,"HELD_CANCELLED" if cancelled and state in ("QUEUED","READY") else "HELD_AMBIGUOUS")
                # TIMESTAMP END 2026-12-24T15:10:47-05:00 | REVISION R000087
                self.gate.db.execute("UPDATE bound_payloads SET payload=NULL WHERE dispatch=?",(d,))
                # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
                if native_started:self.gate.finish_native(d)
                # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
                return self.gate.row(d)
            raise
        finally:
            self.child_frame=None;self.active_probe=lambda:True
            with self.cv:
                # TIMESTAMP START 2026-12-24T14:48:41-05:00 | REVISION R000084
                self.active_dispatch=None;self.active_meta=None
                # TIMESTAMP END 2026-12-24T14:48:41-05:00 | REVISION R000084
                if d is not None:self.cancelled.discard(d)
            self.lock.release()
# TIMESTAMP START 2026-12-24T16:29:36-05:00 | REVISION R000103
# Bounded reads apply before allocating the full result, not merely after
# communicate() has buffered all child output. Keep the trusted OS fence.
def _read_pipe(proc,timeout,keep_running,*,ready):
    fd=proc.stdout.fileno();os.set_blocking(fd,False);buf=bytearray();deadline=time.monotonic()+timeout
    try:
        while True:
            remain=deadline-time.monotonic()
            require(remain>0 and keep_running() is True,"native pipe timed out or stopped")
            if not select.select([fd],[],[],min(remain,.25))[0]:continue
            try:chunk=os.read(fd,min(4096,8193-len(buf)))
            except BlockingIOError:continue
            if not chunk:
                require(not ready,"native ready frame unavailable")
                break
            buf.extend(chunk);require(len(buf)<=8192,"native output exceeded byte bound")
            if ready and b"\n" in buf:
                require(buf.endswith(b"\n") and buf.count(b"\n")==1,"unexpected ready output")
                return bytes(buf)
        # Observe without reaping; keeping the direct child PID reserved
        # prevents PID/group reuse before the fenced group cleanup.
        while True:
            remain=deadline-time.monotonic()
            require(remain>0 and keep_running() is True,"native exit timed out or stopped")
            info=os.waitid(os.P_PID,proc.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT)
            if info is not None and info.si_pid==proc.pid:break
            time.sleep(min(.015,remain))
        require(info.si_code==os.CLD_EXITED and info.si_status==0,"uncertain native result")
        return bytes(buf)
    finally:os.set_blocking(fd,True)

def _write_pipe(pipe,raw,deadline,keep_running):
    fd=pipe.fileno();os.set_blocking(fd,False);offset=0
    try:
        while offset<len(raw):
            remain=deadline-time.monotonic()
            require(remain>0 and keep_running() is True,"native input timed out or stopped")
            if not select.select([],[fd],[],min(remain,.25))[1]:continue
            try:n=os.write(fd,raw[offset:])
            except (BlockingIOError,InterruptedError):continue
            require(n>0,"native input closed");offset+=n
    finally:os.set_blocking(fd,True)

# TIMESTAMP START 2026-12-24T23:02:00-05:00 | REVISION R000166
def _darwin_group_singleton(pid):
    # Darwin libproc wrapper returns PID COUNT (proc_listpids returns bytes).
    # Positive singleton including the direct unreaped leader is mandatory:
    # zero, errno, unexpected members or a full/truncated buffer all refuse.
    import ctypes
    require(sys.platform=="darwin" and type(pid) is int and pid>1,"Darwin native census unavailable")
    fn=ctypes.CDLL("/usr/lib/libproc.dylib",use_errno=True).proc_listpgrppids
    fn.argtypes=[ctypes.c_int,ctypes.c_void_p,ctypes.c_int];fn.restype=ctypes.c_int
    capacity=128;members=(ctypes.c_int*capacity)()
    ctypes.set_errno(0);count=fn(pid,members,ctypes.sizeof(members));error=ctypes.get_errno()
    require(error==0 and 0<count<capacity and count==1 and members[0]==pid,
            "Darwin group census not exact singleton")
    return True

def _darwin_ready_census(proc):
    require(proc.returncode is None and proc.pid!=os.getpgrp() and
            os.getpgid(proc.pid)==proc.pid and os.getsid(proc.pid)==proc.pid and
            signal.getsignal(signal.SIGCHLD)!=signal.SIG_IGN,
            "owned unreaped Darwin session leader required")
    require(os.waitid(os.P_PID,proc.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT) is None,
            "Darwin child already exited before readiness")
    return _darwin_group_singleton(proc.pid)

def _finish_darwin_natural(proc,ready_census,keep_running):
    # Natural exit path only. Never a fallback after a denied group signal.
    # Retain the direct zombie and session identity until the kernel census
    # excludes all other members. This is not a hostile-code sandbox.
    require(ready_census is True and keep_running() is True and proc.returncode is None,
            "Darwin natural cleanup scope lost")
    def exited():
        info=os.waitid(os.P_PID,proc.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT)
        return info is not None and info.si_pid==proc.pid and info.si_code==os.CLD_EXITED and info.si_status==0
    require(exited(),"Darwin natural child exit not verified")
    require(_darwin_group_singleton(proc.pid) is True and exited() and
            keep_running() is True and proc.returncode is None,
            "Darwin owned group or authority changed")
    require(proc.wait(timeout=5)==0,"Darwin direct child reap failed")
# TIMESTAMP END 2026-12-24T23:02:00-05:00 | REVISION R000166

def _finish_owned_group(proc):
    # This function alone reaps the direct child. Never signal a PID loaded
    # from storage or one whose direct-child relationship has been lost.
    require(proc.returncode is None and proc.pid!=os.getpgrp(),"owned unreaped child required")
    os.waitid(os.P_PID,proc.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT)
    try:
        for sig in (signal.SIGTERM,signal.SIGKILL):
            try:os.killpg(proc.pid,sig)
            except ProcessLookupError:pass
            if sig==signal.SIGTERM:time.sleep(.15)
    except OSError:
        # If the OS forbids group signals, never infer group absence. Reap
        # only the owned direct child if possible; the result stays held.
        try:
            proc.terminate();proc.wait(timeout=2)
        except (OSError,subprocess.TimeoutExpired):
            try:proc.kill();proc.wait(timeout=2)
            except (OSError,subprocess.TimeoutExpired):pass
        raise Refusal("owned process group cleanup unavailable")
    proc.wait(timeout=5)

def parse_result(raw,expected_model):
    require(isinstance(raw,bytes) and 0<len(raw)<=8192,"native result byte bound")
    r=strict_json(raw)
    require(type(r) is dict and set(r) in ({"model","tools","text"},{"model","tools","text","runtime"})
            and r["model"]==expected_model and type(r["tools"]) is int and r["tools"]==0
            and isinstance(r["text"],str) and bool(r["text"].strip()) and len(r["text"].encode())<=2048
            and ("runtime" not in r or r["runtime"] in ("existing Hermes","isolated Hermes 64K")),"unverified native output")
    return canon({k:r[k] for k in ("model","tools","text")})

def pipe_runner(argv,env,cwd,*,expected_model,port=0,startup_timeout=360,inference_timeout=660,keep_running=lambda:True):
    """POSIX child transport; do not enable a native Windows route without a verified process-tree adapter."""
    require(os.name=='posix' and all(hasattr(os,k) for k in ("waitid","P_PID","WEXITED","WNOHANG","WNOWAIT","CLD_EXITED")),'verified POSIX process adapter required')
    def run(item,meta,at_boundary):
        proc=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              env=env,cwd=cwd,start_new_session=True,bufsize=0)
        cleanup_attempted=False;ready_census=False
        # TIMESTAMP START 2026-12-24T23:02:00-05:00 | REVISION R000166
        def finish(normal_success=False):
            nonlocal cleanup_attempted
            cleanup_attempted=True
            try:
                if normal_success and sys.platform=="darwin":
                    try:_finish_darwin_natural(proc,ready_census,keep_running)
                    except Exception:
                        # Cancellation only, never accept a result after a
                        # census failure. Never signal a reaped/reused PID.
                        if proc.returncode is None:_finish_owned_group(proc)
                        raise
                else:_finish_owned_group(proc)
            except Exception as exc:
                raise NativeCleanupUncertain("owned process group cleanup unverified") from exc
        # TIMESTAMP END 2026-12-24T23:02:00-05:00 | REVISION R000166
        try:
            assert proc.stdin and proc.stdout
            initial=canon(dict(item,port=port,standing=meta))+b"\n";require(len(initial)<=16384,"native initial frame bound")
            startup_deadline=time.monotonic()+startup_timeout
            _write_pipe(proc.stdin,initial,startup_deadline,keep_running)
            frame=strict_json(_read_pipe(proc,startup_deadline-time.monotonic(),keep_running,ready=True))
            # TIMESTAMP START 2026-12-24T23:02:00-05:00 | REVISION R000166
            if sys.platform=="darwin":ready_census=_darwin_ready_census(proc)
            # TIMESTAMP END 2026-12-24T23:02:00-05:00 | REVISION R000166
            def send(_):
                permit={k:v for k,v in frame.items() if k!="standing_ready"};permit["permit"]="invoke"
                require(keep_running() is True,"existing queue stopped at permit boundary")
                raw=canon(permit)+b"\n";require(len(raw)<=8192,"native permit bound")
                deadline=time.monotonic()+inference_timeout
                _write_pipe(proc.stdin,raw,min(deadline,time.monotonic()+max(0,frame["deadline"]-time.time())),lambda:keep_running() is True and time.time()<frame["deadline"])
                proc.stdin.close()
                out=_read_pipe(proc,deadline-time.monotonic(),keep_running,ready=False)
                result=parse_result(out,expected_model)
                finish(normal_success=True)
                require(keep_running() is True,"native result held after stop")
                return result
            return at_boundary(frame,send)
        finally:
            try:
                if not cleanup_attempted:finish()
            finally:
                for pipe in (proc.stdin,proc.stdout):
                    if pipe is not None:pipe.close()
            # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
            if callable(getattr(at_boundary,"confirm_cleanup",None)):
                at_boundary.confirm_cleanup()
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
    return run
# TIMESTAMP END 2026-12-24T16:29:36-05:00 | REVISION R000103

# TIMESTAMP END 2026-12-24T14:22:06-05:00 | REVISION R000078
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
