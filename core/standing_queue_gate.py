# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T14:10:46-05:00 | REVISION R000075
"""Isolated candidate gate for the existing local queue, not a new daemon.
No native inference/network or board authority. Integrate under the queue's
existing exclusive worker lease; actual caller must authenticate coordinator
proof and run this gate immediately at the native child inference boundary.
"""
import hashlib,math,secrets,sqlite3,re
from broker import require,Refusal,digest
# TIMESTAMP START 2026-12-24T15:10:47-05:00 | REVISION R000087
HEX=re.compile(r"[0-9a-f]{64}\Z")
# Readiness is a non-authorizing correlation window. Fresh proofs and
# actual route/card observations keep their separate, tighter limits.
READY_WINDOW=90
# TIMESTAMP END 2026-12-24T15:10:47-05:00 | REVISION R000087
def hex64(v):return isinstance(v,str) and bool(HEX.fullmatch(v))
def finite(v):return type(v) in (float,int) and math.isfinite(v)
class StandingQueueGate:
    def __init__(self,db,verify_coordinator,exclusive_worker,read_clock):
        require(callable(verify_coordinator) and callable(read_clock) and exclusive_worker is True,"exclusive actual queue lease and clock required")
        # TIMESTAMP START 2026-12-24T14:22:06-05:00 | REVISION R000078
        self.db=sqlite3.connect(db,isolation_level=None,timeout=2,check_same_thread=False)
        # TIMESTAMP END 2026-12-24T14:22:06-05:00 | REVISION R000078
        self.verify=verify_coordinator;self.read_clock=read_clock;self.pending={}
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS bound_clock(singleton INTEGER PRIMARY KEY CHECK(singleton=1), high REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS bound_jobs(dispatch TEXT PRIMARY KEY,job_id TEXT UNIQUE NOT NULL,payload_sha TEXT NOT NULL,
          epoch INTEGER NOT NULL,expires REAL NOT NULL,state TEXT NOT NULL,receipt TEXT);
        """)
        # Only the verified exclusive worker at startup can classify lost
        # in-memory capability. Never requeue a bound job on restart.
        # TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
        self.db.execute("CREATE TABLE IF NOT EXISTS bound_cleanup_holds(dispatch TEXT PRIMARY KEY REFERENCES bound_jobs(dispatch))")
        # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
        self.db.execute("CREATE TABLE IF NOT EXISTS bound_native_inflight(dispatch TEXT PRIMARY KEY REFERENCES bound_jobs(dispatch))")
        self.db.execute("CREATE TABLE IF NOT EXISTS bound_receipt_holds(dispatch TEXT PRIMARY KEY REFERENCES bound_jobs(dispatch))")
        # Persist a conservative marker even for pre-migration active jobs.
        # A prior QUEUED state could have been warming a child before burn.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT OR IGNORE INTO bound_native_inflight SELECT dispatch FROM bound_jobs WHERE state IN ('QUEUED','READY','BURNED')")
            self.db.execute("UPDATE bound_jobs SET state='FAILED_AMBIGUOUS_RESTART' WHERE state IN ('QUEUED','READY','BURNED')")
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
        # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
        # TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
    def close(self):self.db.close()
    def clock(self,now):
        require(finite(now),"invalid clock");self.db.execute("BEGIN IMMEDIATE")
        try:
            r=self.db.execute("SELECT high FROM bound_clock WHERE singleton=1").fetchone()
            require(r is None or now>=r[0],"clock rollback")
            self.db.execute("INSERT INTO bound_clock VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET high=excluded.high",(now,))
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
    def row(self,d):
        r=self.db.execute("SELECT dispatch,job_id,payload_sha,epoch,expires,state,receipt FROM bound_jobs WHERE dispatch=?",(d,)).fetchone()
        require(r is not None,"unknown standing job")
        return dict(zip(("dispatch","job_id","payload_sha","epoch","expires","state","receipt"),r))
    def register(self,d,payload,epoch,expires,now,proof):
        self.clock(now)
        require(hex64(d) and isinstance(payload,bytes) and 0<len(payload)<=8192 and type(epoch) is int and epoch>=1
                and finite(expires) and now<expires<=now+604800,"invalid bound request")
        h=hashlib.sha256(payload).hexdigest();job_id="standing-"+d
        facts={"dispatch":d,"payload_sha":h,"epoch":epoch,"expires":expires,"phase":"register"}
        require(self.verify(facts,proof) is True,"coordinator registration proof unavailable")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            prior=self.db.execute("SELECT payload_sha,epoch,expires FROM bound_jobs WHERE dispatch=?",(d,)).fetchone()
            if prior:
                require(prior==(h,epoch,expires),"dispatch identity conflict")
            else:
                require(not self.db.execute("SELECT 1 FROM bound_jobs WHERE state IN ('QUEUED','READY','BURNED')").fetchone(),"one standing job at a time")
                # TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
                require(not self.cleanup_unverified(),"prior native cleanup requires independent reconciliation")
                # TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
                self.db.execute("INSERT INTO bound_jobs VALUES(?,?,?,?,?,'QUEUED',NULL)",(d,job_id,h,epoch,expires))
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
        return self.row(d)
    def ready(self,d,payload,now):
        self.clock(now);r=self.row(d)
        require(r["state"]=="QUEUED","bound job not queued")
        if not isinstance(payload,bytes) or hashlib.sha256(payload).hexdigest()!=r["payload_sha"] or now>=r["expires"]:
            self.hold(d,"HELD_EXPIRED_OR_DRIFT");raise Refusal("expired or changed input")
        # Child has finished warm-up. Challenge is not a grant, only a
        # short-lived correlation nonce; cannot be reconstructed on restart.
        challenge=secrets.token_hex(32)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            require(self.db.execute("UPDATE bound_jobs SET state='READY' WHERE dispatch=? AND state='QUEUED'",(d,)).rowcount==1,"queued state changed")
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
        # TIMESTAMP START 2026-12-24T15:10:47-05:00 | REVISION R000087
        self.pending[d]=(challenge,min(now+READY_WINDOW,r["expires"]))
        # TIMESTAMP END 2026-12-24T15:10:47-05:00 | REVISION R000087
        return {"dispatch":d,"payload_sha":r["payload_sha"],"epoch":r["epoch"],"challenge":challenge,"deadline":self.pending[d][1]}
    def hold(self,d,state="HELD_PROOF_UNAVAILABLE"):
        require(state in ("HELD_PROOF_UNAVAILABLE","HELD_EXPIRED_OR_DRIFT","HELD_CANCELLED","HELD_AMBIGUOUS"),"invalid hold")
        self.pending.pop(d,None)
        # Existing reviewed terminal evidence can never be overwritten.
        self.db.execute("UPDATE bound_jobs SET state=? WHERE dispatch=? AND state IN ('QUEUED','READY','BURNED')",(state,d))
    # TIMESTAMP START 2026-12-24T22:04:21-05:00 | REVISION R000162
    def cleanup_unverified(self):
        # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
        return self.db.execute("SELECT 1 FROM bound_cleanup_holds UNION ALL SELECT 1 FROM bound_native_inflight LIMIT 1").fetchone() is not None

    def begin_native(self,d):
        """Persist an unresolved native attempt before any possible spawn."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            require(self.row(d)["state"]=="QUEUED" and not self.cleanup_unverified(),"native attempt already unreconciled")
            self.db.execute("INSERT INTO bound_native_inflight VALUES(?)",(d,))
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise

    def finish_native(self,d,receipt=None):
        """Trusted worker has proved native cessation; commit final outcome atomically."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            require(self.db.execute("SELECT 1 FROM bound_native_inflight WHERE dispatch=?",(d,)).fetchone() is not None,
                    "missing native in-flight marker")
            require(not self.db.execute("SELECT 1 FROM bound_cleanup_holds WHERE dispatch=?",(d,)).fetchone(),
                    "native cleanup is held")
            if receipt is not None:
                require(hex64(receipt) and self.row(d)["state"]=="BURNED","native receipt is not staged")
                self.db.execute("UPDATE bound_jobs SET state='REVIEW',receipt=? WHERE dispatch=?",(receipt,d))
            else:
                require(self.row(d)["state"] not in ("QUEUED","READY","BURNED","REVIEW","REVIEWED"),
                        "terminal held outcome required")
                self.db.execute("INSERT OR IGNORE INTO bound_receipt_holds VALUES(?)",(d,))
            self.db.execute("DELETE FROM bound_native_inflight WHERE dispatch=?",(d,))
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
        # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164

    def mark_cleanup_uncertain(self,d):
        """Durable, nonretryable hold, even if STOP or result was recorded.

        Preserve all existing bytes/proofs; refuse serving or recovering the
        receipt. No model, sender, or ordinary restart can clear this marker.
        """
        self.pending.pop(d,None)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            r=self.row(d)
            require(r["state"]!="REVIEWED","reviewed result cannot be overwritten")
            self.db.execute("INSERT OR IGNORE INTO bound_cleanup_holds VALUES(?)",(d,))
            # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
            self.db.execute("DELETE FROM bound_native_inflight WHERE dispatch=?",(d,))
            self.db.execute("INSERT OR IGNORE INTO bound_receipt_holds VALUES(?)",(d,))
            # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
            self.db.execute("UPDATE bound_jobs SET state='HELD_AMBIGUOUS',receipt=NULL WHERE dispatch=?",(d,))
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
    # TIMESTAMP END 2026-12-24T22:04:21-05:00 | REVISION R000162
    def invoke_once(self,d,payload,challenge,now,proof,invoke,*,defer_review=False):
        """Consume per-process nonce and durable attempt BEFORE one call.
        verify must query actual fresh broker grant/card/anchor and revocation;
        it may not accept a board assertion or cached success. Failure burns
        this job, and process crash leaves BURNED for startup reconciliation.
        """
        self.clock(now);r=self.row(d);pending=self.pending.pop(d,None)
        if not (pending and r["state"]=="READY" and challenge==pending[0] and now<pending[1] and now<r["expires"]
                and isinstance(payload,bytes) and hashlib.sha256(payload).hexdigest()==r["payload_sha"]):
            self.hold(d,"HELD_EXPIRED_OR_DRIFT");raise Refusal("lost or invalid one-shot challenge")
        facts={"dispatch":d,"payload_sha":r["payload_sha"],"epoch":r["epoch"],"expires":r["expires"],
               "phase":"first-inference","challenge":challenge,"deadline":pending[1]}
        try:allowed=self.verify(facts,proof) is True
        except Exception:allowed=False
        if not allowed:
            self.hold(d);raise Refusal("fresh coordinator proof unavailable")
        current=self.read_clock()
        if not finite(current) or not now<=current<pending[1]:
            self.hold(d,"HELD_EXPIRED_OR_DRIFT");raise Refusal("proof expired during callback")
        self.clock(current)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            require(self.db.execute("UPDATE bound_jobs SET state='BURNED' WHERE dispatch=? AND state='READY'",(d,)).rowcount==1,"standing state changed")
            self.db.execute("COMMIT")
        except BaseException:self.db.execute("ROLLBACK");raise
        # Recheck external revocation/anchor at the real boundary even after
        # the durable burn. An unavailable/stale proof never earns a refund.
        try:
            final=self.read_clock()
            allowed=(finite(final) and current<=final<pending[1] and self.verify(dict(facts,phase="final-egress"),proof) is True)
            before=self.read_clock()
            allowed=allowed and finite(before) and final<=before<pending[1]
        except Exception:allowed=False
        if not allowed:
            self.hold(d,"HELD_EXPIRED_OR_DRIFT");raise Refusal("final action boundary unavailable")
        # No code is run under the DB transaction. Crash is ambiguous.
        try:result=invoke(payload)
        except BaseException:
            self.hold(d,"HELD_AMBIGUOUS");raise
        require(isinstance(result,bytes) and 0<len(result)<=8192,"invalid native receipt")
        receipt=hashlib.sha256(result).hexdigest()
        # TIMESTAMP START 2026-12-24T22:16:51-05:00 | REVISION R000164
        if defer_review is True:
            require(self.db.execute("SELECT 1 FROM bound_native_inflight WHERE dispatch=?",(d,)).fetchone() is not None,
                    "missing native in-flight marker")
            return self.row(d)
        # TIMESTAMP END 2026-12-24T22:16:51-05:00 | REVISION R000164
        self.db.execute("UPDATE bound_jobs SET state='REVIEW',receipt=? WHERE dispatch=? AND state='BURNED'",(receipt,d))
        require(self.row(d)["state"]=="REVIEW","result held for reconciliation")
        return self.row(d)

# TIMESTAMP END 2026-12-24T14:10:46-05:00 | REVISION R000075
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
