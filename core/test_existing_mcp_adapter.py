# TIMESTAMP START 2026-12-24T17:28:38-05:00 | REVISION R000112
import json,tempfile,unittest
from pathlib import Path
from existing_mcp_adapter import ExistingQueue

D="a"*64;S="b"*64;J="c"*20;MODEL="fixture"
class Host:
    def __init__(self):self.enabled=True;self.host=True;self.calls=[];self.fail=False;self.item=None;self.wrong=False
    def call(self,name,args):
        self.calls.append((name,args))
        if name=="hermes_queue_status":
            d={"queue_responded":True,"permissions":{"text":self.enabled,"chars":100},
               "queue":{"model":MODEL,"worker":True,"paused":False}}
        elif name=="hermes_submit_text":
            self.item=args
            if self.fail:raise TimeoutError("uncertain")
            d={"request_id":args["request_id"],"state":"queued","job_id":J}
        elif name=="hermes_job_result":
            if self.item and args["request_id"]==self.item["request_id"]:
                d={"id":("d"*20 if self.wrong else J),"state":"review","attempts":1,
                    "unverified_output":{"model":MODEL,"tools":0,"text":"fixture result"}}
            else:d={"state":"submission_unconfirmed","request_id":args["request_id"]}
        else: raise AssertionError("unexpected tool")
        return {"isError":False,"content":[{"type":"text","text":json.dumps(d)}]}
class ExistingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.h=Host();self.now=100.;self.path=Path(self.temp.name)/"db";self.q=self.make();self.addCleanup(self.q.close)
    def make(self):return ExistingQueue(self.path,call_tool=self.h.call,verify_host=lambda:self.h.host,
                                       expected_model=MODEL,clock=lambda:self.now)
    def submit(self,**kw):
        args=dict(dispatch=D,scope=S,kind="classify",task="Classify text",text="fixture",expires=200.,
                  verify_authority=lambda *_:True,allow_native_retry=True)
        args.update(kw);return self.q.submit(**args)
    def poll(self,q=None):return (q or self.q).poll(dispatch=D,scope=S,verify_read=lambda *_:True)
    def test_permission_off_no_submit(self):
        self.h.enabled=False
        self.assertEqual(self.submit()["state"],"OWNER_TEXT_PERMISSION_OFF")
        self.assertEqual([n for n,_ in self.h.calls],["hermes_queue_status"])
    def test_normal_result_and_independent_review(self):
        a=self.submit();self.assertEqual(a["state"],"queued")
        b=self.poll();self.assertEqual(b["state"],"review")
        with self.assertRaises(ValueError):self.q.review(dispatch=D,scope=S,result_digest=b["result_digest"],verify_result=lambda *_:False)
        self.assertEqual(self.q.review(dispatch=D,scope=S,result_digest=b["result_digest"],verify_result=lambda *_:True),"reviewed_locally")
        self.assertEqual(self.poll()["state"],"reviewed_locally")
    def test_uncertain_no_repost_after_restart(self):
        self.h.fail=True;a=self.submit()
        self.assertEqual(a["state"],"submission_unconfirmed")
        q=self.make()
        try:
            b=q.submit(dispatch=D,scope=S,kind="classify",task="Classify text",text="fixture",expires=200.,
                       verify_authority=lambda *_:True,allow_native_retry=True)
            self.assertEqual(a["request_id"],b["request_id"])
            self.assertEqual(self.poll(q)["request_id"],a["request_id"])
        finally:q.close()
        self.assertEqual(sum(n=="hermes_submit_text" for n,_ in self.h.calls),1)
    def test_reuse_changed_text_refused(self):
        self.submit()
        with self.assertRaises(ValueError):self.submit(text="changed")
    def test_wrong_native_receipt_refused(self):
        self.submit();self.h.wrong=True
        with self.assertRaises(ValueError):self.poll()
    def test_no_standing_retry_bypass(self):
        with self.assertRaises(ValueError):self.submit(allow_native_retry=False)
        self.assertFalse(self.h.calls)
    def test_revoked_permission_quarantines_before_result(self):
        self.submit();self.h.enabled=False
        b=self.poll();self.assertEqual(b["state"],"quarantined_revoked")
        self.assertNotIn("unverified_output",b)
        self.assertFalse(any(n=="hermes_job_result" for n,_ in self.h.calls))
    def test_late_result_does_not_become_live_review(self):
        self.submit()
        before=self.q.call_tool
        def late(name,args):
            d=before(name,args)
            if name=="hermes_job_result":self.now=201.
            return d
        self.q.call_tool=late
        b=self.poll();self.assertEqual(b["state"],"late_result_expired")
        self.assertNotIn("unverified_output",b)
    def test_expired_unreviewed_no_fetch(self):
        self.submit();self.now=201.
        self.assertEqual(self.poll()["state"],"expired_unreviewed")
    def test_review_after_expiry_refused_and_attempt_count_preserved(self):
        self.submit();b=self.poll();self.assertEqual(b["native_attempts"],1)
        self.assertEqual(b["retry_policy"],"ORDINARY_MAX_2")
        self.now=201.
        with self.assertRaises(ValueError):
            self.q.review(dispatch=D,scope=S,result_digest=b["result_digest"],verify_result=lambda *_:True)
    def test_untrusted_host_denied(self):
        self.h.host=False
        with self.assertRaises(ValueError):self.submit()
        self.assertFalse(self.h.calls)
# TIMESTAMP END 2026-12-24T17:28:38-05:00 | REVISION R000112
