# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
import hashlib,json,re
SAFE = re.compile(r"[A-Za-z0-9._:/~-]{1,200}\Z")
class Refusal(Exception): pass

def require(condition, reason):
    if not condition: raise Refusal(reason)

def ident(value):
    require(isinstance(value, str) and SAFE.fullmatch(value), "invalid identifier")
    return value

def serial(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(value):
    return hashlib.sha256(serial(value).encode()).hexdigest()

# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
