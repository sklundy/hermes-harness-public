# TIMESTAMP START 2026-12-24T17:20:22-05:00 | REVISION R000111
import json,tempfile,unittest,socket,threading,time
from pathlib import Path
from warm_router import RuntimeBinding,LocalRouter,WarmGate,NATIVE_DISPATCH_ENABLED,_deadline_connect

B=RuntimeBinding("a"*64,"b"*64,"c"*64,"fixture-model",12345)
REQ="d"*64; SCOPE="e"*64

class Response:
    def __init__(self,data,status=200):
        self.status=status;self.data=json.dumps(data).encode()
    def read(self,n):return self.data[:n]
class RouterFixture:
    def __init__(self):
        self.state="unloaded";self.other="unloaded";self.busy=False;self.loads=0;self.now=100.
        self.allowed=True;self.fail=False;self.calls=[];self.conflict=False
    def connect(self,host,port,timeout):
        assert host=="127.0.0.1" and port==B.port and timeout==5
        f=self
        class Conn:
            def request(self,method,path,body,headers):
                assert headers["Authorization"]=="Bearer fixture"
                f.calls.append((method,path))
                if (method,path)==("GET","/v1/models"):
                    self.r=Response({"data":[{"id":B.model,"status":{"value":f.state}},
                                            {"id":"other","status":{"value":f.other}}]})
                elif method=="GET" and path=="/slots?model=fixture-model&autoload=false":
                    self.r=Response([{"is_processing":f.busy}])
                elif (method,path)==("POST","/models/load"):
                    assert json.loads(body)=={"model":B.model}
                    f.loads+=1
                    if f.fail:raise TimeoutError("uncertain")
                    if f.conflict:self.r=Response({},409)
                    else:f.state="loading";self.r=Response({})
                else:raise AssertionError("unexpected endpoint")
            def getresponse(self):return self.r
            def close(self):pass
        return Conn()
    def adapter(self):
        return LocalRouter(B,verify_runtime=lambda b:self.allowed and b==B,
                           read_secret=lambda:"fixture",clock=lambda:self.now,connect=self.connect)

class WarmTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"warm.db";self.f=RouterFixture()
        self.g=WarmGate(self.path,clock=lambda:self.f.now);self.addCleanup(self.g.close)
    def call(self,request=REQ,auth=True,memory=True,stop=lambda:False):
        return self.g.warm_once(self.f.adapter(),request=request,scope=SCOPE,expires=self.f.now+600,
                                verify_authority=lambda *_:auth,memory_ok=lambda:memory,stop_requested=stop)
    def test_one_warm_then_ready_no_inference(self):
        self.assertEqual(self.call(),"WAIT_EXISTING_WARM")
        self.assertEqual(self.f.loads,1)
        self.assertEqual(self.call("f"*64),"WAIT_EXISTING_WARM")
        self.f.state="loaded"
        self.assertEqual(self.g.inspect(self.f.adapter()),"READY")
        self.assertEqual(self.call(),"READY")
        self.assertEqual(self.f.loads,1)
        self.assertFalse(NATIVE_DISPATCH_ENABLED)
    def test_uncertain_response_restart_no_repost(self):
        self.f.fail=True
        self.assertEqual(self.call(),"WAIT_EXISTING_WARM")
        second=WarmGate(self.path,clock=lambda:self.f.now)
        try:
            self.assertEqual(second.warm_once(self.f.adapter(),request="f"*64,scope=SCOPE,
                expires=self.f.now+600,verify_authority=lambda *_:True,memory_ok=lambda:True,stop_requested=lambda:False),
                "WAIT_EXISTING_WARM")
            self.f.now+=301
            self.assertEqual(second.inspect(self.f.adapter()),"HOLD_WARM_UNCERTAIN")
            self.assertEqual(self.f.loads,1)
        finally:second.close()
    def test_no_load_other_model_or_busy(self):
        self.f.other="loaded";self.assertEqual(self.call(),"BLOCKED_OTHER_MODEL")
        self.f.other="unloaded";self.f.state="loaded";self.f.busy=True
        self.assertEqual(self.call(),"BUSY");self.assertEqual(self.f.loads,0)
    def test_authority_and_memory_denial(self):
        with self.assertRaises(ValueError):self.call(auth=False)
        self.assertEqual(self.call(memory=False),"WAIT_MEMORY")
        self.assertEqual(self.f.loads,0)
    def test_runtime_drift_refused(self):
        self.f.allowed=False
        with self.assertRaises(ValueError):self.call()
        self.assertEqual(self.f.loads,0)
    def test_single_pending_for_entire_router_generation(self):
        self.f.fail=True;self.call()
        with self.assertRaises(Exception):
            self.g.db.execute("INSERT INTO warm_intents VALUES(?,?,?,?,?,?,?)",
                ("f"*64,B.generation,"1"*64,SCOPE,self.f.now,self.f.now+300,"sent"))
        self.assertEqual(self.f.loads,1)
    def test_pre_send_stop_refuses_all_post_bytes(self):
        calls=[]
        def stop():
            calls.append(1)
            return len(calls)>=3
        self.assertEqual(self.call(stop=stop),"WAIT_EXISTING_WARM")
        self.assertEqual(self.f.loads,0)
    def test_conflict_never_reposts(self):
        self.f.conflict=True
        self.assertEqual(self.call(),"HOLD_WARM_CONFLICT")
        self.assertEqual(self.call("f"*64),"HOLD_WARM_UNCERTAIN")
        self.assertEqual(self.f.loads,1)
    def test_generation_change_requires_positive_retirement(self):
        self.f.fail=True;self.call()
        from dataclasses import replace
        router=self.f.adapter();router.binding=replace(B,generation="1"*64)
        router.verify_runtime=lambda _:True
        self.assertEqual(self.g.inspect(router),"HOLD_GENERATION_CHANGED")
        with self.assertRaises(ValueError):self.g.reconcile_generation(router,lambda *_:False)
        self.g.reconcile_generation(router,lambda *_:True)
        self.assertEqual(self.g.inspect(router),"UNLOADED")
        self.assertEqual(self.f.loads,1)
    def test_absolute_socket_read_deadline(self):
        server=socket.socket();server.bind(("127.0.0.1",0));server.listen(1)
        self.addCleanup(server.close)
        port=server.getsockname()[1]
        def leak():
            try:
                conn,_=server.accept()
                with conn:
                    conn.recv(4096)
                    for x in b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\nx":
                        conn.sendall(bytes([x]));time.sleep(.05)
            except OSError: pass
        t=threading.Thread(target=leak,daemon=True);t.start()
        c=_deadline_connect(port,seconds=.2)
        start=time.monotonic()
        try:
            c.request("GET","/v1/models")
            with self.assertRaises(TimeoutError):c.getresponse()
        finally:c.close()
        self.assertLess(time.monotonic()-start,1.0)
    def test_new_request_only_after_resolved_prior(self):
        self.call();self.f.state="loaded";self.g.inspect(self.f.adapter())
        self.f.state="unloaded"
        self.assertEqual(self.call(),"HOLD_OR_WAIT_EXISTING_WARM")
        self.assertEqual(self.call("f"*64),"WAIT_EXISTING_WARM")
        self.assertEqual(self.f.loads,2)
# TIMESTAMP END 2026-12-24T17:20:22-05:00 | REVISION R000111
