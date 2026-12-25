# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
import json,sys,secrets,time
import hashlib,math,re,select,os
STANDING_TASKS={"summarize":"Summarize only the supplied text in plain English.","classify":"Classify the supplied text by its content in one short phrase.","proofread":"Proofread only the supplied text, preserving meaning."}
def standing_unique(items):
    obj={}
    for k,v in items:
        if k in obj:raise ValueError("duplicate standing JSON key")
        obj[k]=v
    return obj
def reject_constant(value):
    raise ValueError("non-finite JSON constant")
def strict_json(raw):
    if isinstance(raw,bytes):raw=raw.decode("utf-8",errors="strict")
    return json.loads(raw,object_pairs_hook=standing_unique,parse_constant=reject_constant)
def standing_frame(raw):
    if not isinstance(raw,str) or len(raw.encode())>16384:raise ValueError("standing frame exceeds bound")
    job=strict_json(raw)
    if type(job) is not dict or set(job)!={"kind","task","text","port","standing"}:raise ValueError("invalid standing frame")
    meta=job["standing"];body={k:job[k] for k in ("kind","task","text")}
    canonical=json.dumps(body,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    if type(meta) is not dict or set(meta)!={"dispatch","payload_sha","epoch","expires"}:raise ValueError("invalid standing metadata")
    if not all(isinstance(meta.get(k),str) and re.fullmatch(r"[a-f0-9]{64}",meta[k]) for k in ("dispatch","payload_sha")):raise ValueError("standing hash required")
    if hashlib.sha256(canonical).hexdigest()!=meta["payload_sha"]:raise ValueError("standing payload mismatch")
    if type(meta["epoch"]) is not int or meta["epoch"]<1 or type(meta["expires"]) not in (int,float) or not math.isfinite(meta["expires"]) or not time.time()<meta["expires"]:raise ValueError("standing lease invalid")
    if body["kind"] not in STANDING_TASKS or body["task"]!=STANDING_TASKS[body["kind"]] or not isinstance(body["text"],str) or not 0<len(body["text"].encode())<=2048 or type(job["port"]) is not int or not 0<=job["port"]<=65535:raise ValueError("standing task scope")
    return job,meta
def standing_barrier(meta,readline=None,emit=None,clock=time.time,mono=time.monotonic):
    # Default stream objects are the dedicated private pipes of our existing
    # parent. Test streams can be injected only in an isolated fixture.
    if readline is None:
        # TIMESTAMP START 2026-12-24T16:29:36-05:00 | REVISION R000103
        def readline(seconds):
            # One-shot child: the parent sends the initial job, then waits for
            # the readiness nonce before writing the permit. No pipelining.
            if os.name!="posix":raise RuntimeError("verified native permit adapter required")
            fd=sys.stdin.fileno();os.set_blocking(fd,False);end=mono()+seconds;buf=bytearray()
            try:
                while b"\n" not in buf:
                    remain=end-mono()
                    if remain<=0:raise TimeoutError("standing readiness expired")
                    if not select.select([fd],[],[],remain)[0]:raise TimeoutError("standing readiness expired")
                    try:chunk=os.read(fd,min(4096,8193-len(buf)))
                    except BlockingIOError:continue
                    if not chunk:raise ValueError("standing permit missing")
                    buf.extend(chunk)
                    if len(buf)>8192:raise ValueError("standing permit exceeds bound")
                if not buf.endswith(b"\n") or buf.count(b"\n")!=1:raise ValueError("unexpected permit output")
                return bytes(buf).decode("utf-8",errors="strict")
            finally:os.set_blocking(fd,True)
        # TIMESTAMP END 2026-12-24T16:29:36-05:00 | REVISION R000103
    if emit is None:
        def emit(value):
            sys.__stdout__.write(json.dumps(value,separators=(",",":"))+"\n");sys.__stdout__.flush()
    # TIMESTAMP START 2026-12-24T15:10:47-05:00 | REVISION R000087
    # A longer child wait is not execution authority; exact permit remains
    # single-use, parent-side signed proof/route freshness remain tighter.
    now=clock();end=min(now+90,meta["expires"]);until=mono()+max(0,end-now)
    # TIMESTAMP END 2026-12-24T15:10:47-05:00 | REVISION R000087
    if not now<end:raise RuntimeError("standing grant expired")
    frame={"dispatch":meta["dispatch"],"payload_sha":meta["payload_sha"],"epoch":meta["epoch"],
           "nonce":secrets.token_hex(32),"deadline":end}
    emit(dict(frame,standing_ready=True))
    raw=readline(max(0,until-mono()))
    if not isinstance(raw,str) or len(raw.encode())>8192:raise ValueError("invalid standing permit")
    permit=strict_json(raw)
    if permit!=dict(frame,permit="invoke") or not now<=clock()<end or not mono()<until:raise RuntimeError("standing permit absent, stale or mismatched")
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
