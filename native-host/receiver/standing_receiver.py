# TIMESTAMP START 2026-12-24T20:53:22-05:00 | REVISION R000150
"""One-shot standing receiver component. No listener, installer, or dispatch authority.

Only a trusted local host with a verified model and a contained process may call
this component. The caller supplies the exact expected model/port and, if needed,
the local credential in memory; no provider configuration is accepted from the job.
"""
import contextlib
import os
from pathlib import Path
import site
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"core"))
from backend_contract import standing_frame,standing_barrier
import inference

def invoke_standing(raw, *, source, expected_model, expected_port, local_key="",
                    read_permit=None, emit_ready=None):
    # Transport callbacks are trusted child-side OS pipe bindings, never values
    # supplied by a card, a remote requester, or a model.
    if (read_permit is None)!=(emit_ready is None):
        raise ValueError("complete trusted transport required")
    if type(expected_port) is not int or not 1<=expected_port<=65535:
        raise ValueError("verified local endpoint required")
    if type(expected_model) is not str or not expected_model.strip() or len(expected_model.encode())>256:
        raise ValueError("verified local model required")
    if type(local_key) is not str or len(local_key.encode())>4096:
        raise ValueError("invalid local credential")
    source=Path(source)
    if not source.is_absolute() or not (source/"run_agent.py").is_file():
        raise ValueError("installed agent source required")
    source=source.resolve(strict=True)
    job,meta=standing_frame(raw)
    if job["port"]!=expected_port:
        raise ValueError("standing endpoint does not match the authorized endpoint")
    if any(os.environ.get(k)!="1" for k in ("HERMES_DISABLE_PLUGINS","HERMES_IGNORE_RULES","HERMES_SKIP_DOTENV","HERMES_SKIP_UPDATE_CHECK","HF_HUB_OFFLINE")):
        raise ValueError("isolated local worker settings required")
    inference.require_isolated_home()
    inference.fence(expected_port)
    # The parent must pin the installation, including its dependencies. On Windows
    # the direct base interpreter preserves process identity; only after the audit
    # fence is active may its installed venv package directory be loaded.
    if os.name=="nt":
        deps=source/"venv"/"Lib"/"site-packages"
        if not deps.is_dir():raise ValueError("installed Windows agent dependencies required")
        site.addsitedir(str(deps))
    sys.path.insert(0,str(source))
    with contextlib.redirect_stdout(sys.stderr):
        from run_agent import AIAgent
        import httpx
    # No inference or payload is supplied to the Agent until the exact,
    # bounded, fresh permit from the authenticated parent has been accepted.
    standing_barrier(meta,readline=read_permit,emit=emit_ready)
    with contextlib.redirect_stdout(sys.stderr):
        result=inference.main(dict(src=str(source),job={k:job[k] for k in ("kind","task","text")},
                                   model=expected_model,port=expected_port,key=local_key))
    if (type(result) is not dict or result.get("model")!=expected_model or
            type(result.get("tools")) is not int or result["tools"]!=0 or
            type(result.get("text")) is not str or not result["text"].strip() or
            len(result["text"].encode())>2048):
        raise ValueError("unverified standing result")
    return {k:result[k] for k in ("model","tools","text")}
# TIMESTAMP END 2026-12-24T20:53:22-05:00 | REVISION R000150
