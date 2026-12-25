# TIMESTAMP START 2026-12-24T16:29:36-05:00 | REVISION R000103
import json,time,unittest,os,subprocess,sys
from backend_contract import standing_barrier
class PermitTests(unittest.TestCase):
    def test_valid_one_shot_fixture(self):
        frames=[];m={"dispatch":"a"*64,"payload_sha":"b"*64,"epoch":1,"expires":time.time()+5}
        standing_barrier(m,emit=frames.append,readline=lambda _:json.dumps({k:v for k,v in frames[0].items() if k!="standing_ready"}|{"permit":"invoke"}))
        self.assertEqual(len(frames),1)
    def test_bad_permits(self):
        m={"dispatch":"a"*64,"payload_sha":"b"*64,"epoch":1,"expires":time.time()+5}
        for p in ('{}','{"permit":"invoke","permit":"invoke"}','x'*8193):
            with self.assertRaises((ValueError,RuntimeError)):standing_barrier(m,emit=lambda _:None,readline=lambda _:p)
    @unittest.skipUnless(os.name=="posix","native POSIX permit fixture")
    def test_partial_permit_times_out(self):
        child="import time;from backend_contract import standing_barrier;standing_barrier({'dispatch':'a'*64,'payload_sha':'b'*64,'epoch':1,'expires':time.time()+.4})"
        p=subprocess.Popen([sys.executable,'-c',child],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            self.assertIn(b"standing_ready",p.stdout.readline());p.stdin.write(b'{');p.stdin.flush()
            p.wait(timeout=3);self.assertNotEqual(p.returncode,0);self.assertIn(b"TimeoutError",p.stderr.read())
        finally:
            if p.poll() is None:p.kill();p.wait()
            for f in (p.stdin,p.stdout,p.stderr):f.close()
# TIMESTAMP END 2026-12-24T16:29:36-05:00 | REVISION R000103
# TIMESTAMP START 2026-12-24T16:29:36-05:00 | REVISION R000103
class ResultTests(unittest.TestCase):
    def test_model_type_and_byte_bound(self):
        from hermes_bound_bridge import parse_result
        from broker import Refusal
        for value in (False,0.0,None):
            with self.assertRaises(Refusal):parse_result(json.dumps({'model':'fixture','tools':value,'text':'ok'}).encode(),'fixture')
        for value in ('é'*1025,' '*2048+'x'):
            with self.assertRaises(Refusal):parse_result(json.dumps({'model':'fixture','tools':0,'text':value},ensure_ascii=False).encode(),'fixture')
        raw=json.dumps({'model':'fixture','tools':0,'text':'é'*1024},ensure_ascii=False).encode()
        self.assertEqual(json.loads(parse_result(raw,'fixture'))['text'],'é'*1024)
        with self.assertRaises(ValueError):parse_result(b'{"model":"fixture","tools":0,"text":"x","runtime":NaN}','fixture')
# TIMESTAMP END 2026-12-24T16:29:36-05:00 | REVISION R000103
