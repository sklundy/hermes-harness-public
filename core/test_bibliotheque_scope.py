# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
import os
# TIMESTAMP START 2026-12-24T12:23:30-05:00 | REVISION R000054
import hashlib
import pathlib
import tempfile
import unittest
from broker import Refusal
from bibliotheque_scope import semantic_plan,invoke_semantic

@unittest.skipUnless(os.name=='posix','native Windows adapter not yet verified')
class Scope(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=pathlib.Path(self.temp.name).resolve()
        self.raw=b"authorized source"
        self.sha=hashlib.sha256(self.raw).hexdigest()
        self.plan=semantic_plan("a"*64,[self.sha],"search")
        self.writes=[]
    def tearDown(self):self.temp.cleanup()
    def add(self,root,text):
        self.writes.append((root,text))
        return {"uri":"note://local/one","rows":1}
    def run_plan(self,plan=None,**kw):
        p=plan or self.plan
        opts=dict(verify_live_lease=lambda f:True,verify_local_isolation=lambda:True,
                  add_note=self.add,search_notes=lambda r,q,k:[{"uri":"note://local/one","snippet":"authorized","thumb":"forbidden"}])
        opts.update(kw)
        return invoke_semantic(p,p.fingerprint,[self.raw],self.base,**opts)
    def test_minimal_and_unique_job_root(self):
        out=self.run_plan()
        self.assertEqual(out["hits"],[{"source_sha256":self.sha,"snippet":"authorized"}])
        self.assertEqual(self.writes[0][0],self.base/("a"*64))
        with self.assertRaises(Refusal):self.run_plan()
        p=semantic_plan("b"*64,[self.sha],"other")
        self.run_plan(p)
        self.assertNotEqual(self.writes[0][0],self.writes[1][0])
    def test_invalid_hash_and_query(self):
        for d,src,q in (("bad",[self.sha],"search"),("a"*64,[],"search"),("a"*64,["bad"],"q"),
                        ("a"*64,[self.sha]*2,"q"),("a"*64,[self.sha]," "),("a"*64,[self.sha],"x\ny")):
            with self.assertRaises(Refusal):semantic_plan(d,src,q)
    def test_stale_lease_and_isolation_never_write(self):
        for key in ("verify_live_lease","verify_local_isolation"):
            with self.assertRaises(Refusal):self.run_plan(**{key:lambda *a:False})
            self.assertFalse(self.writes)
    def test_input_bytes_bound(self):
        with self.assertRaises(Refusal):
            invoke_semantic(self.plan,self.plan.fingerprint,[b"other"],self.base,
                            verify_live_lease=lambda f:True,verify_local_isolation=lambda:True,
                            add_note=lambda *a:self.fail("write"),search_notes=lambda *a:self.fail("search"))
    def test_symlink_or_preexisting_root_refused(self):
        (self.base/("a"*64)).symlink_to(self.base)
        with self.assertRaises(Refusal):self.run_plan()
        self.assertFalse(self.writes)
    def test_cross_corpus_uri_refused(self):
        with self.assertRaises(Refusal):
            self.run_plan(search_notes=lambda *a:[{"uri":"note://local/other","snippet":"other data"}])
    def test_unknown_index_receipt_refused(self):
        with self.assertRaises(Refusal):
            self.run_plan(add_note=lambda *a:{"uri":"file:///secret","rows":1})
    def test_revocation_before_search(self):
        q=iter([True,True,False])
        with self.assertRaises(Refusal):
            self.run_plan(verify_live_lease=lambda *a:next(q),search_notes=lambda *a:self.fail("search after stop"))
    def test_corrupt_result_counts(self):
        with self.assertRaises(Refusal):
            self.run_plan(search_notes=lambda *a:[{"uri":"note://local/one","snippet":"x"}]*6)
    def test_plan_bound_to_order_and_dispatch(self):
        second="b"*64
        a=semantic_plan("a"*64,[self.sha,second],"q")
        b=semantic_plan("a"*64,[second,self.sha],"q")
        c=semantic_plan("b"*64,[self.sha,second],"q")
        self.assertNotEqual(a.fingerprint,b.fingerprint)
        self.assertNotEqual(a.fingerprint,c.fingerprint)

if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T12:23:30-05:00 | REVISION R000054
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
