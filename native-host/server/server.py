#!/usr/bin/env python3
# TIMESTAMP START 2026-12-20T09:37:22-05:00 | REVISION R005300
"""Hermes Local Jobs. Private stdio tools, with no account or network listener."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
import permissions_local as perm
import host
sys.path.insert(0,str(HERE.parent/"receiver"))
import local_model as lm
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
# TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
import pdf_job
import private_jobs as remote
# TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
from permissions_local import (UserError, locked, token, private_dir, new_file, read_file,
                               atomic_json, require, check_pdf)
JOB = re.compile("[a-f0-9]{20}")
KINDS = ("extract", "summarize", "classify", "compare", "translate", "proofread", "draft")
MAX_PDF = 20 * 1024 * 1024
MAX_POOL = 96 * 1024 * 1024
TTL = 86400
NOTICE = ("Turning off a permission invalidates waiting work. A running text job can finish. "
          "An active PDF page may finish. The next page and final save check permissions again. "
          "Completed copies stay on this computer.")

def checked_text(x, maximum, label):
    if not isinstance(x, str) or not x.strip() or len(x) > maximum or "\x00" in x:
        raise UserError(f"{label} must be nonempty text of at most {maximum} characters.")
    return x

def invoke(argv, payload=b"", timeout=20):
    private_dir(perm.STATE)
    with tempfile.TemporaryDirectory(prefix="work-", dir=perm.STATE) as work:
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        env = host.environment(perm.HOME,work,desktop="--pick" in argv)
        env["OMP_THREAD_LIMIT"]="1"
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        try:
            proc = subprocess.run([str(v) for v in argv], input=payload, cwd=work, env=env,
                                  capture_output=True, timeout=timeout)
            if proc.returncode or len(proc.stdout) > 256000:
                raise ValueError
            result = json.loads(proc.stdout)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            raise UserError("Local dependency unavailable or timed out. No remote fallback used.") from exc
        if isinstance(result, dict) and "error" in result:
            raise UserError(result["error"])
        return result

def helper(op, *args, payload=b""):
    # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
    if os.path.lexists(perm.HELPER):
        return invoke([perm.HELPER, op, *args], payload)
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    if not lm.existing() and lm.config_path().is_file():
        return invoke([sys.executable,"-IB",HERE.parent/"receiver/portable.py",op,*args],payload)
    adapter=HERE.parent/"receiver/worker.py"
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    if not adapter.is_file() or not (perm.HOME/".local/share/hermes-handoff/queue.sock").is_socket():
        raise UserError("A local queue is required. Check the optional receiver setup.")
    return invoke([sys.executable, "-IB", adapter, op, *args], payload)
    # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302

# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
def queue():
    if not lm.existing() and lm.config_path().is_file():
        info=helper("plugin-status")
        if info.get("guard")!=1 or info.get("peer_guard")!=1:
            raise UserError("Update the portable worker before use.")
        return info
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
    if not perm.HELPER.is_file() or not os.access(perm.HELPER, os.X_OK):
        if os.path.lexists(perm.HELPER) or not (perm.HOME/".local/share/hermes-handoff/queue.sock").is_socket():
            # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
            try:
                lm.installation()
            except UserError:
                raise UserError("Please install Hermes Agent or locate its folder in Local model. See receiver/README.md.")
            raise UserError("Select an installed text model in Local model and start the portable worker.")
            # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    try:
        info = helper("plugin-status")
    except UserError:
        try:
            helper("status")
        except UserError:
            raise UserError("Hermes queue offline. Please start the local worker and check the model drive.")
        raise UserError("Please update and reload hermes-handoff with worker permission checks.")
    if info.get("guard") != 1:
        raise UserError("A permission-aware Hermes worker is required.")
    return info

def pdf_ready():
    python, tess = pdf_job.runtime()
    missing = [name for name, path in (("Python with PyMuPDF", python), ("Tesseract with English data", tess))
               if not path.is_file() or not os.access(path, os.X_OK)]
    if missing:
        raise UserError("Please configure " + " and ".join(missing) + " in ~/.local/share/hermes-local-jobs/ocr-env.")
    return invoke([python, "-IB", HERE/"pdf_job.py", "--check"])

def status():
    with locked() as p:
        # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        out = {"version": "0.4.0", "permissions": perm.public(p), "when_disabled": NOTICE,
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
               # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
               "output_folder": str(perm.OUTPUT), "scope": "Local by default. Paired text destinations only on explicit request.", "requests": []}
               # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    out["queue_responded"] = False
    out["queue_source"]="existing" if lm.existing() else "portable"
    out["platform"]=sys.platform
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    out["hermes_detected"] = any(path.is_file() for path in (
        perm.HOME / ".local/bin/hermes", perm.HOME / ".hermes/hermes-agent/run_agent.py",
        perm.HOME / "Applications/Hermes Agent.app/Contents/Resources/agent-payload/bin/hermes",
        Path("/Applications/Hermes Agent.app/Contents/Resources/agent-payload/bin/hermes")))
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    if not out["hermes_detected"]:
        try:
            lm.installation(lm.config()["root"] if lm.config_path().exists() else None)
            out["hermes_detected"]=True
        except UserError:
            pass
    try:
        info = queue()
        out.update(queue_responded=True, queue=info)
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        out["hermes_detected"] |= bool(info.get("checks", {}).get("Hermes Agent"))
        if not info["worker"]:
            out["requests"].append("Hermes offline. Please start the worker.")
        elif info["paused"]:
            out["requests"].append("Hermes is paused. Leave it paused until the owner requests a restart.")
        if info.get("reason"):
            out["requests"].append(info["reason"])
    except UserError as exc:
        out["requests"].append(str(exc))
    if not out["hermes_detected"]:
        out["requests"].append("Please install or locate Hermes Agent and its local Python dependencies.")
    try:
        out["ocr"] = pdf_ready()
    except UserError as exc:
        out["requests"].append(str(exc))
    try:
        ui_python()
    except UserError as exc:
        out["requests"].append(str(exc))
    # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
    out["private_jobs"] = {"scope":"Only explicitly paired text jobs. PDFs always stay local.",
                           "worker_support":out.get("queue",{}).get("peer_guard")==1,
                           "ssh_installed":os.access(remote.SSH,os.X_OK)}
    return out

def receipt(request_id):
    # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    return private_dir(perm.STATE / "receipts") / (token(request_id)+".json")

def submit(kind, task, text, request_id):
    request_id = token(request_id)
    if kind not in KINDS:
        raise UserError("Choose a supported text job type.")
    with locked() as p:
        grant = require(p, "text")
        item = {"kind": kind, "task": checked_text(task, 800, "Task"),
                "text": checked_text(text, p["chars"], "Input")}
        digest = hashlib.sha256(json.dumps([item], ensure_ascii=False).encode()).hexdigest()
        file = receipt(request_id)
        if os.path.lexists(file):
            record = json.loads(read_file(file, 16384))
            if record["digest"] != digest:
                raise UserError("That request ID was already used for different inputs.")
            return {"request_id": request_id, "state": record["state"], "job_id": record.get("job_id")}
    info = queue()
    if info["paused"] or not info["worker"]:
        raise UserError("Hermes is paused or offline. Nothing submitted.")
    if info.get("reason") and info["reason"] != "Hermes is busy":
        raise UserError("Hermes unavailable. " + info["reason"] + ". No fallback used.")
    with locked() as p:
        require(p, "text", grant)
        new_file(file, json.dumps({"digest": digest, "state": "submission_unconfirmed"}).encode())
    payload = json.dumps(dict(item=item, request_id=request_id, grant=grant)).encode()
    try:
        rows = helper("plugin-submit", payload=payload)
        if not isinstance(rows, list) or len(rows) != 1 or not JOB.fullmatch(rows[0]["id"]):
            raise ValueError
        job_id = rows[0]["id"]
    except (UserError, ValueError, TypeError, KeyError) as exc:
        raise UserError("Submission unconfirmed. Keep this request ID. Check local permissions and queue.") from exc
    atomic_json(file, {"digest": digest, "state": "submitted", "job_id": job_id})
    return {"request_id": request_id, "state": rows[0]["state"], "job_id": job_id}

def result(request_id):
    private_dir(perm.STATE)
    record = json.loads(read_file(receipt(request_id), 16384))
    jid = record.get("job_id")
    if not isinstance(jid, str) or not JOB.fullmatch(jid):
        return {"state": "submission_unconfirmed", "request_id": request_id}
    data = helper("result", jid)
    if data.get("id") != jid:
        raise UserError("Unexpected queue receipt.")
    return data

def selection(save, return_text):
    if type(save) is not bool or type(return_text) is not bool or not (save or return_text):
        raise UserError("Choose page text, a searchable copy, or both.")
    with locked() as p:
        return {"read": require(p, "read"), "save": require(p, "save") if save else False,
                "return_text": return_text}

def cleanup(root):
    for folder in root.iterdir():
        if not perm.TOKEN.fullmatch(folder.name) or folder.is_symlink() or not folder.is_dir():
            continue
        if time.time() - folder.stat().st_mtime > TTL:
            shutil.rmtree(folder)

def stage(paths, save=False, return_text=True, intent=None):
    # Only a local file picker or the owner's CLI can provide paths. No path-valued MCP inputs.
    job = intent or selection(save, return_text)
    with locked() as p:
        paths = [Path(x).expanduser() for x in paths]
        if not 1 <= len(paths) <= p["files"] or len(set(paths)) != len(paths):
            raise UserError("Choose distinct PDFs within the batch limit.")
        job.update(files=[{"name": x.name} for x in paths], expires=int(time.time())+TTL)
        check_pdf(p, job)
        root = private_dir(perm.STATE / "batches")
        cleanup(root)
        used = sum(x.lstat().st_size for x in root.glob("*/*.pdf") if not x.parent.is_symlink())
        cap = secrets.token_hex(16)
        folder = root / cap
        folder.mkdir(mode=0o700)
        try:
            for idx, path in enumerate(paths, 1):
                if path.suffix.lower() != ".pdf":
                    raise UserError("Select PDF files only.")
                data = read_file(path, MAX_PDF, private=False)
                if not re.match(br"%PDF-[12]\.[0-9]\b", data[:12]):
                    raise UserError("Invalid PDF header.")
                used += len(data)
                if used > MAX_POOL:
                    raise UserError("The private staging area exceeds 96 MiB.")
                new_file(folder / f"{idx}.pdf", data)
                job["files"][idx-1]["hash"] = hashlib.sha256(data).hexdigest()
            atomic_json(folder/"pending.json", job)
        except Exception:
            shutil.rmtree(folder)
            raise
    return {"pdf_token": cap, "selected": len(paths), "return_text": job["return_text"],
            "save": bool(job["save"]), "expires_in_hours": 24}

def batch_path(pdf_token):
    root = private_dir(perm.STATE / "batches")
    path = root / token(pdf_token)
    if not path.is_dir():
        raise UserError("Unknown or expired batch.")
    return private_dir(path)

def forget_pdf(cap):
    with locked():
        root = private_dir(perm.STATE / "batches")
        if (root / token(cap)).is_dir():
            shutil.rmtree(batch_path(cap))
        elif (perm.STATE / "pdf").is_dir():
            (private_dir(perm.STATE/"pdf") / (cap+".pdf")).unlink(missing_ok=True)
    return {"private_batch_removed": True}

def get_job(folder, state, p):
    job = json.loads(read_file(folder / (state+".json"), 32768))
    check_pdf(p, job)
    if time.time() >= job["expires"]:
        raise UserError("Selection expired. Select these PDFs again.")
    return job

def pages(pdf_token, file, first_page, page_count):
    if not all(type(x) is int for x in (file, first_page, page_count)) or not (
            1 <= file <= 12 and 1 <= first_page <= 200 and 1 <= page_count <= 3):
        raise UserError("Choose a file number and 1–3 pages starting within pages 1–200.")
    with locked() as p:
        require(p, "read")
        folder = batch_path(pdf_token)
        job = get_job(folder, "claimed", p)
        if not job["return_text"] or file > len(job["files"]):
            raise UserError("No text access for this selection.")
        progress = json.loads(read_file(folder / "progress.json", 65536))
        if file > len(progress) or "total_pages" not in progress[file-1]:
            raise UserError("Text unavailable for this file.")
        count = progress[file-1]["total_pages"]
        if first_page > count:
            raise UserError("Page outside the selected document.")
        last = min(first_page+page_count-1, count)
        records = [json.loads(read_file(folder / f"{file}-{i}.json", 650000)) for i in range(first_page, last+1)]
        return {"file": file, "pages": records, "total_pages": count, "next_page": last+1 if last<count else None}

def batch(pdf_token):
    with locked() as p:
        require(p, "read")
        folder = batch_path(pdf_token)
        if (folder/"claimed.json").exists():
            job = get_job(folder, "claimed", p)
            prior = True
        else:
            job = get_job(folder, "pending", p)
            prior = False
    if not prior:
        pdf_ready()
        with locked() as p:
            get_job(folder, "pending", p)
            os.rename(folder/"pending.json", folder/"claimed.json")
        try:
            invoke([pdf_job.runtime()[0], "-IB", HERE/"pdf_job.py"], pdf_token.encode(), timeout=1800)
        except UserError:
            if not (folder/"progress.json").is_file():
                raise
    with locked() as p:
        check_pdf(p, job)
        if not (folder/"progress.json").exists():
            return {"state": "started_or_interrupted", "pdf_token": pdf_token}
        results = json.loads(read_file(folder / "progress.json", 65536))
    state = "complete" if len(results) == len(job["files"]) else "partial"
    if any("error" in r or "save_error" in r for r in results):
        state = "with_errors"
    remaining = 16000
    if job["return_text"]:
        for row in results:
            if "total_pages" in row:
                row["next_page"] = 1
                if remaining > 0:
                    first = pages(pdf_token, row["file"], 1, 1)["pages"][0]
                    if len(first["text"]) <= remaining:
                        row["pages"] = [first]
                        remaining -= len(first["text"])
                        row["next_page"] = 2 if row["total_pages"] > 1 else None
    return {"state": state, "files": results, "pdf_token": pdf_token, "return_text": job["return_text"]}

def ocr(pdf_token, first_page, page_count):
    # Compatibility page window, bound to a new selection. Legacy unscoped tokens fail closed.
    if type(first_page) is not int or type(page_count) is not int or not (
            1 <= first_page <= 200 and 1 <= page_count <= 3):
        raise UserError("Invalid PDF page window.")
    with locked() as p:
        require(p, "read")
        folder = batch_path(pdf_token)
        pending = (folder/"pending.json").exists()
        if pending:
            job = get_job(folder,"pending",p)
            if job["save"] or not job["return_text"] or len(job["files"]) != 1:
                raise UserError("Use the batch tool for this selection.")
    if pending:
        batch(pdf_token)
    return pages(pdf_token, 1, first_page, page_count)

def ui_python():
    for candidate in (Path(sys.executable), Path("/usr/local/bin/python3"), Path("/opt/homebrew/bin/python3")):
        if candidate.is_file() and subprocess.run([str(candidate), "-IB", "-c", "import tkinter"],
                    capture_output=True, timeout=8).returncode == 0:
            return str(candidate)
    raise UserError("Please install Python 3 with Tk to use local settings and PDF selection.")

def open_settings():
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    proc = subprocess.Popen([ui_python(), "-IB", str(HERE/"owner.py")], start_new_session=not host.WIN,
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    if proc.poll() is not None:
        raise UserError("Open Hermes Local Jobs on a signed-in desktop with Python and Tk.")
    return {"state": "settings_launch_requested", "permissions_changed_by_tool": False}

def pick(save, return_text):
    intent = selection(save, return_text)
    pdf_ready()
    selected = invoke([ui_python(), "-IB", HERE/"owner.py", "--pick"],
                      json.dumps([save, return_text]).encode(), timeout=180)
    if not selected:
        return {"state": "cancelled"}
    return stage(selected, intent=intent)

def schema(props, required):
    return {"type":"object","properties":props,"required":required,"additionalProperties":False}

def token_prop(description):
    return {"type":"string","pattern":"^[a-f0-9]{32}$","description":description}

PDF_TOKEN = token_prop("Single owner-selected batch token, never a path.")
WINDOW = {"first_page":{"type":"integer","minimum":1,"maximum":200},
          "page_count":{"type":"integer","minimum":1,"maximum":3}}
TOOLS={
 "hermes_queue_status": (status, "Check local permissions, Hermes Agent, queue, model readiness and OCR dependencies.",schema({},[]),True),
 "hermes_open_settings": (open_settings, "Show the owner settings window on this computer. Only the owner changes switches there.",schema({},[]),False),
 "hermes_submit_text": (submit, "Submit a single bounded text job to the local Hermes queue. Accepts text only.", schema(
     {"kind":{"type":"string","enum":list(KINDS)},"task":{"type":"string","maxLength":800},
      "text":{"type":"string","maxLength":6000},"request_id":token_prop("Unique 32 lowercase hex characters. Reuse on uncertain submission.")},
     ["kind","task","text","request_id"]),False),
 "hermes_job_result": (result,"Retrieve only the job submitted under this plugin request ID. Does not list the queue.",
     schema({"request_id":token_prop("The original plugin request ID.")},["request_id"]),True),
 "hermes_select_pdfs": (pick,"Open the local owner file picker for one batch. Request text for chat, local copies or both.",
      schema({"save":{"type":"boolean"},"return_text":{"type":"boolean"}},["save","return_text"]),False),
 "hermes_ocr_batch": (batch,"Process one selected batch or check progress. Scope and outputs are fixed by the selection.",
      schema({"pdf_token":PDF_TOKEN},["pdf_token"]),False),
 "hermes_pdf_pages": (pages,"Read page-numbered text from a selected batch that requested text.",
      schema({"pdf_token":PDF_TOKEN,"file":{"type":"integer","minimum":1,"maximum":12},**WINDOW},
             ["pdf_token","file",*WINDOW]),True),
 "hermes_ocr_pdf": (ocr,"Process or read one selected text-only PDF window.",
      schema({"pdf_token":PDF_TOKEN,**WINDOW},["pdf_token",*WINDOW]),False),
}
# TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
MACHINE = token_prop("Owner-approved ID from hermes_private_machines. No hostnames or paths.")
REMOTE_ID = token_prop("Opaque request ID unique to this job. Keep it for follow-up.")
def private_tool(operation, description, extra, read_only):
    properties = {"machine":MACHINE,**extra}
    def run(**kwargs):
        return remote.route(operation=operation,**kwargs)
    return run,description,schema(properties,list(properties)),read_only

TOOLS.update({
    "hermes_private_machines":(remote.available,"List paired outgoing machine names and permitted text types locally. No connections made.",schema({},[]),True),
    "hermes_private_status":private_tool("status","Check readiness and owner rules of one explicitly paired private Hermes computer.",{},True),
    "hermes_private_submit":private_tool("submit","Send only the supplied non-sensitive text to the explicitly requested paired computer. Its owner controls the operation.",{
        "request_id":REMOTE_ID,"kind":{"type":"string","enum":list(remote.TASKS)},
        "text":{"type":"string","minLength":1,"maxLength":6000}},False),
    "hermes_private_result":private_tool("result","Read this sender's private job receipt or unverified output.",{"request_id":REMOTE_ID},True),
    "hermes_private_ack":private_tool("ack","After verifying and using the result, clear only this private job's result on the receiver.",{"request_id":REMOTE_ID},False),
})

def message(m):
# TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    method=m.get("method")
    if method=="initialize":
        p=m.get("params",{}).get("protocolVersion")
        return {"protocolVersion":p if p in {"2024-11-05","2025-03-26","2025-06-18","2025-11-25"} else "2025-06-18",
             # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
             # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
             "capabilities":{"tools":{}},"serverInfo":{"name":"hermes-local-jobs","version":"0.4.0"}}
             # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
             # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    if method=="ping":
        return {}
    if method=="tools/list":
        # TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
        return {"tools":[{"name":k,"description":d,"inputSchema":s,"annotations":{"readOnlyHint":ro,
                "openWorldHint":k.startswith("hermes_private_") and k!="hermes_private_machines",
                "destructiveHint":k=="hermes_private_ack"}} for k,(_,d,s,ro) in TOOLS.items()]}
        # TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
    if method=="tools/call":
        try:
            params=m["params"]; fn,_,s,_=TOOLS[params["name"]]; a=params.get("arguments",{})
            if not isinstance(a,dict) or set(a)!=set(s["required"]):
                raise UserError("Only the declared tool arguments are accepted.")
            out=fn(**a)
            return {"content":[{"type":"text","text":json.dumps(out,ensure_ascii=False)}],"isError":False}
        except UserError as e:
            return {"content":[{"type":"text","text":str(e)}],"isError":True}
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
            return {"content":[{"type":"text","text":"Invalid request or local operation unavailable."}],"isError":True}
    raise KeyError("Unknown method")

def serve():
    while line:=sys.stdin.buffer.readline(65537):
        if len(line)>65536:
            return
        m = None
        try:
            m=json.loads(line)
            if not isinstance(m,dict) or "id" not in m:
                continue
            res={"result":message(m)}
        except (KeyError, ValueError, TypeError, AttributeError):
            res={"error":{"code":-32600,"message":"Invalid or unsupported request"}}
        print(json.dumps({"jsonrpc":"2.0","id":m.get("id") if isinstance(m,dict) else None,**res}),flush=True)

if __name__=="__main__":
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--stage-pdf", nargs="+")
    group.add_argument("--remove-staged-pdf")
    group.add_argument("--settings",action="store_true")
    parser.add_argument("--save",action="store_true")
    parser.add_argument("--no-text",action="store_true")
    args=parser.parse_args()
    try:
        if args.stage_pdf:
            print(json.dumps(stage(args.stage_pdf, args.save, not args.no_text)))
        elif args.remove_staged_pdf:
            print(json.dumps(forget_pdf(args.remove_staged_pdf)))
        elif args.settings:
            open_settings()
        else:
            serve()
    except UserError as e:
        parser.exit(1,f"{e}\n")
# TIMESTAMP END 2026-12-20T09:37:22-05:00 | REVISION R005300
