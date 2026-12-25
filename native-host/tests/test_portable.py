# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
"""Portable receiver tests with separate settings, mock local catalogs and synthetic text."""
import contextlib
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"server"),str(ROOT/"receiver")]
import server
import permissions_local as p
import host
import local_model as lm
import portable
import private_jobs as jobs

NAME="example/local-chat-17"
class Simulated(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def reply(self,data):
        raw=data if isinstance(data,bytes) else json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-type","text/event-stream" if isinstance(data,bytes) else "application/json")
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        if self.path=="/api/tags":
            return self.reply(dict(models=[dict(name="fixture:latest",digest=self.server.digest),
                         dict(name="remote:cloud",digest="unused"),dict(name="routed",remote_host="example",digest="abc")]))
        if self.path=="/v1/models":
            return self.reply(dict(data=[dict(id=m,owned_by="local") for m in self.server.models]))
        self.send_error(404)
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path=="/api/show":
            return self.reply(self.server.detail)
        if self.path!="/v1/chat/completions":
            return self.send_error(404)
        self.server.requests.append(data)
        def event(part,stop=None):
            msg=dict(id="chatcmpl-example",object="chat.completion.chunk",created=int(time.time()),
                     model=self.server.response_model,choices=[dict(index=0,delta=part,finish_reason=stop)])
            return ("data: "+json.dumps(msg)+"\n\n").encode()
        if data.get("stream"):
            self.reply(event({"role":"assistant","content":"A39"})+event({},"stop")+b"data: [DONE]\n\n")
        else:
            self.reply(dict(id="chatcmpl-example",object="chat.completion",model=self.server.response_model,
                choices=[dict(index=0,message=dict(role="assistant",content="A39"),finish_reason="stop")]))

class Portable(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=home=Path(tmp.name)
        replacement=patch.multiple(p,HOME=home,STATE=home/".local/share/hermes-local-jobs",
                                   HELPER=home/".local/bin/hermes-handoff")
        replacement.start()
        self.addCleanup(replacement.stop)
        self.h=HTTPServer(("127.0.0.1",0),Simulated)
        self.h.models=[NAME,"other:cloud"]
        self.h.response_model=NAME
        self.h.requests=[]
        self.h.digest="12"
        self.h.detail=dict(model_info={"test":1},capabilities=["completion"])
        self.port=self.h.server_port
        th=threading.Thread(target=self.h.serve_forever,args=(0.05,),daemon=True)
        th.start()
        self.addCleanup(self.h.server_close)
        self.addCleanup(self.h.shutdown)
        self.root=home/"payload"
        self.src=self.root/"hermes-agent"
        (self.src/"hermes_cli").mkdir(parents=True)
        (self.src/"run_agent.py").touch()
        self.python=self.root/("venv/Scripts/python.exe" if host.WIN else "venv/bin/python3")
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        self.item=dict(kind="extract",text="Lot A39.",task="Return the lot ID only.")
        self.rid="d"*32
    def save(self):
        with patch.object(lm,"launch",return_value={"ready":True}):
            return lm.configure("Other local",self.port,NAME,self.root,True)
    def test_installation_layouts(self):
        self.assertEqual(lm.installation(self.root)["python"],str(self.python))
        with patch.object(host,"WIN",True):
            file=self.root/"venv/Scripts/python.exe"
            file.parent.mkdir(exist_ok=True)
            file.touch()
            self.assertEqual(lm.installation(self.root)["python"],str(file))
        self.assertRaises(p.UserError,lm.installation,self.home/"missing")
    def test_windows_environment_and_ssh(self):
        with patch.dict(os.environ,{"SystemRoot":"C:/Windows","API_KEY":"secret","HTTPS_PROXY":"example"}),patch.object(host,"WIN",True):
            env=host.environment(self.home,self.home)
            self.assertEqual(env["USERPROFILE"],str(self.home))
            self.assertNotIn("API_KEY",env)
            self.assertNotIn("HTTPS_PROXY",env)
            self.assertTrue(host.ssh_binary("ssh").replace("\\","/").endswith("/System32/OpenSSH/ssh.exe"))
            with patch.object(sys,"version_info",(3,12)):
                self.assertRaises(OSError,host.check_windows)
    def test_posix_installation_and_display(self):
        with patch.dict(os.environ,{"DISPLAY":":23","HTTPS_PROXY":"example"}),patch.object(host,"WIN",False):
            self.assertNotIn("DISPLAY",host.environment(self.home))
            gui=host.environment(self.home,desktop=True)
            self.assertEqual(gui["DISPLAY"],":23")
            self.assertNotIn("HTTPS_PROXY",gui)
            self.assertEqual(host.ssh_binary("ssh"),"/usr/bin/ssh")
            base=self.home/".hermes/hermes-agent"
            (base/"hermes_cli").mkdir(parents=True)
            (base/"run_agent.py").touch()
            (base/"venv/bin").mkdir(parents=True)
            (base/"venv/bin/python3").touch()
            self.assertEqual(lm.installation()["root"],str(base))
    def test_numeric_port_and_loopback_only(self):
        for bad in (None,"11434","https://example.org",True,-1,22,65536):
            self.assertRaises(p.UserError,lm.engine_port,"Ollama",bad)
        self.assertRaises(p.UserError,lm.engine_port,"unknown",8000)
        for name in ("cloud:latest","remote/test","https://example.org","../abc","test\nbad"):
            self.assertFalse(lm.valid(name))
        self.assertRaises(p.UserError,lm.query,self.port,"/invalid")
        self.assertRaises(p.UserError,lm.endpoint,"Hermes llama.cpp",1234)
    def test_model_catalogs(self):
        for engine in ("LM Studio","llama.cpp","Other local"):
            self.assertEqual(list(lm.catalog(engine,self.port)),[NAME])
        self.assertEqual(list(lm.catalog("Ollama",self.port)),["fixture:latest"])
        self.assertTrue(lm.selected("Ollama",self.port,"fixture:latest"))
        self.h.detail.update(remote_host="unapproved")
        self.assertRaises(p.UserError,lm.selected,"Ollama",self.port,"fixture:latest")
        self.assertEqual(self.h.requests,[])
    def test_dependencies_and_approval(self):
        self.assertFalse(lm.config_path().exists())
        self.assertRaises(p.UserError,lm.configure,"Other local",self.port,NAME,self.root,False)
        self.assertRaises(p.UserError,lm.configure,"Other local",self.port,"absent",self.root,True)
        p.HELPER.parent.mkdir(parents=True)
        p.HELPER.touch()
        self.assertRaises(p.UserError,self.save)
        self.assertRaises(p.UserError,portable.serve)
        self.assertFalse(lm.config_path().exists())
    def test_digest_change_refused(self):
        with patch.object(lm,"launch",return_value={"ready":True}):
            spec=lm.configure("Ollama",self.port,"fixture:latest",self.root,True)
        self.h.digest="different-artifact"
        self.assertRaises(p.UserError,lm.check,spec)
        self.assertRaises(p.UserError,lm.launch,spec,self.item)
    def test_config_revokes_and_no_substitution(self):
        p.owner_change("text",True)
        spec=self.save()
        with p.locked() as cfg:
            self.assertFalse(cfg["text"])
        self.assertEqual(lm.config(),spec)
        self.h.models=["other"]
        self.assertRaises(p.UserError,lm.check,spec)
        self.assertRaises(p.UserError,lm.launch,spec,self.item)
        self.assertEqual(self.h.requests,[])
    def test_no_model_override_from_caller(self):
        for key in ("model","url","python","engine","endpoint","port","root"):
            r=server.message(dict(method="tools/call",params={"name":"hermes_submit_text",
                "arguments":dict(self.item,request_id=self.rid,**{key:"test"})}))
            self.assertTrue(r["isError"])
    def test_worker_lease_and_offline(self):
        spec=self.save()
        with portable.lease():
            self.assertTrue(portable.active())
            with self.assertRaises(p.UserError):
                self.save()
        self.assertFalse(portable.active())
        self.assertFalse(server.queue()["worker"])
        p.owner_change("text",True)
        self.assertRaises(p.UserError,server.submit,**self.item,request_id=self.rid)
        self.assertEqual(self.h.requests,[])
    def test_portable_receipts_and_revocation(self):
        spec=self.save()
        p.owner_change("text",True)
        w=portable.w
        with portable.lease(),patch.multiple(w,ROOT=p.STATE,DB=None,MODEL=NAME,PORTABLE=None,
                                             PLUGIN_STATE=p.STATE,worker_thread=None,create=True):
            portable.bind(spec,True)
            w.connection()
            self.addCleanup(w.DB.close)
            first=server.submit(**self.item,request_id=self.rid)
            self.assertEqual(first["state"],"queued")
            p.owner_change("text",False)
            p.owner_change("text",True)
            w.tick()
            self.assertEqual(server.result(self.rid)["state"],"blocked")
            self.assertEqual(self.h.requests,[])
            sender=jobs.public_key("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
            peer=jobs.incoming("Test",sender,"10.1.1.3",["extract"],40,True)
            req=dict(op="submit",request_id="c"*32,text="A39",kind="extract")
            def receive(data):
                return jobs.receive(peer,"10.1.1.3",data,server.queue,server.helper)
            self.assertEqual(receive(req)["state"],"queued")
            with patch.object(lm,"launch",return_value=dict(model=NAME,text="A39",tools=0)):
                w.tick()
            self.assertEqual(receive(dict(op="result",request_id="c"*32))["unverified_output"],"A39")
            self.assertEqual(receive(dict(op="ack",request_id="c"*32))["state"],"reviewed")
            jobs.disable("incoming",peer)
            self.assertRaises(p.UserError,receive,dict(op="status"))
    # TIMESTAMP START 2026-12-24T19:09:06-05:00 | REVISION R000130
    def test_isolated_home_requires_canonical_work_and_exact_child(self):
        import inference
        real=self.home/"isolated-test"
        real.mkdir()
        alias=self.home/"isolated-alias"
        try:
            alias.symlink_to(real,target_is_directory=True)
        except OSError:
            alias=real/".."/real.name
        with patch.object(inference.Path,"cwd",return_value=alias),patch.object(inference.Path,"home",return_value=real):
            with patch.dict(os.environ,{"HERMES_HOME":str(real/"hermes")}):
                inference.require_isolated_home()
            with patch.dict(os.environ,{"HERMES_HOME":str(real.parent/"hermes")}):
                self.assertRaises(RuntimeError,inference.require_isolated_home)
        with patch.object(inference.Path,"cwd",return_value=real),patch.object(inference.Path,"home",return_value=real.parent):
            with patch.dict(os.environ,{"HERMES_HOME":str(real/"hermes")}):
                self.assertRaises(RuntimeError,inference.require_isolated_home)
    # TIMESTAMP END 2026-12-24T19:09:06-05:00 | REVISION R000130
    @unittest.skipUnless(os.environ.get("HLJ_TEST_HERMES_ROOT"),"Optional test with installed Hermes and simulated inference")
    def test_installed_agent_foreground(self):
        root=os.environ["HLJ_TEST_HERMES_ROOT"]
        # TIMESTAMP START 2026-12-24T18:42:38-05:00 | REVISION R000124
        native_run=subprocess.run
        def observed_run(argv,*args,**kwargs):
            result=native_run(argv,*args,**kwargs)
            if os.name=="nt" and str(argv[-1]).endswith("inference.py") and result.returncode:
                # Only this synthetic fixture, no private model input or raw stderr.
                diagnostic=result.stderr.decode("utf-8",errors="replace").lower()
                labels=[name for name,probe in (
                    ("python-location","no python at"),
                    ("launcher","unable to create process"),
                    ("missing-executable","failed to locate"),
                    ("access","access is denied"),
                    ("dll","dll"),
                    ("python-init","fatal python error"),
                    ("module","modulenotfounderror"),
                    ("venv","virtual environment"),
                    ("permission","permissionerror"),
                ) if probe in diagnostic]
                exact=kwargs.get("env",{})
                for label,exe in (("venv",argv[0]),("base",sys.executable)):
                    version=native_run([exe,"-IB","-V"],env=exact,cwd=kwargs["cwd"],
                                       capture_output=True,timeout=15)
                    print("Synthetic interpreter probe",label,version.returncode,
                          b"Python" in version.stdout or b"Python" in version.stderr,flush=True)
                print("Synthetic readiness exit:",result.returncode,
                      "stdout bytes:",len(result.stdout),"stderr bytes:",len(result.stderr),
                      labels or ["other"],flush=True)
            # TIMESTAMP START 2026-12-24T19:03:35-05:00 | REVISION R000128
            if os.name=="nt" and str(argv[-1]).endswith("inference.py") and not result.returncode:
                try:
                    payload=json.loads(result.stdout)
                    inputs=json.loads(kwargs["input"])
                except (ValueError,KeyError,TypeError):
                    payload,inputs={},{}
                if inputs.get("job","not-readiness") is None and payload.get("ready") is not True:
                    # Only synthetic readiness, never an actual task or credential.
                    # Reproduce with the same isolated environment, and emit bounded exception/frame metadata.
                    probe_code = r"""import contextlib,json,os,re,runpy,sys,traceback
from pathlib import Path
payload=json.load(sys.stdin.buffer)
report={"home_matches_cwd":Path.home().resolve()==Path.cwd(),"hermes_home_matches":Path(os.environ["HERMES_HOME"]).resolve()==Path.cwd()/"hermes"}
with contextlib.redirect_stdout(sys.stderr):
    try:
        module=runpy.run_path(sys.argv[1],run_name="compatibility_probe")
        report["ready"]=module["main"](payload).get("ready") is True
    except BaseException as exc:
        report["error_type"]=type(exc).__name__
        name=getattr(exc,"name",None)
        if type(name) is str and re.fullmatch(r"[A-Za-z0-9_.]{1,120}",name): report["module"]=name
        report["frames"]=[(Path(f.filename).name,f.lineno,f.name) for f in traceback.extract_tb(exc.__traceback__)[-8:]]
print(json.dumps(report))"""
                    diagnostic=native_run([argv[0],"-IB","-c",probe_code,argv[-1]],cwd=kwargs["cwd"],
                                          env=kwargs["env"],input=kwargs["input"],capture_output=True,timeout=40)
                    try:
                        safe=json.loads(diagnostic.stdout)
                    except ValueError:
                        safe={"probe_returncode":diagnostic.returncode,"stdout_bytes":len(diagnostic.stdout)}
                    print("Synthetic isolated readiness diagnostic",json.dumps(safe),flush=True)
            # TIMESTAMP END 2026-12-24T19:03:35-05:00 | REVISION R000128
            return result
        with patch.object(lm.subprocess,"run",side_effect=observed_run):
            lm.configure("Other local",self.port,NAME,root,True)
        # TIMESTAMP END 2026-12-24T18:42:38-05:00 | REVISION R000124
        env=host.environment(self.home,self.home)
        child=subprocess.Popen([sys.executable,"-IB","-c",
             "import sys;sys.path.insert(0,sys.argv[1]);import portable;portable.serve()",str(ROOT/"receiver")],
             env=env,cwd=self.home,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            limit=time.monotonic()+80
            while time.monotonic()<limit and not (p.STATE/"portable-queue/jobs.sqlite3").exists():
                if child.poll() is not None:
                    self.fail("Worker exited before creating an isolated queue")
                time.sleep(.2)
            p.owner_change("text",True)
            self.assertTrue(server.queue()["worker"])
            r=server.submit(**self.item,request_id=self.rid)
            self.assertEqual(r["state"],"queued")
            limit=time.monotonic()+90
            while time.monotonic()<limit:
                item=server.result(self.rid)
                if item["state"] not in ("running","queued"):
                    break
                time.sleep(.4)
            self.assertEqual(item["state"],"review",str(item.get("reason")))
            answer=item["unverified_output"]
            self.assertEqual((answer["model"],answer["text"],answer["tools"]),(NAME,"A39",0))
            self.assertEqual(len(self.h.requests),1)
            self.assertFalse(self.h.requests[0].get("tools"))
            self.assertEqual(self.h.requests[0]["model"],NAME)
            self.assertEqual(server.helper("ack",r["job_id"])["state"],"reviewed")
        finally:
            child.terminate()
            child.communicate(timeout=8)

if __name__=="__main__":
    unittest.main()
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
