# TIMESTAMP START 2026-12-20T09:37:22-05:00 | REVISION R005300
"""Private per-account grants. Only the local owner UI changes them."""
import contextlib
# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
import host
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile

HOME = Path.home()
STATE = HOME / ".local/share/hermes-local-jobs"
HELPER = HOME / ".local/bin/hermes-handoff"
OUTPUT = HOME / "Hermes Local Jobs" / "Searchable PDFs"
TOKEN = re.compile("[a-f0-9]{32}")
SWITCHES = {
    "text": "Run local text jobs",
    "read": "Read PDFs explicitly selected for OCR",
    "save": "Save searchable PDF copies locally",
}
LIMITS = {"chars": 6000, "files": 12}
DEFAULTS = {"version": 1, **dict.fromkeys(SWITCHES, False), **LIMITS}

class UserError(Exception):
    pass

def token(value):
    if type(value) is not str or not TOKEN.fullmatch(value):
        raise UserError("Use the original 32-character job token.")
    return value

def private_dir(path):
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    try:
        host.check_windows()
        host.no_reparse(path)
    except OSError as exc:
        raise UserError(str(exc)) from exc
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    s = path.lstat()
    if not stat.S_ISDIR(s.st_mode) or not host.protected(path,s):
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        raise UserError("A private owner-only folder is required.")
    return path

def read_file(path, limit, private=True):
    try:
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        fd = host.open_input(path)
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    except OSError as ex:
        raise UserError("Input missing, expired or not an ordinary file.") from ex
    with os.fdopen(fd, "rb") as stream:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or not 0 < s.st_size <= limit:
            raise UserError("Invalid file or size limit exceeded.")
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        # TIMESTAMP START 2026-12-24T18:09:56-05:00 | REVISION R000116
        if private and (s.st_nlink != 1 or not host.protected(path,s,fd=stream.fileno())):
        # TIMESTAMP END 2026-12-24T18:09:56-05:00 | REVISION R000116
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
            raise UserError("The local file is not private.")
        data = stream.read(limit + 1)
        if len(data) != s.st_size:
            raise UserError("File changed while reading.")
        return data

def new_file(path, data):
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    host.no_reparse(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os,"O_NOFOLLOW",0) | getattr(os,"O_BINARY",0)
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    with os.fdopen(os.open(path, flags, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())

def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        out.write(json.dumps(value).encode())
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)

def validate(p):
    if type(p) is not dict or p.keys() != DEFAULTS.keys() or type(p["version"]) is not int or p["version"] != 1:
        raise UserError("Invalid settings. Local jobs locked.")
    for k in SWITCHES:
        if p[k] is not False:
            token(p[k])
    for k, limit in LIMITS.items():
        if type(p[k]) is not int or not 1 <= p[k] <= limit:
            raise UserError(f"Choose a value from 1 to {limit}.")
    return p

@contextlib.contextmanager
def locked():
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    # Preserve the existing worker's directory lock on POSIX.
    with host.state_lock(private_dir(STATE)):
        path = STATE / "permissions.json"
        if os.path.lexists(path):
            try:
                prefs = validate(json.loads(read_file(path, 2047)))
            except ValueError as exc:
                raise UserError("Unreadable settings. Local jobs locked.") from exc
        else:
            prefs = DEFAULTS.copy()
        yield prefs
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304

def public(p):
    return {**{key: bool(p[key]) for key in SWITCHES}, **{key: p[key] for key in LIMITS}}

def owner_change(key, value):
    with locked() as p:
        if key in SWITCHES and type(value) is bool:
            if value != bool(p[key]):
                p[key] = secrets.token_hex(16) if value else False
        elif key in LIMITS and type(value) is int:
            if value < p[key]:
                related = "text" if key == "chars" else "read"
                if p[related]:
                    p[related] = secrets.token_hex(16)
            p[key] = value
        else:
            raise UserError("Unknown setting or invalid value.")
        atomic_json(STATE / "permissions.json", validate(p))
        return public(p)

def require(p, key, grant=None):
    if not p[key] or (grant is not None and grant != p[key]):
        raise UserError(f'Blocked. Check “{SWITCHES[key]}” in Hermes Local Jobs settings. '
                        'Revoked jobs cannot resume.')
    return p[key]

def check_pdf(p, job):
    require(p, "read", token(job["read"]))
    if job["save"]:
        require(p, "save", token(job["save"]))
    if not 1 <= len(job["files"]) <= p["files"]:
        raise UserError("PDF count exceeds the owner limit.")
# TIMESTAMP END 2026-12-20T09:37:22-05:00 | REVISION R005300
