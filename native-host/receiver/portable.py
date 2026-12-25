# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
"""A single foreground owner worker and a private SQLite queue. No network listener."""
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parent))
import local_model as lm
import worker as w
import host
import permissions_local as p
from permissions_local import UserError

def priority():
    if lm.existing():
        raise UserError("Existing queue detected. The portable worker will not take over.")

def lease():
    return host.file_lock(p.private_dir(p.STATE)/"portable.lock",False)

def active():
    try:
        with lease():
            return False
    except BlockingIOError:
        return True

class Backend:
    def __init__(self,spec,serving=False):
        self.spec=spec
        self.serving=serving

    def policy(self):
        return p.locked()

    def incoming(self):
        try:
            rules=json.loads(p.read_file(p.STATE/"incoming.json",65536))
            return rules if type(rules) is dict else {}
        except (UserError,ValueError,OSError,RecursionError):
            return {}

    def is_alive(self):
        return self.serving or active()

    def info(self):
        checks={"Hermes Agent":False,"selected local model":False}
        reason=""
        try:
            lm.installation(self.spec["root"])
            checks["Hermes Agent"]=True
            if not self.is_alive():
                raise UserError("Start the portable worker on this computer in Local model or with receiver/setup.py --start.")
            lm.check(self.spec)
            checks["selected local model"]=True
        except UserError as exc:
            reason=str(exc)
        return dict(guard=1,peer_guard=1,checks=checks,reason=reason)

    def ready(self):
        if lm.existing() or lm.config()!=self.spec:
            raise UserError("Queue or selected model changed. Portable worker stopped.")
        return self.info()["reason"],(None,None)

    def run(self,item):
        try:
            priority()
            if lm.config()!=self.spec:
                raise UserError("Model changed.")
            return lm.launch(self.spec,item)
        except UserError as exc:
            return {"error":str(exc)}

def bind(spec,serving=False):
    w.ROOT=p.private_dir(p.STATE/"portable-queue")
    w.MODEL=spec["model"]
    w.PLUGIN_STATE=p.STATE
    w.PORTABLE=w.worker_thread=Backend(spec,serving)
    path=w.ROOT/"jobs.sqlite3"
    if os.path.lexists(path):
        info=path.lstat()
        if not w.stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or not host.protected(path,info):
            raise UserError("A protected local database is required.")
    return path

def serve():
    priority()
    with lease():
        spec=lm.config()
        lm.check(spec)
        lm.launch(spec)
        bind(spec,True)
        w.connection()
        try:
            print("Local Hermes worker ready. Keep this window open. Control-C stops the worker.",flush=True)
            while not w.STOP.is_set():
                priority()
                delay=w.tick()
                w.STOP.wait(min(delay,1.0))
        finally:
            w.DB.close()

def call(action,args,payload):
    priority()
    if action not in {"plugin-status","plugin-submit","result","peer-submit","peer-result","peer-ack","ack","list"}:
        raise UserError("Unsupported local queue operation.")
    with p.locked():
        spec=lm.config()
        path=bind(spec)
    if not path.is_file():
        if action=="plugin-status":
            return dict(**w.plugin_info(),worker=False,paused=False,model=w.MODEL,running=0)
        raise UserError("Portable worker offline.")
    if action in {"peer-submit","plugin-submit"}:
        if not active():
            raise UserError("Portable worker offline.")
        lm.check(spec)
    q=dict(action=action)
    if action in ("result","ack"):
        q.update(id=args[0])
    elif action=="plugin-submit":
        q.update(items=[payload["item"]],request_id=payload["request_id"],grant=payload["grant"])
    elif action.startswith("peer-"):
        if "action" in payload:
            raise UserError("Invalid operation.")
        q.update(payload)
    # Client connections must never run crash recovery or requeue an active job.
    w.DB=sqlite3.connect(path,timeout=5)
    w.DB.row_factory=sqlite3.Row
    w.DB.execute("PRAGMA secure_delete=ON")
    try:
        return w.request(q)
    finally:
        w.DB.close()

if __name__=="__main__":
    os.umask(0o077)
    try:
        data=sys.stdin.buffer.read(w.LIMIT+1)
        if len(data)>w.LIMIT:
            raise UserError("Input too large.")
        reply=call(sys.argv[1],sys.argv[2:],json.loads(data) if data else {})
    except UserError as exc:
        reply={"error":str(exc)}
    except Exception:
        reply={"error":"Local worker unavailable or request denied. Check the owner settings."}
    print(json.dumps(reply))
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
