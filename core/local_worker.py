# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
"""Generic bounded local backend adapter contract, not a model installer."""
from backend_contract import standing_frame,standing_barrier
def run_bound(raw,prepare_local,invoke_local,*,readline=None,emit=None):
    # Host integration supplies a verified tool-free loopback/local backend.
    # Preparing it must never send the actual prompt or cause paid inference.
    job,meta=standing_frame(raw)
    backend=prepare_local()
    standing_barrier(meta,readline=readline,emit=emit)
    result=invoke_local(backend,job["task"],job["text"])
    if not isinstance(result,str) or len(result.encode())>2048:
        raise ValueError("bounded text result required")
    return result
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
