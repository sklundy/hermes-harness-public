# TIMESTAMP START 2026-12-24T17:28:38-05:00 | REVISION R000112
"""Use an existing owner-enabled Hermes Local Jobs MCP text queue, never replace it."""
from dataclasses import dataclass
import hashlib
import json
import math
import re
import secrets
import sqlite3
import time

_SHA=re.compile(r"[a-f0-9]{64}\Z")
_REQ=re.compile(r"[a-f0-9]{32}\Z")
_JOB=re.compile(r"[a-f0-9]{20}\Z")
_KINDS={"extract","classify","summarize","compare","translate","proofread","draft"}
_STATES={"queued","running","blocked","failed","review","reviewed","cancelled"}
NATIVE_DISPATCH_ENABLED=False # host decides, not package or model


def _need(ok,message="unverified Hermes MCP receipt"):
    if not ok:raise ValueError(message)
def _match(pattern,v):return type(v) is str and pattern.fullmatch(v)
def _digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def _unique(pairs):
    d={}
    for k,v in pairs:
        _need(k not in d);d[k]=v
    return d
def _finite(v):return type(v) in (int,float) and math.isfinite(v)


@dataclass(frozen=True)
class QueueStatus:
    ready:bool
    reason:str
    model:str|None
    max_chars:int


class ExistingQueue:
    """The trusted host calls only the installed documented MCP tool names.
    Ordinary bounded text jobs only; native internal retry is possible.
    The strict one-use standing permit bridge is a separate contract.
    """
    def __init__(self,path,*,call_tool,verify_host,expected_model,clock=time.time):
        _need(type(expected_model) is str and 0<len(expected_model)<=120)
        self.call_tool=call_tool;self.verify_host=verify_host
        self.model=expected_model;self.clock=clock
        self.db=sqlite3.connect(path,isolation_level=None,timeout=5)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS local_mcp_jobs(
           dispatch TEXT PRIMARY KEY,scope TEXT NOT NULL,payload TEXT NOT NULL,
           request TEXT NOT NULL UNIQUE,native TEXT UNIQUE,observed REAL NOT NULL,
           state TEXT NOT NULL,result_digest TEXT,owner_expiry REAL NOT NULL,
           retry_policy TEXT NOT NULL,native_attempts INTEGER,result_received REAL)""")
        _need({r[1] for r in self.db.execute("PRAGMA table_info(local_mcp_jobs)")}==
              {"dispatch","scope","payload","request","native","observed","state","result_digest",
               "owner_expiry","retry_policy","native_attempts","result_received"},
              "existing receipt schema requires explicit reconciliation")
    def close(self):self.db.close()
    def _call(self,tool,args):
        _need(tool in ("hermes_queue_status","hermes_submit_text","hermes_job_result"))
        _need(self.verify_host() is True,"Hermes connector identity unverified")
        started=time.monotonic()
        result=self.call_tool(tool,args)
        _need(time.monotonic()-started<=30,"connector response exceeded deadline; hold")
        _need(self.verify_host() is True,"Hermes connector identity changed")
        _need(type(result) is dict and result.get("isError") is False
              and type(result.get("content")) is list and len(result["content"])==1,
              "Hermes connector refusal or uncertain result")
        block=result["content"][0]
        _need(type(block) is dict and block.get("type")=="text" and type(block.get("text")) is str
              and len(block["text"].encode())<=65536)
        data=json.loads(block["text"],object_pairs_hook=_unique,parse_constant=lambda _: _need(False))
        _need(type(data) is dict)
        return data
    def status(self):
        d=self._call("hermes_queue_status",{})
        if d.get("queue_responded") is not True:return QueueStatus(False,"QUEUE_OFFLINE",None,0)
        p,q=d.get("permissions"),d.get("queue")
        _need(type(p) is dict and type(q) is dict and type(p.get("text")) is bool
              and type(p.get("chars")) is int and 1<=p["chars"]<=6000
              and type(q.get("worker")) is bool and type(q.get("paused")) is bool)
        model=q.get("model")
        if p["text"] is not True:return QueueStatus(False,"OWNER_TEXT_PERMISSION_OFF",None,0)
        if model!=self.model:return QueueStatus(False,"SELECTED_MODEL_CHANGED",None,0)
        if not q["worker"] or q["paused"]:return QueueStatus(False,"QUEUE_OFFLINE_OR_PAUSED",model,0)
        if q.get("reason"):return QueueStatus(False,"QUEUE_WAIT",model,p["chars"])
        return QueueStatus(True,"READY",model,p["chars"])

    def submit(self,*,dispatch,scope,kind,task,text,expires,verify_authority,allow_native_retry):
        """Called by the authorized controller after its own dispatch gate.
        No standing permit semantics here; the normal native queue may retry.
        """
        _need(_match(_SHA,dispatch) and _match(_SHA,scope) and kind in _KINDS
              and type(task) is str and 1<=len(task)<=800 and type(text) is str and 1<=len(text)<=6000
              and allow_native_retry is True and _finite(expires) and self.clock()<expires
              and verify_authority(dispatch,scope,expires) is True)
        item={"kind":kind,"task":task,"text":text}
        fingerprint=_digest(item)
        state=self.status()
        if not state.ready:return {"state":state.reason}
        _need(len(text)<=state.max_chars and self.clock()<expires)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            old=self.db.execute("SELECT scope,payload,request,native,state FROM local_mcp_jobs WHERE dispatch=?",(dispatch,)).fetchone()
            if old:
                _need(old[:2]==(scope,fingerprint),"dispatch already bound to different inputs")
                self.db.execute("COMMIT")
                return {"request_id":old[2],"job_id":old[3],"state":old[4]}
            request=secrets.token_hex(16)
            self.db.execute("INSERT INTO local_mcp_jobs VALUES(?,?,?,?,?,?,?,NULL,?,'ORDINARY_MAX_2',NULL,NULL)",
                            (dispatch,scope,fingerprint,request,None,self.clock(),"submission_unconfirmed",expires))
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:self.db.execute("ROLLBACK")
            raise
        # No second submit after uncertain egress or restart. Plugin/result uses same request ID.
        try:
            _need(self.clock()<expires and verify_authority(dispatch,scope,expires) is True
                  and self.status().ready)
            _need(self.clock()<expires and verify_authority(dispatch,scope,expires) is True)
            d=self._call("hermes_submit_text",{**item,"request_id":request})
            _need(d.get("request_id")==request and _match(_JOB,d.get("job_id"))
                  and d.get("state") in _STATES)
            native=d["job_id"]
            self.db.execute("UPDATE local_mcp_jobs SET native=?,state=? WHERE dispatch=?",
                            (native,d["state"],dispatch))
        except Exception:
            return {"request_id":request,"state":"submission_unconfirmed"}
        return {"request_id":request,"job_id":native,"state":d["state"]}

    def poll(self,*,dispatch,scope,verify_read):
        _need(_match(_SHA,dispatch) and _match(_SHA,scope) and verify_read(dispatch,scope) is True)
        row=self.db.execute("SELECT scope,request,native,state,result_digest,owner_expiry FROM local_mcp_jobs WHERE dispatch=?",(dispatch,)).fetchone()
        _need(row is not None and row[0]==scope)
        request,native=row[1:3]
        if row[3]=="reviewed_locally":
            if self.clock()>=row[5]:
                return {"request_id":request,"job_id":native,"state":"reviewed_locally","historical":True}
        elif row[3] in ("quarantined_revoked","late_result_expired","expired_unreviewed"):
            return {"request_id":request,"job_id":native,"state":row[3]}
        def hold(state):
            self.db.execute("UPDATE local_mcp_jobs SET state=? WHERE dispatch=? AND state!='reviewed_locally'",(state,dispatch))
            return {"request_id":request,"job_id":native,"state":state}
        if self.clock()>=row[5]:return hold("expired_unreviewed")
        st=self.status()
        if st.reason not in ("READY","QUEUE_WAIT") or verify_read(dispatch,scope) is not True:
            return hold("quarantined_revoked")
        d=self._call("hermes_job_result",{"request_id":request})
        if d.get("state")=="submission_unconfirmed":
            _need(d.get("request_id")==request)
            return {"request_id":request,"state":"submission_unconfirmed"}
        _need(d.get("state") in _STATES and _match(_JOB,d.get("id")) and (native is None or native==d["id"]))
        attempts=d.get("attempts")
        _need(attempts is None or type(attempts) is int and 0<=attempts<=2,"unexpected native retry count")
        if self.clock()>=row[5]:return hold("late_result_expired")
        st=self.status()
        if st.reason not in ("READY","QUEUE_WAIT") or verify_read(dispatch,scope) is not True:
            return hold("quarantined_revoked")
        received=self.clock()
        if received>=row[5]:return hold("late_result_expired")
        result=d.get("unverified_output")
        if d["state"] in ("review","reviewed"):
            _need(type(result) is dict and result.get("model")==self.model
                  and type(result.get("tools")) is int and result["tools"]==0
                  and type(result.get("text")) is str and 0<len(result["text"].encode())<=32768)
            h=_digest(result)
            if row[4] is not None:_need(h==row[4],"verified result changed")
            state="reviewed_locally" if row[3]=="reviewed_locally" else "review"
            self.db.execute("UPDATE local_mcp_jobs SET native=?,state=?,result_digest=?,native_attempts=?,result_received=? WHERE dispatch=?",
                            (d["id"],state,h,attempts,received,dispatch))
            return {"request_id":request,"job_id":d["id"],"state":state,"unverified_output":result,
                    "result_digest":h,"native_attempts":attempts,"retry_policy":"ORDINARY_MAX_2"}
        _need(row[3]!="reviewed_locally","native state regressed")
        self.db.execute("UPDATE local_mcp_jobs SET native=?,state=?,native_attempts=? WHERE dispatch=?",(d["id"],d["state"],attempts,dispatch))
        return {"request_id":request,"job_id":d["id"],"state":d["state"]}

    def review(self,*,dispatch,scope,result_digest,verify_result):
        _need(_match(_SHA,dispatch) and _match(_SHA,scope) and _match(_SHA,result_digest)
              and verify_result(dispatch,scope,result_digest) is True)
        _need(self.status().reason in ("READY","QUEUE_WAIT")
              and verify_result(dispatch,scope,result_digest) is True)
        now=self.clock();_need(_finite(now))
        cursor=self.db.execute("UPDATE local_mcp_jobs SET state='reviewed_locally' "
             "WHERE dispatch=? AND scope=? AND result_digest=? AND state='review' AND owner_expiry>? AND result_received<owner_expiry",
             (dispatch,scope,result_digest,now))
        _need(cursor.rowcount==1,"missing current checked result")
        # No native ack endpoint is invented; coordinator owns later board delivery.
        return "reviewed_locally"
# TIMESTAMP END 2026-12-24T17:28:38-05:00 | REVISION R000112
