# TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
"""Disposable owners, no production credentials. Optional SSH integration binds only loopback."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
import private_jobs as j
import server as g
import permissions_local as p
from test_worker import load_queue
try:
    import asyncssh
except ImportError:
    asyncssh=None

def keypair():
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"host"
        subprocess.run([j.KEYGEN,"-q","-N","","-t","ed25519","-f",str(path)],check=True)
        return j.public_key(path.with_suffix(".pub").read_text())

class Fixture:
    def setUp(self):
        self.original=p.HELPER
        temp=tempfile.TemporaryDirectory(dir='/private/tmp' if sys.platform=='darwin' else None)
        self.addCleanup(temp.cleanup)
        home=Path(temp.name)
        self.home=home
        self.registry=home/".hermes/gateway-connections.json"
        self.registry.parent.mkdir()
        self.machine=dict(id="abc",label="Test Mac",host="10.1.1.2",user="tester",
                          kind="ssh",port=2345,agentExec=False,keyPath="/unused")
        self.save_machine()
        ctx=patch.multiple(p,HOME=home,STATE=home/".local/share/hermes-local-jobs")
        ctx.start()
        self.addCleanup(ctx.stop)
        self.key=j.digest("abc")[:32]
        self.rid="8"*32
        self.source="10.1.1.8"
        self.kinds=["proofread","extract"]
        self.info=dict(peer_guard=1,worker=True,paused=False,model="test-only",reason="")
        self.helper=Mock(return_value={"state":"queued","kind":"extract"})
        self.request=dict(kind="extract",text="B17",request_id=self.rid,op="submit")

    def save_machine(self):
        p.atomic_json(self.registry,dict(connections=[dict(id="local",kind="local"),self.machine]))

    def pair(self,pin=None):
        self.client=j.make_identity(self.key)
        self.peer=j.incoming("Sender",self.client,self.source,self.kinds,120,True)
        self.pin=pin or keypair()
        j.outgoing(self.key,j.machines()[self.key],self.pin,self.kinds,100)
        p.owner_change("text",True)

    def receive(self,request):
        return j.receive(self.peer,self.source,request,lambda:self.info,self.helper)

class Access(Fixture,unittest.TestCase):
    def test_default_off_and_tools(self):
        self.assertEqual(j.available(),{"text_enabled":False,"paired":[],
            "notice":"Explicit destination only. Check receiver status before sending. No PDF transfer."})
        with self.assertRaises(p.UserError):j.route(self.key,"status")
        for name,args in (("hermes_private_submit",dict(machine=self.key,**self.request)),
                          ("hermes_private_status",dict(machine=self.key,host="8.8.8.8")),
                          ("hermes_private_machines",{"authorize":True})):
            self.assertTrue(g.message(dict(method="tools/call",params=dict(name=name,arguments=args)))["isError"])

    def test_private_numeric_addresses_only(self):
        for host in ["localhost","example.com","127.0.0.1","::1","::ffff:127.0.0.1","1.2.3.4",
                     "169.254.169.254","10.0.0.1%a","224.0.0.1","-F","https://10.0.0.1/"]:
            with self.assertRaises(p.UserError):j.private_ip(host)
        for host in ("192.168.1.3","172.20.1.2","10.2.3.4","100.74.0.1","fd12::3"):
            self.assertEqual(j.private_ip(host),host)

    def test_explicit_pins_and_restricted_command(self):
        self.pair()
        cmd=j.args(j.machines()[self.key])
        self.assertEqual(cmd[-1],j.COMMAND)
        self.assertIn("-oStrictHostKeyChecking=yes",cmd)
        self.assertIn("-oIdentityAgent=none",cmd)
        self.assertIn("-oClearAllForwardings=yes",cmd)
        self.assertNotIn("/unused",cmd)
        line=j.restricted_line(self.peer)
        self.assertTrue(line.startswith('restrict,from="10.1.1.8",command="'))
        self.assertIn("receive.py",line)
        self.assertNotIn("PRIVATE KEY",line)
        self.assertFalse((self.home/".ssh").exists())
        self.assertNotIn(self.machine["host"],json.dumps(j.available()))
        self.assertNotIn(self.client,json.dumps(j.available()))
        self.assertNotIn("agentExec",json.dumps(j.machines()))

    def test_fail_closed_changed_registry(self):
        self.pair()
        with patch.object(j,"exchange") as send:
            for host in ["192.168.1.55","8.8.8.8","-F","test.com"]:
                self.machine["host"]=host
                self.save_machine()
                with self.assertRaises(p.UserError):j.route(self.key,"status")
            self.registry.unlink()
            self.assertFalse(j.available()["paired"])
            send.assert_not_called()

    def test_sender_denied(self):
        self.pair()
        with patch.object(j,"exchange") as send:
            for kind,text in [("draft","hi"),("extract","x"*101),("extract","password: abcdefghijkl")]:
                with self.assertRaises(p.UserError):j.route(self.key,"submit",self.rid,kind,text)
            with self.assertRaises(p.UserError):j.route(self.key,"result",self.rid)
            j.disable("outgoing",self.key)
            with self.assertRaises(p.UserError):j.route(self.key,"submit",self.rid,"extract","hi")
            send.assert_not_called()

    def test_receiver_boundary(self):
        self.pair()
        for extra in ({"task":"Do something else"},{"path":"/tmp/a"},{"text":"x"*121},{"kind":"draft"},
                      {"op":"shell"},{"op":"ocr"},{"op":"list"},{"op":"retry"},{"peer":self.peer},
                      {"request_id":"not-valid"},{"text":"password: abcdefghijkl"}):
            with self.assertRaises(p.UserError):self.receive(dict(self.request,**extra))
        for who,source in ((self.peer,"10.1.1.4"),("a"*32,self.source)):
            with self.assertRaises(p.UserError):j.receive(who,source,self.request,lambda:self.info,self.helper)
        self.helper.assert_not_called()
        self.assertEqual(self.receive(self.request)["state"],"queued")
        body=json.loads(self.helper.call_args.kwargs["payload"])
        self.assertEqual(body["item"]["task"],j.TASKS["extract"])
        self.assertEqual(body["peer"],self.peer)
        j.disable("incoming",self.peer)
        with self.assertRaises(p.UserError):self.receive(self.request)

    def test_offline_scope_and_revocation_during_handshake(self):
        self.pair()
        for change in ({"peer_guard":0},{"reason":"missing model"},{"paused":True},{"worker":False}):
            with patch.dict(self.info,change):
                with self.assertRaises(p.UserError):self.receive(self.request)
        self.helper.assert_not_called()
        def revoke(*_):
            j.disable("outgoing",self.key)
            return {"kinds":self.kinds,"chars":100,"ready":True}
        with patch.object(j,"exchange",side_effect=revoke) as send:
            with self.assertRaises(p.UserError):j.route(self.key,"submit",self.rid,"extract","hi")
            send.assert_called_once()

    def test_uncertain_submission_and_binding(self):
        self.pair()
        def exchange(key,rule,req):
            if req["op"]=="status":return {"ready":True,"chars":100,"kinds":self.kinds}
            if req["op"]=="submit":raise p.UserError("timed out")
            return dict(state="review",request_id=self.rid)
        with patch.object(j,"exchange",side_effect=exchange) as send:
            with self.assertRaises(p.UserError):j.route(self.key,"submit",self.rid,"extract","hi")
            self.assertEqual(j.route(self.key,"submit",self.rid,"extract","hi")["state"],"review")
            self.assertEqual([call.args[2]["op"] for call in send.call_args_list],["status","submit","result"])
            with self.assertRaises(p.UserError):j.route(self.key,"submit",self.rid,"extract","changed")
            j.outgoing(self.key,j.machines()[self.key],keypair(),self.kinds,90)
            with self.assertRaises(p.UserError):j.route(self.key,"result",self.rid)

    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    @unittest.skipIf(os.name=="nt","Legacy Mac Unix-socket transport only. Portable tests use SQLite.")
    def test_real_receiver_with_disposable_queue(self):
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        import socketserver
        import threading
        import types
        self.pair()
        # Real forced-command script and Unix-socket transport with only inference stubbed.
        w=types.ModuleType("fixture_queue")
        script=g.HERE.parent/"receiver/worker.py"
        w.__file__=str(script)
        exec(compile(script.read_text(),str(script),"exec"),w.__dict__)
        w.ROOT=self.home/".local/share/hermes-handoff"
        w.ROOT.mkdir(mode=0o700)
        w.SOCK=w.ROOT/"queue.sock"
        w.PLUGIN_STATE=p.STATE
        w.connection()
        self.addCleanup(w.DB.close)
        w.worker_thread=Mock()
        w.worker_thread.is_alive.return_value=True
        w.plugin_info=lambda:dict(guard=1,peer_guard=1,checks={},reason="")
        w.ready=lambda:("",(None,None))
        w.run_job=Mock(return_value={"text":"B17","tools":0,"model":w.MODEL})
        def send(req):
            env=dict(HOME=str(self.home),SSH_ORIGINAL_COMMAND=j.COMMAND,SSH_CONNECTION=f"{self.source} 3200 10.1.1.2 22")
            resp=subprocess.run([sys.executable,"-IB",str(g.HERE/"receive.py"),self.peer],env=env,
                                input=json.dumps(req).encode()+b"\n",capture_output=True,timeout=12,check=True)
            return json.loads(resp.stdout)
        with socketserver.UnixStreamServer(str(w.SOCK),w.API) as server:
            w.SOCK.chmod(0o600)
            t=threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            try:
                self.assertTrue(send({"op":"status"})["ready"])
                self.assertEqual(send(self.request)["state"],"queued")
                w.tick()
                self.assertEqual(send({"op":"result","request_id":self.rid})["unverified_output"],"B17")
                self.assertEqual(send({"op":"ack","request_id":self.rid})["state"],"reviewed")
                j.disable("incoming",self.peer)
                self.assertEqual(send({"op":"status"})["error"],"declined")
            finally:
                server.shutdown()
                t.join(2)

    def test_forced_command_rejects_non_private_and_arbitrary_commands(self):
        for cmd,src in [("shell","10.1.1.1"),(j.COMMAND,"1.2.3.4")]:
            # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
            env=j.host.environment(self.home,self.home)
            env.update(SSH_ORIGINAL_COMMAND=cmd,SSH_CONNECTION=f"{src} 3200 192.168.1.10 22")
            # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
            r=subprocess.run([sys.executable,"-IB",str(g.HERE/"receive.py"),"a"*32],
                             env=env,input=b'{"op":"status"}\n',capture_output=True,check=True)
            self.assertEqual(json.loads(r.stdout)["error"],"declined")

@unittest.skipUnless(asyncssh,"Optional transport test requires AsyncSSH in the test environment only")
class Transport(Fixture,unittest.IsolatedAsyncioTestCase):
    # TIMESTAMP START 2026-12-24T18:19:38-05:00 | REVISION R000119
    def test_ssh_version_minimal_environment(self):
        basic=j.host.environment(self.home)
        ssh=j.host.ssh_environment(self.home)
        expected={"ProgramData"} if os.name=="nt" else set()
        self.assertEqual(set(ssh)-set(basic),expected)
        self.assertEqual({key:ssh[key] for key in basic},basic)
        old=subprocess.run([j.SSH,"-V"],env=basic,capture_output=True,timeout=15)
        new=subprocess.run([j.SSH,"-V"],env=ssh,capture_output=True,timeout=15)
        print("Synthetic SSH version probe:",old.returncode,b"OpenSSH" in old.stderr,
              new.returncode,b"OpenSSH" in new.stderr)
        self.assertEqual(new.returncode,0)
        self.assertIn(b"OpenSSH",new.stderr)
    # TIMESTAMP END 2026-12-24T18:19:38-05:00 | REVISION R000119
    async def test_openssh_round_trip(self):
        host=asyncssh.generate_private_key("ssh-ed25519")
        self.pair(host.export_public_key().decode())
        # TIMESTAMP START 2026-12-24T18:13:19-05:00 | REVISION R000117
        if os.name=="nt":
            import win32security as sec, win32api
            key=j.pair_folder(self.key)/"job"
            tok=sec.OpenProcessToken(win32api.GetCurrentProcess(),8)
            try:user=sec.GetTokenInformation(tok,sec.TokenUser)[0]
            finally:tok.Close()
            desc=sec.GetNamedSecurityInfo(str(key),sec.SE_FILE_OBJECT,
                    sec.OWNER_SECURITY_INFORMATION|sec.DACL_SECURITY_INFORMATION)
            self.assertEqual(sec.ConvertSidToStringSid(desc.GetSecurityDescriptorOwner()),sec.ConvertSidToStringSid(user))
            self.assertTrue(desc.GetSecurityDescriptorControl()[0] & sec.SE_DACL_PROTECTED)
            acl=desc.GetSecurityDescriptorDacl()
            self.assertEqual(acl.GetAceCount(),1)
            self.assertEqual(sec.ConvertSidToStringSid(acl.GetAce(0)[-1]),sec.ConvertSidToStringSid(user))
        # TIMESTAMP END 2026-12-24T18:13:19-05:00 | REVISION R000117
        allowed=asyncssh.import_public_key(self.client)
        events=[]
        class Server(asyncssh.SSHServer):
            def public_key_auth_supported(self):
                return True
            def validate_public_key(self, username, key):
                return username=="tester" and key==allowed

        q=load_queue()
        q.ROOT=self.home/"queue"
        q.ROOT.mkdir()
        q.PLUGIN_STATE=p.STATE
        # TIMESTAMP START 2026-12-24T18:25:01-05:00 | REVISION R000120
        # The actual Windows receiver selects its portable policy backend.
        # Exercise that same backend instead of the unavailable POSIX policy.
        if os.name=="nt":
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"receiver"))
            import portable
            q.PORTABLE=portable.Backend({},True)
        # TIMESTAMP END 2026-12-24T18:25:01-05:00 | REVISION R000120
        q.connection()
        self.addCleanup(q.DB.close)
        q.worker_thread=Mock()
        q.worker_thread.is_alive.return_value=True
        q.ready=lambda:("",(None,None))
        q.run_job=Mock(return_value={"text":"B17","tools":0,"model":"test-only"})
        def helper(action,payload):
            return q.request(dict(action=action,**json.loads(payload)))
        async def respond(proc):
            if proc.command!=j.COMMAND:
                proc.exit(1)
                return
            req=json.loads(await proc.stdin.readline())
            events.append(req["op"])
            try:
                result=j.receive(self.peer,self.source,req,lambda:self.info,helper)
                proc.stdout.write(json.dumps(result)+"\n")
                proc.exit(0)
            # TIMESTAMP START 2026-12-24T18:25:01-05:00 | REVISION R000120
            except Exception as error:
                # Test-only diagnostic, not a production disclosure.
                print("Synthetic receiver exception:",type(error).__name__,
                      req.get("op") if req.get("op") in ("status","submit","result","ack") else "other",flush=True)
                proc.exit(1)
            # TIMESTAMP END 2026-12-24T18:25:01-05:00 | REVISION R000120
        # The transport fixture substitutes only a loopback endpoint after address validation.
        # Neither key can log in to a real OS account or reach a shell.
        async with await asyncssh.create_server(Server,"127.0.0.1",0,server_host_keys=[host],process_factory=respond) as service:
            original=j.args
            def loopback(target):
                argv=original(target)
                argv[-3:-1]=[str(service.get_port()),"127.0.0.1"]
                # TIMESTAMP START 2026-12-24T18:17:00-05:00 | REVISION R000118
                if os.name=="nt":argv.insert(1,"-vv")
                # TIMESTAMP END 2026-12-24T18:17:00-05:00 | REVISION R000118
                return argv
            async def call(*args):
                return await asyncio.to_thread(j.route,self.key,*args)
            # TIMESTAMP START 2026-12-24T18:13:19-05:00 | REVISION R000117
            native_run=j.subprocess.run
            def observed_run(argv, *args, **kwargs):
                result=native_run(argv,*args,**kwargs)
                if result.returncode and argv[0]==j.SSH:
                    # Fixture-only classification. Never print key paths, keys or raw output.
                    message=result.stderr.decode("utf-8",errors="replace").lower()
                    labels=[label for label, probe in (
                        ("private-key-permission","bad permissions"),
                        ("private-key-unprotected","unprotected private key"),
                        ("authentication","permission denied"),
                        ("host-key","host key verification failed"),
                        ("configuration","bad configuration option"),
                        ("connection","connection refused"),
                        ("key-file","load key"),
                        ("file-missing","no such file"),
                    ) if probe in message]
                    print("SSH fixture refusal:",result.returncode,labels or ["other"],flush=True)
                    # TIMESTAMP START 2026-12-24T18:17:00-05:00 | REVISION R000118
                    if os.name=="nt" and not labels:
                        import re
                        diagnostic=result.stderr.decode("utf-8",errors="replace")
                        diagnostic=diagnostic.replace(str(self.home),"[fixture]")
                        diagnostic=re.sub(r"SHA256:[A-Za-z0-9+/=]+","[fingerprint]",diagnostic)
                        diagnostic=re.sub(r"ssh-ed25519 [A-Za-z0-9+/=]+","[synthetic key]",diagnostic)
                        lines=[]
                        for line in diagnostic.splitlines():
                            if any(x in line.lower() for x in ("private key-----","authorization:","password=","token=")):
                                continue
                            lines.append(line[:200])
                        print("Synthetic OpenSSH debug tail:",len(diagnostic),"chars",flush=True)
                        for line in lines[-18:]:print(line,flush=True)
                    # TIMESTAMP END 2026-12-24T18:17:00-05:00 | REVISION R000118
                return result
            with patch.object(j,"args",side_effect=loopback),patch.object(j.subprocess,"run",side_effect=observed_run):
            # TIMESTAMP END 2026-12-24T18:13:19-05:00 | REVISION R000117
                result=await call("submit",self.rid,"extract","B17")
                self.assertEqual(result["state"],"queued")
                q.tick()
                self.assertEqual((await call("result",self.rid))["unverified_output"],"B17")
                self.assertEqual((await call("ack",self.rid))["state"],"reviewed")
                j.outgoing(self.key,j.machines()[self.key],keypair(),self.kinds,90)
                with self.assertRaises(p.UserError):
                    await call("status")
                self.assertEqual(events,["status","submit","result","ack"])
                j.outgoing(self.key,j.machines()[self.key],self.pin,self.kinds,90)
                client2=asyncssh.generate_private_key("ssh-ed25519")
                allowed=client2.convert_to_public()
                with self.assertRaises(p.UserError):
                    await call("status")
                self.assertEqual(len(events),4)

if __name__=="__main__":
    unittest.main()
# TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
