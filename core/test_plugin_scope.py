# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T11:55:28-05:00 | REVISION R000053
import json
import unittest
from broker import Refusal
from plugin_scope import exact_plan,invoke_exact,reduce_result

class SourcebookScope(unittest.TestCase):
    def setUp(self):
        self.nb="nb_1234567890"
        self.sid="s_1234567890"
        self.other="s_abcdef1234"
        self.src=[{"id":self.sid,"sha256":"a"*64}]
        self.plan=exact_plan(self.nb,self.src,"canary")
        self.result={"mode":"exact","query":"canary","sources_scanned":1,"total_hits":1,
                     "hits":[{"source_id":self.sid,"snippet":"canary","text":"full private chunk"}],
                     "by_source":[{"source_id":self.sid}]}
    def call(self,**overrides):
        kw=dict(verify_live_lease=lambda f:True,verify_isolated_pins=lambda s:True,
                native_dispatch=lambda name,args:json.dumps(self.result))
        kw.update(overrides)
        return invoke_exact(self.plan,self.plan.fingerprint,**kw)
    def test_minimal_scoped_output(self):
        received=[]
        out=self.call(native_dispatch=lambda n,a:received.append((n,a)) or json.dumps(self.result))
        self.assertEqual(received,[("sourcebook_search",self.plan.arguments)])
        self.assertEqual(out["hits"],[{"source_id":self.sid,"snippet":"canary"}])
        self.assertNotIn("full private chunk",json.dumps(out))
    def test_wildcards_unpinned_or_duplicate_sources_refused(self):
        for nb,src in (("all",self.src),(self.nb,[]),(self.nb,[{"id":"all","sha256":"a"*64}]),
                       (self.nb,[{"id":self.sid,"sha256":"bad"}]),(self.nb,self.src*2)):
            with self.assertRaises(Refusal):exact_plan(nb,src,"canary")
    def test_limited_query_and_result_count(self):
        for q,k in (("",5),("x"*201,5),(" x",5),("x\n",5),("x",True),("x",6)):
            with self.assertRaises(Refusal):exact_plan(self.nb,self.src,q,k)
    def test_parameters_bound(self):
        for p in (exact_plan(self.nb,self.src,"other"),exact_plan(self.nb,self.src,"canary",4),
                  exact_plan(self.nb,[{"id":self.sid,"sha256":"b"*64}],"canary")):
            self.assertNotEqual(self.plan.fingerprint,p.fingerprint)
            with self.assertRaises(Refusal):
                invoke_exact(p,self.plan.fingerprint,verify_live_lease=lambda f:True,
                             verify_isolated_pins=lambda s:True,native_dispatch=lambda *a:self.fail("dispatched"))
    def test_lease_and_source_must_be_live(self):
        for key in ("verify_live_lease","verify_isolated_pins"):
            with self.assertRaises(Refusal):
                self.call(**{key:lambda *a:False},native_dispatch=lambda *a:self.fail("dispatched"))
    def test_revocation_during_native_call(self):
        seq=iter([True,False])
        with self.assertRaises(Refusal):self.call(verify_live_lease=lambda _:next(seq))
    def test_outside_source_in_hits_or_summary_refused(self):
        for raw in (dict(self.result,hits=[{"source_id":self.other,"snippet":"private"}]),
                    dict(self.result,by_source=[{"source_id":self.other}])):
            with self.assertRaises(Refusal):reduce_result(self.plan,json.dumps(raw))
    def test_absent_source_or_wrong_mode_refused(self):
        for raw in (dict(self.result,sources_scanned=0),dict(self.result,mode="hybrid"),
                    dict(self.result,query="other"),dict(self.result,total_hits=2),{"error":"failure"}):
            with self.assertRaises(Refusal):reduce_result(self.plan,json.dumps(raw))
    def test_empty_results_are_valid(self):
        self.result.update(total_hits=0,hits=[],by_source=[])
        self.assertEqual(self.call()["hits"],[])
    def test_source_order_material(self):
        a=self.src+[{"id":self.other,"sha256":"b"*64}]
        self.assertNotEqual(exact_plan(self.nb,a,"canary").fingerprint,exact_plan(self.nb,a[::-1],"canary").fingerprint)

if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T11:55:28-05:00 | REVISION R000053
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
