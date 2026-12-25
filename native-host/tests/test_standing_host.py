# TIMESTAMP START 2026-12-24T21:02:02-05:00 | REVISION R000152
import json,os,pathlib,sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"receiver"))
import standing_host as sh

@unittest.skipUnless(os.name=="posix","POSIX host-side staging only")
class HostStanding(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=pathlib.Path(self.tmp.name)
  self.binding=sh.RuntimeBinding("/trusted/python","/trusted/source","fixture/local",12345,"a"*64,"b"*64,"synthetic-key")
  self.meta={"dispatch":"d"*64}
  self.spec={"engine":"Hermes llama.cpp","port":0,"model":"fixture/local","fingerprint":"a"*64,"root":"/trusted"}
  self.bridge=type("B",(),{"allowed":lambda _:True})()
 def runner(self,allowed=lambda *_:True,exclusive=True):
  return sh.managed_runner(self.spec,bridge=self.bridge,owner_allows=allowed,exclusive_worker=exclusive)
 def test_no_owner_no_probe(self):
  with patch.object(sh,"managed_probe") as p:
   with self.assertRaises(PermissionError):self.runner(lambda *_:False)({},self.meta,lambda *_:None)
   p.assert_not_called()
 def test_no_worker_no_runner(self):
  with self.assertRaises(PermissionError):self.runner(exclusive=False)
 def test_local_credential_one_shot(self):
  work=self.root/"private";work.mkdir(mode=0o700)
  p=work/sh.CONFIG
  sh.perm.new_file(p,json.dumps(dict(source="/trusted/source",model="fixture/local",port=12345,key="synthetic-key")).encode())
  self.assertEqual(sh.consume_config(work)["key"],"synthetic-key")
  self.assertFalse(p.exists())
  with self.assertRaises(FileNotFoundError):sh.consume_config(work)
 def test_configuration_link_refused(self):
  work=self.root/"private";work.mkdir(mode=0o700)
  p=work/"other";p.write_text("not a config")
  (work/sh.CONFIG).symlink_to(p)
  with self.assertRaises(OSError):sh.consume_config(work)
 def test_scope_rechecked_at_both_permit_boundaries(self):
  self.calls=[];self.probes=0
  def fake_pipe(argv,env,work,**kw):
   self.assertNotIn("synthetic-key",str(argv));self.assertNotIn("synthetic-key",str(env))
   self.assertEqual((work/sh.CONFIG).stat().st_mode&0o777,0o600)
   def native(item,meta,boundary):
    self.assertTrue(kw["keep_running"]())
    return boundary({"ready":"fixture"},lambda payload:self.calls.append(payload) or b"fixture")
   return native
  with patch.object(sh.perm,"STATE",self.root),patch.object(sh,"managed_probe",return_value=self.binding) as p,patch.object(sh,"pipe_runner",side_effect=fake_pipe):
   out=self.runner()({},self.meta,lambda frame,send:send(b"permit"))
   self.assertEqual(out,b"fixture");self.assertEqual(self.calls,[b"permit"]);self.assertEqual(p.call_count,4)
 def test_runtime_change_after_burn_refuses_permit(self):
  drift=sh.RuntimeBinding(self.binding.python,self.binding.source,self.binding.model,self.binding.port,self.binding.fingerprint,"c"*64,self.binding.key)
  effects=[]
  def fake_pipe(*a,**k):return lambda item,meta,boundary:boundary({},lambda payload:effects.append(payload))
  with patch.object(sh.perm,"STATE",self.root),patch.object(sh,"managed_probe",side_effect=[self.binding,self.binding,drift]),patch.object(sh,"pipe_runner",side_effect=fake_pipe):
   with self.assertRaises(PermissionError):self.runner()({},self.meta,lambda frame,send:send(b"permit"))
  self.assertEqual(effects,[])
 def test_nonmanaged_route_refused(self):
  with self.assertRaises(PermissionError):sh.managed_probe(dict(self.spec,engine="Ollama",port=12345))
if __name__=="__main__":unittest.main()
# TIMESTAMP END 2026-12-24T21:02:02-05:00 | REVISION R000152
