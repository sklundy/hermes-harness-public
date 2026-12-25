# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
"""Owner-operated setup. No changes to login services, networking or an existing queue."""
import argparse
import json
import os
from pathlib import Path
import platform
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import local_model as lm
import portable
import worker
import host
import permissions_local as p

def legacy(start):
    if sys.platform!="darwin" or platform.machine()!="arm64":
        raise p.UserError("The older Inkling kit needs Apple silicon. Use Local model for this computer.")
    report=worker.plugin_info()
    for name,ready in report["checks"].items():
        print(name,"available" if ready else "missing")
    if report["reason"]:
        raise p.UserError(report["reason"])
    if start:
        worker.ROOT.mkdir(parents=True,mode=0o700,exist_ok=True)
        worker.serve()

def main():
    parser=argparse.ArgumentParser(description="Hermes Local Jobs · owner setup")
    action=parser.add_mutually_exclusive_group()
    action.add_argument("--start",action="store_true",help="Start the saved worker until Control-C")
    action.add_argument("--models",action="store_true",help="List available local model IDs")
    action.add_argument("--select",metavar="MODEL",help="Save one exact local model ID")
    action.add_argument("--text",choices=["on","off"],help="Owner control for text jobs on this account")
    action.add_argument("--receive",metavar="LABEL",help="Approve a restricted job sender on a headless computer")
    action.add_argument("--disable-sender",metavar="ID")
    action.add_argument("--list-senders",action="store_true")
    action.add_argument("--review",metavar="JOB_ID",help="Clear a checked local result on the portable queue")
    parser.add_argument("--engine",choices=list(lm.ENGINES),default="Hermes llama.cpp")
    parser.add_argument("--port",type=int)
    parser.add_argument("--hermes-root",help="Trusted installed Hermes agent or desktop payload folder")
    parser.add_argument("--confirm-local",action="store_true",help="Confirm the server runs only local models and never forwards prompts")
    parser.add_argument("--inkling",action="store_true",help="Use the original optional Mac-only Inkling kit")
    parser.add_argument("--sender-ip")
    parser.add_argument("--job-public-key",help="Sender job public key, as text")
    parser.add_argument("--kinds",nargs="+",choices=worker.KINDS)
    parser.add_argument("--characters",type=int,default=2000)
    a=parser.parse_args()
    host.check_windows()
    if not host.WIN:
        import pwd
        if Path(pwd.getpwuid(os.getuid()).pw_dir)!=Path.home() or os.getuid()==0:
            raise p.UserError("Use your own standard login session.")
    if a.text:
        p.owner_change("text",a.text=="on")
        print("Run local text jobs",a.text)
        return
    if a.receive or a.disable_sender or a.list_senders:
        import private_jobs as private
        if a.list_senders:
            with p.locked():
                for k,r in private.read_rules("incoming").items():
                    print(k,r["label"],"enabled" if r["grant"] else "off",r["kinds"],r["chars"])
        elif a.disable_sender:
            private.disable("incoming",a.disable_sender)
            print("Acceptance disabled for this ID. Remove its restricted SSH line to unpair.")
        else:
            import server
            if server.queue().get("peer_guard")!=1:
                raise p.UserError("Start the guarded worker first.")
            peer=private.incoming(a.receive,a.job_public_key or "",a.sender_ip,a.kinds,a.characters,True)
            print("Check the sender, then install only this complete restricted line on the receiving account.")
            print(private.restricted_line(peer))
        return
    if lm.existing():
        print("Existing queue detected. Its worker and model stay in control. No changes made.")
        return 1 if a.start or a.select or a.review else 0
    if a.review:
        print(portable.call("ack",[a.review],{})["state"])
        return
    if a.inkling:
        if lm.config_path().exists():
            raise p.UserError("This account already has a portable model configured.")
        return legacy(a.start)
    if a.start:
        return portable.serve()
    port=lm.ENGINES[a.engine] if a.port is None else a.port
    if a.models:
        for name in lm.catalog(a.engine,port):
            print(name)
    elif a.select:
        lm.configure(a.engine,port,a.select,a.hermes_root,a.confirm_local)
        print("Selection saved. Start the worker with --start and enable Run local text jobs when ready.")
    else:
        spec=lm.config() if lm.config_path().exists() else None
        owner=lm.installation(a.hermes_root or (spec and spec["root"]))
        lm.launch(owner)
        print("Hermes Agent and Python dependencies available.")
        if spec:
            lm.check(spec)
            print(spec["engine"],spec["model"],"worker active" if portable.active() else "worker stopped")
        else:
            print("Select a model in Local model or use --models and --select. All permissions start off.")

if __name__=="__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Stopped.")
    except (p.UserError,OSError,ValueError,RuntimeError) as exc:
        print(str(exc),file=sys.stderr)
        sys.exit(1)
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
