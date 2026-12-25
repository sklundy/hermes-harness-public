# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T14:10:46-05:00 | REVISION R000075
import tempfile,unittest,hashlib,sqlite3
from pathlib import Path
from standing_queue_gate import StandingQueueGate,Refusal
class BoundQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"queue.sqlite";self.d="a"*64;self.p=b"The flower blooms";self.now=100.;self.allowed=True;self.invocations=0;self.open()
    def open(self):self.g=StandingQueueGate(self.path,lambda f,p:self.allowed and p=="trusted",True,lambda:self.now)
    def tearDown(self):self.g.close();self.tmp.cleanup()
    def register(self,d=None,p=None):return self.g.register(d or self.d,p or self.p,1,1000,self.now,"trusted")
    def ready(self):
        self.register();return self.g.ready(self.d,self.p,self.now)
    def invoke(self,p):self.invocations+=1;return b"fake native receipt"
    def execute(self,c,**kw):return self.g.invoke_once(self.d,self.p,c["challenge"],self.now,kw.get("proof","trusted"),self.invoke)
    def test_single_invocation(self):
        c=self.ready();r=self.execute(c);self.assertEqual(r["state"],"REVIEW")
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,1);self.assertEqual(self.g.row(self.d)["state"],"REVIEW")
    def test_delayed_revoke(self):
        c=self.ready();self.allowed=False
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,0);self.assertEqual(self.g.row(self.d)["state"],"HELD_PROOF_UNAVAILABLE")
    def test_expired_challenge(self):
        # TIMESTAMP START 2026-12-24T15:10:47-05:00 | REVISION R000087
        c=self.ready();self.now+=91
        # TIMESTAMP END 2026-12-24T15:10:47-05:00 | REVISION R000087
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,0)
    # TIMESTAMP START 2026-12-24T15:10:47-05:00 | REVISION R000087
    def test_slow_ready_wait_not_execution_timeout(self):
        c=self.ready();self.now+=40
        # A fresh verifier acts at execution (not cached from creation).
        seen=[];self.g.verify=lambda f,p:seen.append((f["phase"],self.now)) or True
        self.assertEqual(self.execute(c)["state"],"REVIEW")
        self.assertEqual([x[0] for x in seen],["first-inference","final-egress"]);self.assertEqual(self.invocations,1)
    def test_delayed_anchor_never_replays_if_window_expired(self):
        c=self.ready()
        def verify(f,p):
            if f["phase"]=="final-egress":self.now+=91
            return True
        self.g.verify=verify
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,0);self.assertEqual(self.g.row(self.d)["state"],"HELD_EXPIRED_OR_DRIFT")
        with self.assertRaises(Refusal):self.execute(c)
    # TIMESTAMP END 2026-12-24T15:10:47-05:00 | REVISION R000087
    def test_restart_ready_no_retry(self):
        c=self.ready();self.g.close();self.open()
        self.assertEqual(self.g.row(self.d)["state"],"FAILED_AMBIGUOUS_RESTART")
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,0)
    def test_restart_burned_no_retry(self):
        c=self.ready();self.g.db.execute("UPDATE bound_jobs SET state='BURNED' WHERE dispatch=?",(self.d,))
        self.g.close();self.open();self.assertEqual(self.g.row(self.d)["state"],"FAILED_AMBIGUOUS_RESTART")
        with self.assertRaises(Refusal):self.g.ready(self.d,self.p,self.now)
    def test_dispatch_content_collision(self):
        r=self.register();normal_id=hashlib.sha256(self.p).hexdigest()[:20]
        self.assertNotEqual(r["job_id"],normal_id)
        self.assertEqual(self.register()["job_id"],r["job_id"])
        with self.assertRaises(Refusal):self.register(p=b"different bytes")
        self.g.hold(self.d,"HELD_CANCELLED")
        self.assertNotEqual(self.register(d="b"*64)["job_id"],r["job_id"])
    def test_unavailable_proof(self):
        c=self.ready();self.g.verify=lambda f,p:(_ for _ in ()).throw(OSError("offline"))
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,0)
    def test_callback_failure_ambiguous(self):
        c=self.ready()
        def bad(p):self.invocations+=1;raise OSError("synthetic effect unclear")
        with self.assertRaises(OSError):self.g.invoke_once(self.d,self.p,c["challenge"],self.now,"trusted",bad)
        self.assertEqual(self.g.row(self.d)["state"],"HELD_AMBIGUOUS")
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,1)
    def test_one_active_and_ordinary_table_unchanged(self):
        self.g.db.execute("CREATE TABLE jobs(id TEXT PRIMARY KEY,state TEXT)");self.g.db.execute("INSERT INTO jobs VALUES('normal','queued')")
        self.register()
        with self.assertRaises(Refusal):self.register(d="b"*64)
        self.assertEqual(self.g.db.execute("SELECT * FROM jobs").fetchall(),[("normal","queued")])
    def test_rollback_and_payload_drift(self):
        self.register()
        with self.assertRaises(Refusal):self.g.ready(self.d,b"wrong",self.now)
        self.assertEqual(self.g.row(self.d)["state"],"HELD_EXPIRED_OR_DRIFT")
        self.now-=1
        with self.assertRaises(Refusal):self.register(d="b"*64)

    def test_proof_callback_expires(self):
        c=self.ready()
        # TIMESTAMP START 2026-12-24T15:10:47-05:00 | REVISION R000087
        def slow(f,p):self.now+=91;return True
        # TIMESTAMP END 2026-12-24T15:10:47-05:00 | REVISION R000087
        self.g.verify=slow
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,0)
    def test_final_egress_revoked(self):
        c=self.ready()
        self.g.verify=lambda f,p:f["phase"]!="final-egress"
        with self.assertRaises(Refusal):self.execute(c)
        self.assertEqual(self.invocations,0)
        self.assertEqual(self.g.row(self.d)["state"],"HELD_EXPIRED_OR_DRIFT")
    def test_actual_process_exit_after_burn(self):
        import subprocess,sys
        self.g.close()
        # Child process deliberately exits from the synthetic inference callback.
        # The real durable BURNED state must not be reconstructed as permission.
        child=("import os,sys; from standing_queue_gate import StandingQueueGate; "
            "g=StandingQueueGate(sys.argv[1],lambda f,p:True,True,lambda:100.); "
            "d='c'*64; p=b'bounded synthetic input'; "
            "g.register(d,p,1,1000,100.,'fixture'); c=g.ready(d,p,100.); "
            "g.invoke_once(d,p,c['challenge'],100.,'fixture',lambda _:os._exit(73))")
        result=subprocess.run([sys.executable,"-c",child,str(self.path)],timeout=15,capture_output=True)
        self.assertEqual(result.returncode,73,result.stderr)
        db=sqlite3.connect(self.path); self.assertEqual(db.execute("SELECT state FROM bound_jobs WHERE dispatch=?",("c"*64,)).fetchone()[0],"BURNED");db.close()
        self.open()
        self.assertEqual(self.g.row("c"*64)["state"],"FAILED_AMBIGUOUS_RESTART")
        with self.assertRaises(Refusal):self.g.ready("c"*64,b"bounded synthetic input",self.now)
# TIMESTAMP END 2026-12-24T14:10:46-05:00 | REVISION R000075
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
