# TIMESTAMP START 2026-12-20T09:37:22-05:00 | REVISION R005300
"""Exercise only an isolated, temporary queue. Never pause or mutate a live queue."""
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"server"))
import permissions_local as perm

def load_queue():
    # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
    current=perm.HELPER
    if not current.is_file():
        current=Path(__file__).resolve().parents[1]/"receiver/worker.py"
    source = current.read_text()
    # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
    module = types.ModuleType("queue_under_test")
    module.__file__ = str(current)
    # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    exec(compile(source, "hermes-handoff", "exec"), module.__dict__)
    return module

class Worker(unittest.TestCase):
    def setUp(self):
        self.q = q = load_queue()
        # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
        if not hasattr(q, "peer_scope"):
            self.skipTest("Per-sender queue guard unavailable")
        # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        q.ROOT = Path(tmp.name)
        original = perm.STATE
        self.addCleanup(setattr, perm, "STATE", original)
        perm.STATE = q.PLUGIN_STATE = q.ROOT/"settings"
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        if os.name=="nt":
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"receiver"))
            import portable
            q.PORTABLE=portable.Backend({},True)
        q.connection()
        self.addCleanup(q.DB.close)
        q.worker_thread = Mock()
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        q.worker_thread.is_alive.return_value = True
        q.ready = lambda: ("",(None,None))
        q.run_job = Mock(return_value={"text":"test"})
        perm.owner_change("text",True)
        with perm.locked() as p:
            self.grant = p["text"]
        self.item = {"kind":"extract","text":"April edition","task":"Return the month."}
        self.command = dict(action="plugin-submit", grant=self.grant, request_id="a"*32, items=[self.item])

    def test_before_admission(self):
        perm.owner_change("text",False)
        with self.assertRaises(ValueError):
            self.q.request(self.command)
        self.assertEqual(self.q.request(dict(action="list")),[])

    def test_during_readiness_check(self):
        q = self.q
        jid = q.request(self.command)[0]["id"]
        def disable():
            perm.owner_change("text",False)
            perm.owner_change("text",True)
            return "",(None,None)
        q.ready = disable
        q.tick()
        self.assertEqual(q.row(jid)["state"],"blocked")
        self.assertIsNone(q.DB.execute("SELECT payload FROM jobs WHERE id=?",(jid,)).fetchone()[0])
        q.run_job.assert_not_called()

    def test_retry_and_restart(self):
        q = self.q
        jid = q.request(self.command)[0]["id"]
        q.run_job.return_value = {"defer":"busy"}
        q.tick()
        self.assertEqual(q.row(jid)["state"],"queued")
        perm.owner_change("text",False)
        q.DB.close()
        q.connection()
        self.addCleanup(q.DB.close)
        q.tick()
        self.assertEqual(q.row(jid)["state"],"blocked")
        self.assertEqual(q.run_job.call_count,1)

    def test_unchanged_direct_handoff(self):
        q = self.q
        jid = q.request(self.command)[0]["id"]
        direct = q.request(dict(action="submit",items=[self.item]))[0]["id"]
        self.assertNotEqual(jid,direct)
        perm.owner_change("text",False)
        q.tick()
        self.assertEqual(q.row(direct)["state"],"review")
        self.assertEqual(q.row(jid)["state"],"blocked")

    def test_running_can_complete_and_waiter_blocked(self):
        q = self.q
        jid = q.request(self.command)[0]["id"]
        second = q.request(dict(self.command,request_id="b"*32))[0]["id"]
        def off(*_):
            perm.owner_change("text",False)
            self.assertEqual(q.row(jid)["state"],"running")
            return {"text":"April"}
        q.run_job.side_effect=off
        q.tick()
        q.tick()
        self.assertEqual(q.row(jid)["state"],"review")
        self.assertEqual(q.row(second)["state"],"blocked")
        q.run_job.assert_called_once()

    # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
    def peer(self, name="b", rid="1", kind="extract"):
        peer=name*32
        rule={"grant":name*32,"kinds":["extract"],"chars":32}
        with perm.locked():
            target=perm.STATE/"incoming.json"
            import json
            rules=json.loads(target.read_text()) if target.is_file() else {}
            rules[peer]=rule
            perm.atomic_json(target,rules)
        return dict(action="peer-submit",peer=peer,request_id=rid*32,local=self.grant,
                    grant=rule["grant"],item=dict(self.item,kind=kind))

    def test_peer_claim_scope(self):
        q=self.q
        a=self.peer()
        b=self.peer("c")
        a_id=q.request(a)["id"]
        b_id=q.request(b)["id"]
        local=q.request(self.command)[0]["id"]
        def revoke():
            with perm.locked():
                perm.atomic_json(perm.STATE/"incoming.json",{b["peer"]:{"grant":b["grant"],"kinds":["extract"],"chars":32}})
            return "",(None,None)
        q.ready=revoke
        q.tick()
        self.assertEqual(q.row(a_id)["state"],"blocked")
        self.assertEqual(q.row(b_id)["state"],"queued")
        self.assertEqual(q.row(local)["state"],"queued")
        q.run_job.assert_not_called()
        q.tick()
        q.tick()
        self.assertEqual(q.row(b_id)["state"],"review")
        self.assertEqual(q.row(local)["state"],"review")

    def test_peer_scope_and_ownership(self):
        q=self.q
        a=self.peer()
        b=self.peer("c","2")
        first=q.request(a)
        self.assertEqual(first,q.request(a))
        for args in (dict(a,grant="d"*32),dict(a,local="e"*32),dict(a,item=dict(self.item,kind="draft")),
                     dict(a,item=dict(self.item,text="x"*33)),dict(a,item=dict(self.item,text="new")),
                     dict(b,action="peer-result",request_id=a["request_id"]),
                     dict(b,action="peer-ack",request_id=a["request_id"])):
            with self.assertRaises(ValueError):
                q.request(args)
        q.tick()
        self.assertEqual(q.request(dict(a,action="peer-result"))["state"],"review")
        self.assertEqual(q.request(dict(a,action="peer-ack"))["state"],"reviewed")

    def test_peer_quota_and_restart(self):
        q=self.q
        a=self.peer()
        for i in range(4):
            q.request(dict(a,request_id=str(i)*32))
        with self.assertRaises(ValueError):q.request(dict(a,request_id="6"*32))
        with perm.locked():
            perm.atomic_json(perm.STATE/"incoming.json",{})
        q.DB.close()
        q.connection()
        self.addCleanup(q.DB.close)
        q.tick()
        self.assertEqual(q.request(dict(action="status"))["counts"],{"blocked":4})

    def test_peer_full_off(self):
        q=self.q
        a=self.peer()
        uid=q.request(a)["id"]
        perm.owner_change("text",False)
        perm.owner_change("text",True)
        q.tick()
        self.assertEqual(q.row(uid)["state"],"blocked")

    def test_peer_running_revocation(self):
        q=self.q
        a=self.peer()
        uid=q.request(a)["id"]
        def revoke(*args):
            with perm.locked():
                perm.atomic_json(perm.STATE/"incoming.json",{})
            return {"text":"ok"}
        q.run_job.side_effect=revoke
        q.tick()
        self.assertEqual(q.row(uid)["state"],"review")
        with self.assertRaises(ValueError):q.request(dict(a,action="peer-result"))

    def test_limits_and_missing_policy(self):
    # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
        q = self.q
        jid = q.request(self.command)[0]["id"]
        (perm.STATE/"permissions.json").unlink()
        q.tick()
        self.assertEqual(q.row(jid)["state"],"blocked")
        q.run_job.assert_not_called()

if __name__ == "__main__":
    unittest.main()
# TIMESTAMP END 2026-12-20T09:37:22-05:00 | REVISION R005300
