# TIMESTAMP START 2026-12-20T10:16:52-05:00 | REVISION R005302
"""Explicit, owner-paired jobs over saved Hermes SSH machines. No network listener."""
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import stat
import subprocess
import sys

import permissions_local as perm
from permissions_local import (UserError, atomic_json, locked, private_dir, read_file,
                               require, token)

COMMAND = "hermes-local-jobs-v1"
# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
import host
SSH = host.ssh_binary("ssh")
KEYGEN = host.ssh_binary("ssh-keygen")
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7")))
# Only these receiver-defined instructions can enter a private job.
TASKS = {
    "extract": "Extract explicit names, dates, identifiers and quantities in source order. List only fields present.",
    "summarize": "Summarize the supplied text in up to five factual bullets. Preserve important qualifications.",
    "classify": "Group the supplied entries by subject. Return short topic labels with the original entry numbers.",
    "compare": "Compare the supplied versions. List changes and omissions without recommending actions.",
    "translate": "Translate the supplied text into English. Preserve names, numbers and units.",
    "proofread": "Correct spelling, grammar and punctuation only. Return the corrected text.",
    "draft": "Turn these notes into a short draft preserving all facts and uncertainties. Do not send anything.",
}
SECRET = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:sk-[A-Za-z0-9_-]{18,}|gh[pousr]_[A-Za-z0-9]{22,}|AKIA[0-9A-Z]{16}|(?:bearer|api[_ -]?key|password|passphrase|secret[_ -]?key)\s*[:= ]\s*\S{8,})", re.I)

def private_ip(value):
    if type(value) is not str or "%" in value:
        raise UserError("Use a numeric private network address.")
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        raise UserError("Choose a private IPv4 or IPv6 address in Hermes Machines.")
    if not any(addr in net for net in NETWORKS):
        raise UserError("Only private LAN or private overlay addresses are allowed.")
    return str(addr)

def label(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,47}", value):
        raise UserError("Name the computer using up to 48 letters, digits, spaces, dots, underscores or hyphens.")
    return value

def public_key(value):
    try:
        fields = value.strip().split()
        raw = base64.b64decode(fields[1], validate=True)
        if fields[0] == "ssh-ed25519" and len(raw)==51 and raw.startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"):
            return "ssh-ed25519 " + base64.b64encode(raw).decode()
    except (IndexError, AttributeError, ValueError, TypeError):
        pass
    raise UserError("Paste an OpenSSH Ed25519 public key only.")

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def machines():
    """Resolve the native Machines registry afresh. Never inherit login keys or agent access."""
    path = perm.HOME / ".hermes/gateway-connections.json"
    if not path.exists():
        return {}
    records = json.loads(read_file(path, 4*1024*1024)).get("connections", [])
    targets = {}
    for entry in records:
        if not isinstance(entry, dict) or entry.get("kind") != "ssh":
            continue
        try:
            mid, user, port = entry["id"], entry["user"], entry.get("port",22)
            if not isinstance(mid,str) or not mid or not isinstance(user,str) or not re.fullmatch(
                    r"[a-zA-Z_][a-zA-Z0-9_.-]{0,62}",user):
                continue
            if type(port) is not int or not 1 <= port <= 65535:
                continue
            host = private_ip(entry["host"])
            key = digest(mid)[:32]
            target = dict(host=host, user=user, port=port, label=label(entry["label"]))
        except (KeyError, UserError):
            continue
        if key in targets:
            raise UserError("Ambiguous Hermes machine identifier. Check Hermes settings.")
        targets[key] = target
    return targets

def read_rules(direction):
    if direction not in ("incoming","outgoing"):
        raise UserError("Invalid permission group.")
    path = perm.STATE / (direction+".json")
    if not os.path.lexists(path):
        return {}
    rules = json.loads(read_file(path,65536))
    if not isinstance(rules,dict):
        raise UserError("Invalid connection settings. Access denied.")
    return rules

def save_rule(direction, key, record):
    # Caller holds perm.locked(). Regenerate grants even after off/on cycles.
    rules = read_rules(direction)
    rules[token(key)] = record
    if len(json.dumps(rules).encode())>65536:
        raise UserError("Too many paired computers.")
    atomic_json(perm.STATE / (direction+".json"), rules)

def check_scope(kinds, chars):
    if type(kinds) is not list or not kinds or any(k not in TASKS for k in kinds):
        raise UserError("Select at least one permitted job type.")
    if type(chars) is not int or not 1<=chars<=6000:
        raise UserError("Choose an input limit of 1–6000 characters.")

def disable(direction, key):
    with locked():
        rule = read_rules(direction).get(token(key))
        if rule:
            rule["grant"] = False
            save_rule(direction, key, rule)

def incoming(name, pubkey, source_ip, kinds, chars, enabled):
    pub = public_key(pubkey)
    peer = digest(pub)[:32]
    if enabled:
        check_scope(kinds, chars)
    with locked():
        save_rule("incoming",peer,dict(label=label(name),public=pub,source=private_ip(source_ip),
                  kinds=kinds,chars=chars,grant=secrets.token_hex(16) if enabled else False))
    return peer

def restricted_line(peer):
    """An owner may install this one dedicated key with OpenSSH's forced-command restrictions."""
    with locked():
        r=read_rules("incoming")[token(peer)]
        pub = public_key(r["public"])
        if digest(pub)[:32]!=peer:
            raise UserError("Key changed. Pair again.")
        source=private_ip(r["source"])
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    receiver=Path(__file__).resolve().with_name("receive.py")
    if host.WIN:
        # Safe for default cmd.exe without interpolating shell syntax, variables or quotes.
        import win32api
        try:
            paths=[Path(win32api.GetShortPathName(str(x))).as_posix() for x in (sys.executable,receiver)]
        except Exception:
            raise UserError("Use a local Python installation and a stable receiver directory.")
        if any(not re.fullmatch(r"[A-Za-z]:/[A-Za-z0-9_./~-]+",x) for x in paths):
            raise UserError("Use Python and receiver paths without spaces or shell characters on Windows.")
        command=" ".join([paths[0],"-IB",paths[1],peer])
    else:
        command = shlex.join([sys.executable, "-IB", str(receiver), peer])
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    if any(x in command for x in ('"', '\\', '\n', '\r')):
        raise UserError("Use a stable installation path without quotes, backslashes or line breaks.")
    return f'restrict,from="{source}",command="{command}" {pub} hermes-local-jobs-{peer}'

def pair_folder(key):
    return private_dir(private_dir(perm.STATE/"identities")/token(key))

def identity(key, generate=False):
    folder = pair_folder(key)
    path = folder/"job"
    if generate and not os.path.lexists(path):
        if (folder/"job.pub").exists():
            raise UserError("Incomplete key pair. Reconnect using a new machine entry.")
        result = subprocess.run([KEYGEN,"-q","-t","ed25519","-N","","-C","hermes-local-jobs","-f",str(path)],
                                stdin=subprocess.DEVNULL, capture_output=True,timeout=10)
        if result.returncode:
            raise UserError("Unable to create the dedicated local job key.")
        # TIMESTAMP START 2026-12-24T18:13:19-05:00 | REVISION R000117
        try:
            host.secure_new_ssh_key(path)
        except OSError as exc:
            raise UserError(str(exc)) from exc
        # TIMESTAMP END 2026-12-24T18:13:19-05:00 | REVISION R000117
    if not path.is_file() or path.is_symlink():
        raise UserError("Create a job key in Private computers first.")
    st=path.lstat()
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    if st.st_nlink!=1 or not stat.S_ISREG(st.st_mode) or not host.protected(path,st):
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        raise UserError("The job key must be private.")
    return public_key(read_file(folder/"job.pub",2048,False).decode())

def make_identity(key):
    with locked():
        if token(key) not in machines():
            raise UserError("Select a saved private SSH machine first.")
        return identity(key,True)

def outgoing(key, expected, host_key, kinds, chars):
    pin=public_key(host_key)
    check_scope(kinds,chars)
    with locked():
        if machines().get(token(key))!=expected or not expected:
            raise UserError("The Hermes destination changed. Reopen settings and verify its identity.")
        client=identity(key)
        if client==pin:
            raise UserError("Use the receiver's host public key, separate from the job key.")
        save_rule("outgoing",key,dict(target=expected,host_key=pin,public=client,kinds=kinds,
                                     chars=chars,grant=secrets.token_hex(16)))

def active(r):
    if not isinstance(r,dict) or not r.get("grant"):
        raise UserError("Private jobs disabled for this computer.")
    token(r["grant"])
    check_scope(r["kinds"],r["chars"])
    return r

def paired(key):
    r=active(read_rules("outgoing").get(token(key)))
    if r["target"] != machines().get(key) or r["public"] != identity(key):
        raise UserError("Hermes machine removed or changed. Re-pair it in settings.")
    public_key(r["host_key"])
    return r

def available():
    with locked() as p:
        rules=read_rules("outgoing")
        enabled=[]
        for k,v in rules.items():
            if not isinstance(v,dict) or not v.get("grant"):
                continue
            try:
                pair=paired(k)
            except (UserError, OSError, ValueError, KeyError):
                continue
            enabled.append(dict(machine=k,name=pair["target"]["label"],kinds=pair["kinds"],
                                chars=min(p["chars"],pair["chars"])))
        return {"text_enabled":bool(p["text"]), "paired":enabled,
                "notice":"Explicit destination only. Check receiver status before sending. No PDF transfer."}

def check_input(text,limit):
    if type(text) is not str or not text.strip() or "\0" in text or len(text)>limit:
        raise UserError(f"Supply 1–{limit} text characters.")
    if SECRET.search(text):
        raise UserError("Remove credentials before sending.")

def args(target):
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    return [SSH, "-F","none", "-T", "-x", "-a",
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
            "-oBatchMode=yes", "-oIdentitiesOnly=yes", "-oIdentityAgent=none", "-oIdentityFile=../job",
            # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
            "-oStrictHostKeyChecking=yes", "-oUserKnownHostsFile=./host", "-oGlobalKnownHostsFile=none",
            # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
            "-oHostKeyAlias=hermes-private", "-oCheckHostIP=no", "-oUpdateHostKeys=no",
            "-oHostKeyAlgorithms=ssh-ed25519", "-oPubkeyAcceptedAlgorithms=ssh-ed25519",
            "-oPreferredAuthentications=publickey", "-oPasswordAuthentication=no", "-oForwardAgent=no",
            "-oControlMaster=no", "-oControlPath=none","-oClearAllForwardings=yes","-oPermitLocalCommand=no",
            "-oProxyCommand=none","-oConnectTimeout=8","-oConnectionAttempts=1",
            "-l",target["user"],"-p",str(target["port"]),private_ip(target["host"]),COMMAND]

def exchange(key, rule, request):
    folder=pair_folder(key)
    # A fresh private directory fixes the host pin for this one invocation.
    import tempfile
    try:
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            cwd=Path(temp)
            perm.new_file(cwd/"host",("hermes-private "+public_key(rule["host_key"])+"\n").encode())
            argv=args(rule["target"])
            proc=subprocess.run(argv, input=json.dumps(request,ensure_ascii=False).encode()+b"\n",
                                # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
                                # TIMESTAMP START 2026-12-24T18:19:38-05:00 | REVISION R000119
                                env=host.ssh_environment(perm.HOME),
                                # TIMESTAMP END 2026-12-24T18:19:38-05:00 | REVISION R000119
                                # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
                                timeout=45,capture_output=True,cwd=cwd)
            if proc.returncode or len(proc.stdout)>96000:
                raise ValueError
            reply=json.loads(proc.stdout)
            if type(reply) is not dict or reply.get("protocol")!=COMMAND:
                raise ValueError
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        raise UserError("Private connection unavailable or identity check failed. No fallback. Keep the request ID.") from exc
    if reply.get("error"):
        raise UserError("Receiver declined or unavailable. Check its permissions, queue and dependencies.")
    return reply

def route(machine, operation, request_id=None, kind=None, text=None):
    if operation not in ("status","submit","result","ack"):
        raise UserError("Unsupported operation.")
    with locked() as p:
        local=require(p,"text")
        r=paired(machine)
        if operation=="submit":
            if kind not in r["kinds"] or kind not in TASKS:
                raise UserError("Job type disabled for this destination.")
            check_input(text,min(p["chars"],r["chars"]))
        if operation!="status":
            rid=token(request_id)
            path=private_dir(perm.STATE/"sent")/(rid+".json")
            binding=digest(json.dumps([machine,r["target"],r["public"],r["host_key"]],sort_keys=True))
            if os.path.lexists(path):
                prior=json.loads(read_file(path,2048))
                if prior.get("binding")!=binding:
                    raise UserError("This receipt belongs to a different connection.")
                if operation=="submit" and prior["digest"]!=digest(kind+"\0"+text):
                    raise UserError("Request ID already used with different input.")
                if operation=="submit":
                    operation="result"
            elif operation!="submit":
                raise UserError("No submission for this private receipt.")
    if operation in ("status","submit"):
        summary=exchange(machine,r,{"op":"status"})
        if operation=="status":
            return summary
        if not summary.get("ready") or kind not in summary.get("kinds",[]):
            raise UserError("The receiver is offline, paused or does not accept this job. Nothing sent.")
        check_input(text,summary["chars"])
    with locked() as p:
        require(p,"text",local)
        if paired(machine)!=r:
            raise UserError("Private permissions changed. Nothing sent.")
        request={"op":operation, "request_id":rid}
        if operation=="submit":
            perm.new_file(path,json.dumps(dict(binding=binding,digest=digest(kind+"\0"+text))).encode())
            request.update(kind=kind,text=text)
    reply=exchange(machine,r,request)
    if reply.get("request_id")!=rid:
        raise UserError("Remote receipt mismatch.")
    return reply

def receive(peer, source, request, queue, helper):
    # The authenticated key supplies peer. No request field can override the sender or select a tool.
    if type(request) is not dict:
        raise UserError("Invalid job.")
    op=request.get("op")
    fields={"status":{"op"},"submit":{"op","request_id","text","kind"},
            "result":{"op","request_id"},"ack":{"op","request_id"}}
    if op not in fields or set(request)!=fields[op]:
        raise UserError("Unknown operation or input.")
    with locked() as p:
        local=require(p,"text")
        rule=active(read_rules("incoming").get(token(peer)))
        if digest(public_key(rule["public"]))[:32]!=peer or rule["source"]!=private_ip(source):
            raise UserError("Sender mismatch.")
        limit=min(rule["chars"],p["chars"])
        if op=="submit":
            kind=request["kind"]
            if kind not in TASKS or kind not in rule["kinds"]:
                raise UserError("Type disabled by owner.")
            check_input(request["text"],limit)
    info=queue()
    if info.get("peer_guard")!=1:
        raise UserError("Install the permission-aware receiver queue.")
    ready=info["worker"] and not info["paused"] and not info["reason"]
    if op=="status":
        return dict(protocol=COMMAND,ready=ready,kinds=rule["kinds"],chars=limit,model=info["model"])
    rid=token(request["request_id"])
    data=dict(peer=peer,grant=rule["grant"],local=local,request_id=rid)
    if op=="submit":
        if not ready:
            raise UserError("Local worker offline.")
        data["item"]={"kind":kind,"task":TASKS[kind],"text":request["text"]}
    answer=helper("peer-"+op,payload=json.dumps(data,ensure_ascii=False).encode())
    out=dict(protocol=COMMAND,request_id=rid,state=answer["state"],kind=answer["kind"])
    if op=="result" and answer["state"]=="review":
        result=answer["unverified_output"]
        if result.get("tools")!=0 or result.get("model")!=info["model"]:
            raise UserError("Unverified runtime.")
        out.update(unverified_output=result["text"],model=result["model"])
    return out
# TIMESTAMP END 2026-12-20T10:16:52-05:00 | REVISION R005302
