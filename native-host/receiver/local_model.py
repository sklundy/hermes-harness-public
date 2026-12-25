# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
"""Owner-only local model selection. No API keys, URLs or executable arguments from MCP."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
import host
import permissions_local as p
from permissions_local import UserError

ENGINES={"Hermes llama.cpp":0,"Ollama":11434,"LM Studio":1234,"llama.cpp":8080,"Other local":8000}
CLOUD=re.compile(r"(?:^|[.:/_@-])(cloud|remote|hosted)(?:$|[.:/_@-])",re.I)
MODEL=re.compile(r"[^\x00-\x1f\x7f\\]{1,256}")
HERE=Path(__file__).resolve().parent

def config_path():
    return p.STATE/"local-model.json"

def existing():
    return os.path.lexists(p.HELPER) or os.path.lexists(p.HOME/".local/share/hermes-handoff/queue.sock")

def available_roots():
    home=p.HOME
    candidates=[home/".hermes/hermes-agent",home/".local/share/hermes/hermes-agent",
                home/".local/share/hermes-agent",home/"hermes-agent",home/".local/share/uv/tools/hermes-agent",
                home/".local/share/pipx/venvs/hermes-agent",Path(sys.prefix)]
    if host.WIN:
        local=Path(os.environ.get("LOCALAPPDATA",home/"AppData/Local"))
        for parent in (local/"Programs",local,Path(os.environ.get("ProgramFiles","C:/Program Files"))):
            for name in ("Hermes Agent","hermes-agent","Hermes"):
                candidates.append(parent/name/"resources/agent-payload")
    else:
        for parent in (home/"Applications",Path("/Applications")):
            candidates.append(parent/"Hermes Agent.app/Contents/Resources/agent-payload")
        for root in (home/".local/share",Path("/opt"),Path("/usr/lib")):
            for name in ("Hermes Agent","hermes-agent","hermes"):
                candidates.append(root/name/"resources/agent-payload")
    return candidates

def installation(root=None):
    roots=[Path(root).expanduser().absolute()] if root else available_roots()
    for base in roots:
        # A packaged CLI may install run_agent in the environment's own site-packages.
        python=base/("Scripts/python.exe" if host.WIN else "bin/python3")
        packaged=[base/"Lib/site-packages"] if host.WIN else sorted((base/"lib").glob("python*/site-packages"))
        for src in packaged:
            if python.is_file() and (src/"run_agent.py").is_file() and (src/"hermes_cli").is_dir():
                return dict(root=str(base),python=str(python),src=str(src))
        for src in (base,base/"hermes-agent"):
            if not (src/"run_agent.py").is_file() or not (src/"hermes_cli").is_dir():
                continue
            for parent in (src,base):
                for env in ("venv",".venv"):
                    for suffix in (["Scripts/python.exe"] if host.WIN else ["bin/python3","bin/python"]):
                        python=parent/env/suffix
                        if python.is_file():
                            return dict(root=str(base),python=str(python),src=str(src))
    raise UserError("Locate the trusted Hermes Agent installation with run_agent.py and its venv or .venv. Select its folder in Local model.")

def engine_port(engine,port):
    if engine not in ENGINES or type(port) is not int or not (1024<=port<=65535 if ENGINES[engine] else port==0):
        raise UserError("Choose a listed local runtime and a numeric port from 1024 through 65535.")
    return port

def endpoint(engine,port):
    engine_port(engine,port)
    if engine!="Hermes llama.cpp":
        return port,""
    # Only give the managed server its own key after checking the live executable and listening socket.
    runtime=p.HOME/".hermes/runtimes/llamacpp"
    try:
        import psutil
    except ImportError:
        raise UserError("Please install psutil in the plugin Python to identify the managed Hermes server.")
    try:
        info=json.loads(p.read_file(runtime/"server.json",16384))
        match=re.fullmatch(r"http://127\.0\.0\.1:([0-9]{4,5})/v1",info["base_url"])
        if not match:
            raise ValueError
        port=engine_port("llama.cpp",int(match[1]))
        proc=psutil.Process(int(info["pid"]))
        exe=Path(proc.exe()).resolve()
        if (exe!=Path(info["executable"]).resolve() or exe.name.lower() not in ("llama-server","llama-server.exe")
                or not exe.is_relative_to((p.HOME/".hermes/tools").resolve())
                or abs(proc.create_time()-float(info["create_time"]))>2):
            raise ValueError
        if not any(c.status=="LISTEN" and tuple(c.laddr)==("127.0.0.1",port) for c in proc.net_connections(kind="tcp")):
            raise ValueError
        key=p.read_file(runtime/".api_key",2048).decode().strip()
        if not key:
            raise ValueError
        return port,key
    except Exception as exc:
        raise UserError("Start the Hermes local llama.cpp server. Its local process or listener could not be verified.") from exc

def query(port,route,key="",payload=None):
    # Numeric loopback only. http.client does not follow redirects or use proxies.
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=4)
    try:
        headers={"Content-Type":"application/json"}
        if key:
            headers["Authorization"]="Bearer "+key
        body=json.dumps(payload).encode() if payload is not None else None
        conn.request("GET" if body is None else "POST",route,body=body,headers=headers)
        reply=conn.getresponse()
        if reply.status!=200:
            raise ValueError
        raw=reply.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError
        result=json.loads(raw)
        if type(result) is not dict:
            raise ValueError
        return result
    except (ValueError,OSError,http.client.HTTPException) as exc:
        raise UserError("Local model server unavailable. Check the chosen runtime, port and API compatibility.") from exc
    finally:
        conn.close()

def valid(name):
    return (isinstance(name,str) and MODEL.fullmatch(name) and name==name.strip() and name
            and not name.startswith(("/",".","-")) and "://" not in name and not CLOUD.search(name))

def hosted(row):
    return any(row.get(k) for k in ("remote_model","remote_host","cloud","is_cloud","is_remote","hosted")) or any(
        CLOUD.search(str(row.get(k,""))) for k in ("source","provider","type","owned_by"))

def catalog(engine,port):
    number,key=endpoint(engine,port)
    data=query(number,"/api/tags" if engine=="Ollama" else "/v1/models",key)
    rows=data.get("models" if engine=="Ollama" else "data")
    if type(rows) is not list:
        raise UserError("This local server does not provide a compatible model list.")
    models={}
    for row in rows:
        if type(row) is not dict or hosted(row):
            continue
        name=row.get("name") if engine=="Ollama" else row.get("id")
        if not valid(name):
            continue
        if engine=="Ollama" and not row.get("digest"):
            continue
        if name in models:
            raise UserError("The local server returned duplicate model identifiers.")
        models[name]=hashlib.sha256(json.dumps([engine,port,name,row.get("digest","")]).encode()).hexdigest()
    if not models:
        raise UserError("No eligible local chat models found. Start a local model and check the runtime.")
    return models

def selected(engine,port,name):
    if not valid(name):
        raise UserError("Choose an installed local model by its exact identifier.")
    versions=catalog(engine,port)
    if name not in versions:
        raise UserError("The selected model is absent or no longer local. No substitute used.")
    if engine=="Ollama":
        detail=query(port,"/api/show",payload={"model":name})
        if hosted(detail) or not detail.get("model_info") or (
                detail.get("capabilities") and "completion" not in detail["capabilities"]):
            raise UserError("Ollama must provide a locally installed text generation model.")
    return versions[name]

def config():
    try:
        obj=json.loads(p.read_file(config_path(),8192))
        if set(obj)!={"engine","port","model","fingerprint","root"} or not valid(obj["model"]):
            raise ValueError
        engine_port(obj["engine"],obj["port"])
        if not Path(obj["root"]).is_absolute() or not re.fullmatch("[0-9a-f]{64}",obj["fingerprint"]):
            raise ValueError
        return obj
    except (OSError,TypeError,ValueError,KeyError,UserError) as exc:
        raise UserError("Open Local model to select a trusted local Hermes installation and model.") from exc

def launch(spec,job=None):
    runtime=installation(spec["root"])
    with tempfile.TemporaryDirectory(prefix="isolated-",dir=p.private_dir(p.STATE)) as work:
        env=host.environment(work,work)
        env.update(HERMES_HOME=str(Path(work)/"hermes"),HERMES_DISABLE_PLUGINS="1",HERMES_IGNORE_RULES="1",
                   HERMES_SKIP_DOTENV="1",HERMES_SKIP_UPDATE_CHECK="1",HERMES_QUIET="1",HF_HUB_OFFLINE="1",
                   NO_PROXY="*",DO_NOT_TRACK="1",OTEL_SDK_DISABLED="true")
        params={"src":runtime["src"],"job":job}
        if job is not None:
            if selected(spec["engine"],spec["port"],spec["model"])!=spec["fingerprint"]:
                raise UserError("Model changed. Select it again before running jobs.")
            number,key=endpoint(spec["engine"],spec["port"])
            params.update(model=spec["model"],port=number,key=key)
        try:
            r=subprocess.run([runtime["python"],"-IB",str(HERE/"inference.py")],cwd=work,env=env,
                             input=json.dumps(params).encode(),capture_output=True,timeout=300 if job else 40)
            if r.returncode or len(r.stdout)>65536:
                raise ValueError
            data=json.loads(r.stdout)
            if job is None and data.get("ready") is True:
                return data
            if (job is None or data.get("model")!=spec["model"] or data.get("tools")!=0 or
                    not isinstance(data.get("text"),str) or not data["text"].strip()):
                raise ValueError
            return data
        except (ValueError,AttributeError,OSError,subprocess.SubprocessError) as exc:
            raise UserError("Hermes Agent or its Python dependencies could not load." if job is None else
                            "The selected local model did not return a valid tool-free Hermes result.") from exc

def configure(engine,port,name,root,confirmed):
    if existing():
        raise UserError("An existing queue owns model selection. Its configuration is unchanged.")
    if confirmed is not True:
        raise UserError("Confirm this server performs inference locally without cloud forwarding.")
    spec=dict(engine=engine,port=port,model=name,root=installation(root)["root"],
              fingerprint=selected(engine,port,name))
    launch(spec)
    with p.locked() as settings:
        if existing():
            raise UserError("Existing queue detected. No changes made.")
        try:
            with host.file_lock(p.STATE/"portable.lock",False):
                if settings["text"]:
                    # Old queued work must never migrate to a different model.
                    settings["text"]=False
                    p.atomic_json(p.STATE/"permissions.json",settings)
                p.atomic_json(config_path(),spec)
        except BlockingIOError:
            raise UserError("Stop the portable worker before changing models.")
    return spec

def check(spec):
    installation(spec["root"])
    if selected(spec["engine"],spec["port"],spec["model"])!=spec["fingerprint"]:
        raise UserError("Local model changed. Select it again in settings.")
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
