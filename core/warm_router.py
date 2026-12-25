# TIMESTAMP START 2026-12-24T17:20:22-05:00 | REVISION R000111
"""Warm an already installed, independently pinned local model; never infer."""
from dataclasses import dataclass
import hashlib
import http.client
import json
import math
import re
import sqlite3
import socket
import time
from urllib.parse import quote

# Separate lifecycle from the inference permit. No public dispatch enabled.
NATIVE_DISPATCH_ENABLED=False
_SHA=re.compile(r"[a-f0-9]{64}\Z")
_MODEL=re.compile(r"[A-Za-z0-9_.-]{1,120}\Z")


def _need(ok, message="unverified local router"):
    if not ok:raise ValueError(message)
def _sha(v):return type(v) is str and bool(_SHA.fullmatch(v))
def _finite(v):return type(v) in (float,int) and math.isfinite(v)
def _unique(items):
    obj={}
    for k,v in items:
        _need(k not in obj,"duplicate router field");obj[k]=v
    return obj


@dataclass(frozen=True)
class RuntimeBinding:
    generation:str
    model_digest:str
    executable_digest:str
    model:str
    port:int


@dataclass(frozen=True)
class Observation:
    binding:RuntimeBinding
    state:str
    observed:float
    receipt_digest:str


class _DeadlineSocket(socket.socket):
    def __init__(self,deadline,before_send):
        super().__init__(socket.AF_INET,socket.SOCK_STREAM)
        self.deadline=deadline;self.before_send=before_send
    def _limit(self):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:raise TimeoutError("router absolute deadline")
        self.settimeout(remaining)
    def connect(self,address):
        self._limit();return super().connect(address)
    def sendall(self,data,flags=0):
        if self.before_send is not None:self.before_send()
        self._limit();return super().sendall(data,flags)
    def recv_into(self,*args,**kwargs):
        self._limit();return super().recv_into(*args,**kwargs)
    def recv(self,*args,**kwargs):
        self._limit();return super().recv(*args,**kwargs)


def _deadline_connect(port,before_send=None,seconds=5):
    deadline=time.monotonic()+seconds
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=seconds)
    def create(address,*args,**kwargs):
        _need(address==("127.0.0.1",port))
        sock=_DeadlineSocket(deadline,before_send)
        try:sock.connect(address);return sock
        except BaseException:sock.close();raise
    conn._create_connection=create
    return conn


class LocalRouter:
    """Fixed loopback endpoints. Host authenticates actual process/socket/model."""
    def __init__(self,binding,*,verify_runtime,read_secret,clock=time.time,connect=None):
        _need(type(binding) is RuntimeBinding and all(_sha(v) for v in
              (binding.generation,binding.model_digest,binding.executable_digest))
              and type(binding.model) is str and _MODEL.fullmatch(binding.model)
              and type(binding.port) is int and 1<=binding.port<=65535)
        self.binding=binding;self.verify_runtime=verify_runtime
        self.read_secret=read_secret;self.clock=clock;self.connect=connect

    def _request(self,method,path,body=None,before_send=None):
        _need(self.verify_runtime(self.binding) is True)
        secret=self.read_secret()
        _need(type(secret) is str and 1<=len(secret)<=512 and not any(x in secret for x in (chr(0),chr(10),chr(13))))
        c=(self.connect("127.0.0.1",self.binding.port,timeout=5) if self.connect else
           _deadline_connect(self.binding.port,before_send))
        try:
            if before_send is not None:before_send()
            c.request(method,path,body=body,headers={"Authorization":"Bearer "+secret,
                      "Content-Type":"application/json"})
            response=c.getresponse();status=response.status;raw=response.read(262145)
            _need(len(raw)<=262144,"router response exceeds bound")
        finally:c.close()
        _need(self.verify_runtime(self.binding) is True,"router identity drift")
        return status,raw

    def _get(self,path):
        status,raw=self._request("GET",path);_need(status==200)
        data=json.loads(raw.decode("utf-8","strict"),object_pairs_hook=_unique,
                        parse_constant=lambda _: _need(False,"invalid router number"))
        return data,hashlib.sha256(raw).hexdigest()

    def probe(self):
        data,digest=self._get("/v1/models")
        _need(type(data) is dict and type(data.get("data")) is list and 1<=len(data["data"])<=128)
        models={}
        for entry in data["data"]:
            _need(type(entry) is dict and type(entry.get("id")) is str and entry["id"] not in models
                  and type(entry.get("status")) is dict)
            value=entry["status"].get("value")
            _need(value in ("loaded","loading","unloaded","unloading"))
            models[entry["id"]]=value
        name=self.binding.model;_need(name in models)
        state=models[name].upper()
        if any(k!=name and v!="unloaded" for k,v in models.items()):
            state="BLOCKED_OTHER_MODEL"
        elif state=="LOADED":
            slots,sd=self._get("/slots?model="+quote(name,safe="")+"&autoload=false")
            _need(type(slots) is list and 1<=len(slots)<=128 and all(type(s) is dict
                  and type(s.get("is_processing")) is bool for s in slots))
            state="BUSY" if any(s["is_processing"] for s in slots) else "READY"
            digest=hashlib.sha256((digest+sd).encode()).hexdigest()
        now=self.clock();_need(_finite(now))
        return Observation(self.binding,state,now,digest)

    def _load_existing(self,before_send):
        # Called only after durable single-attempt warm intent. No completion endpoint.
        status,_=self._request("POST","/models/load",json.dumps({"model":self.binding.model}).encode(),before_send=before_send)
        return status


class WarmGate:
    """Persistent one load per exact request; uncertain egress is never replayed."""
    def __init__(self,path,*,clock=time.time):
        self.clock=clock
        self.db=sqlite3.connect(path,isolation_level=None,timeout=5)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS warm_intents(
          request TEXT PRIMARY KEY, generation TEXT NOT NULL, model TEXT NOT NULL,
          scope TEXT NOT NULL, observed REAL NOT NULL, deadline REAL NOT NULL,
          state TEXT NOT NULL CHECK(state IN ('sent','accepted','ready','held','superseded')));
        CREATE UNIQUE INDEX IF NOT EXISTS warm_one_physical_router
          ON warm_intents((1)) WHERE state IN ('sent','accepted','held');
        """)
    def close(self):self.db.close()

    def inspect(self,router):
        return self._inspect(router,router.probe())

    def _inspect(self,router,o):
        now=self.clock();_need(type(o) is Observation and o.binding==router.binding
                              and _finite(now) and 0<=now-o.observed<=30
                              and router.verify_runtime(o.binding) is True)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                p=self.db.execute("SELECT request,deadline,state,observed,model,generation FROM warm_intents "
                                  "WHERE state IN ('sent','accepted','held')").fetchone()
                if p:
                    if p[5]!=o.binding.generation:
                        self.db.execute("COMMIT");return "HOLD_GENERATION_CHANGED"
                    if p[4]!=o.binding.model_digest:
                        self.db.execute("COMMIT");return "HOLD_OTHER_WARM"
                    _need(o.observed>=p[3],"router observation regressed")
                    if o.state in ("READY","BUSY"):
                        self.db.execute("UPDATE warm_intents SET state='ready' WHERE request=?",(p[0],))
                    elif now>=p[1] or p[2]=="held":
                        self.db.execute("UPDATE warm_intents SET state='held' WHERE request=?",(p[0],))
                        self.db.execute("COMMIT");return "HOLD_WARM_UNCERTAIN"
                    else:
                        self.db.execute("COMMIT");return "WAIT_EXISTING_WARM"
                self.db.execute("COMMIT")
                return o.state
            except BaseException:
                if self.db.in_transaction:self.db.execute("ROLLBACK")
                raise

    def reconcile_generation(self,router,verify_retired):
        # One ledger per physical router. Only positive independent evidence of
        # old process/load termination may clear an orphaned warm intent.
        o=router.probe();now=self.clock()
        _need(_finite(now) and 0<=now-o.observed<=30 and router.verify_runtime(o.binding) is True)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            prior=self.db.execute("SELECT request,generation FROM warm_intents WHERE state IN ('sent','accepted','held')").fetchone()
            _need(prior is not None and prior[1]!=o.binding.generation and
                  verify_retired(prior[1],o.binding) is True)
            self.db.execute("UPDATE warm_intents SET state='superseded' WHERE request=?",(prior[0],))
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:self.db.execute("ROLLBACK")
            raise

    def warm_once(self,router,*,request,scope,expires,verify_authority,memory_ok,stop_requested):
        """Warm only; not an inference ticket. No automatic retry after uncertainty."""
        _need(_sha(request) and _sha(scope) and _finite(expires))
        o=router.probe();now=self.clock()
        _need(type(o) is Observation and o.binding==router.binding and _finite(now)
              and 0<=now-o.observed<=30 and now<expires<=now+3600)
        _need(verify_authority(request,scope,o.binding,expires) is True and stop_requested() is False)
        current=self._inspect(router,o)
        if current!="UNLOADED":return current
        if memory_ok() is not True:return "WAIT_MEMORY"
        self.db.execute("BEGIN IMMEDIATE")
        try:
            prior=self.db.execute("SELECT state FROM warm_intents WHERE request=? OR "
                "(state IN ('sent','accepted','held')) LIMIT 1",
                (request,)).fetchone()
            if prior:
                self.db.execute("COMMIT");return "HOLD_OR_WAIT_EXISTING_WARM"
            now=self.clock()
            _need(_finite(now) and 0<=now-o.observed<=30 and now<expires
                  and verify_authority(request,scope,o.binding,expires) is True
                  and router.verify_runtime(o.binding) is True and stop_requested() is False)
            deadline=min(now+300,expires)
            self.db.execute("INSERT INTO warm_intents VALUES(?,?,?,?,?,?,?)",
                            (request,o.binding.generation,o.binding.model_digest,scope,
                             o.observed,deadline,"sent"))
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:self.db.execute("ROLLBACK")
            raise
        # Mark sent BEFORE external egress. A crash cannot reconstruct a permit.
        # Recheck actual state to avoid duplicating an external load or loading a busy router.
        try:
            if memory_ok() is not True:return "WAIT_EXISTING_WARM"
            fresh=router.probe()
            if fresh.state!="UNLOADED":return self._inspect(router,fresh)
            now=self.clock()
            _need(_finite(now) and 0<=now-fresh.observed<=30 and now<expires
                  and verify_authority(request,scope,o.binding,expires) is True
                  and router.verify_runtime(o.binding) is True)
            def pre_send():
                live=self.db.execute("SELECT generation,model,scope,state,deadline FROM warm_intents WHERE request=?",
                                     (request,)).fetchone()
                _need(live==(o.binding.generation,o.binding.model_digest,scope,"sent",deadline)
                      and router.verify_runtime(o.binding) is True and
                      verify_authority(request,scope,o.binding,expires) is True and
                      stop_requested() is False and self.clock()<deadline,
                      "warm authority expired or STOP")
            status=router._load_existing(pre_send)
        except Exception:
            return "WAIT_EXISTING_WARM" # uncertain; poll only
        if status==200:
            self.db.execute("UPDATE warm_intents SET state='accepted' WHERE request=? AND state='sent'",(request,))
        elif status==409:
            self.db.execute("UPDATE warm_intents SET state='held' WHERE request=? AND state='sent'",(request,))
            return "HOLD_WARM_CONFLICT"
        return "WAIT_EXISTING_WARM"
# TIMESTAMP END 2026-12-24T17:20:22-05:00 | REVISION R000111
