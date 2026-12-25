# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T12:23:30-05:00 | REVISION R000054
"""Bounded text-only Bibliothèque corpus adapter; isolated job roots only.

The broker's trusted adapter, not card/model text, supplies the immutable
dispatch, pinned input bytes and live lease. A native plugin process must have
physical egress denial and no unrelated data. The only permitted mutation is
creating a new derived job-local text index. No general plugin endpoint.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import stat
from broker import digest, require

HEX = re.compile(r"[0-9a-f]{64}\Z")
URI = re.compile(r"note://local/[A-Za-z0-9-]{1,100}\Z")

@dataclass(frozen=True)
class SemanticPlan:
    dispatch: str
    sources: tuple
    query: str
    limit: int

    @property
    def fingerprint(self):
        return digest({"dispatch":self.dispatch,"sources":list(self.sources),
                       "query":self.query,"limit":self.limit,"template":"bibliotheque-local-text-only"})

def semantic_plan(dispatch,sources,query,limit=3):
    require(isinstance(dispatch,str) and HEX.fullmatch(dispatch),"exact dispatch required")
    require(isinstance(sources,list) and 1<=len(sources)<=8,"bounded source list required")
    require(all(isinstance(s,str) and HEX.fullmatch(s) for s in sources),"exact hashes required")
    require(len(set(sources))==len(sources),"duplicate source hash")
    require(isinstance(query,str) and query==query.strip() and 1<=len(query)<=200
            and all(ch.isprintable() for ch in query),"bounded query required")
    require(type(limit) is int and 1<=limit<=5,"result limit")
    return SemanticPlan(dispatch,tuple(sources),query,limit)

def _new_corpus(base,dispatch):
    """Trusted base must be private, absolute, canonical and dedicated.
    Refuse reused roots including symlinks, rather than risk state sharing.
    """
    path=Path(base)
    require(path.is_absolute() and path.resolve(strict=True)==path and path.is_dir(),"invalid isolated base")
    require(os.name=='posix' and hasattr(os,'O_NOFOLLOW') and hasattr(os,'O_DIRECTORY'),'verified POSIX file pin adapter required')
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        root_stat=os.fstat(fd)
        require(stat.S_IMODE(root_stat.st_mode)&0o077==0,"base not private")
        try:os.mkdir(dispatch,0o700,dir_fd=fd)
        except FileExistsError:require(False,"dispatch corpus already exists; reconcile")
        root=path/dispatch
        meta=os.stat(dispatch,dir_fd=fd,follow_symlinks=False)
        require(stat.S_ISDIR(meta.st_mode) and root.resolve(strict=True)==root,"invalid new corpus")
        return root,(meta.st_dev,meta.st_ino)
    finally:os.close(fd)

def _same_corpus(root,identity):
    try:
        info=root.lstat()
        return stat.S_ISDIR(info.st_mode) and root.resolve(strict=True)==root and (
            info.st_dev,info.st_ino)==identity
    except OSError:return False

def invoke_semantic(plan,expected_fingerprint,inputs,base,*,
                    verify_live_lease,verify_local_isolation,add_note,search_notes):
    """Only trusted callbacks call the installed functions. Check before each
    derived write and retrieval, and after the result. Refuse stale/reused
    directories, unexpected URI and oversized text. Keep held job roots for
    reconciliation; no automatic deletion or permission changes.
    """
    require(isinstance(plan,SemanticPlan) and plan.fingerprint==expected_fingerprint,"request changed")
    require(isinstance(inputs,list) and len(inputs)==len(plan.sources),"pinned input count mismatch")
    texts=[]
    for raw,sha in zip(inputs,plan.sources):
        require(isinstance(raw,bytes) and 1<=len(raw)<=32_000
                and hashlib.sha256(raw).hexdigest()==sha,"unverified source bytes")
        try:text=raw.decode("utf-8")
        except UnicodeError:require(False,"not UTF-8 text")
        require(bool(text.strip()),"empty source")
        texts.append(text)
    require(all(callable(f) for f in (verify_live_lease,verify_local_isolation,add_note,search_notes)),
            "trusted local adapters required")
    require(verify_live_lease(plan.fingerprint) is True and verify_local_isolation() is True,
            "local scope is not verified")
    root,identity=_new_corpus(base,plan.dispatch)
    def check():
        require(verify_live_lease(plan.fingerprint) is True and verify_local_isolation() is True
                and _same_corpus(root,identity),"lease or isolated derived corpus changed")
    allowed={}
    for sha,text in zip(plan.sources,texts):
        check()
        receipt=add_note(root,text)
        require(isinstance(receipt,dict) and type(receipt.get("rows")) is int and receipt["rows"]==1,
                "native index write not verified")
        uri=receipt.get("uri")
        require(isinstance(uri,str) and URI.fullmatch(uri) and uri not in allowed,"unexpected native note receipt")
        allowed[uri]=sha
    check()
    raw=search_notes(root,plan.query,plan.limit)
    check()
    require(isinstance(raw,list) and len(raw)<=plan.limit,"unexpected result count")
    output=[];seen=set()
    for hit in raw:
        require(isinstance(hit,dict),"invalid native hit")
        uri=hit.get("uri");snippet=hit.get("snippet")
        require(isinstance(uri,str) and uri in allowed and uri not in seen,"cross-corpus or duplicate result")
        require(isinstance(snippet,str) and len(snippet)<=32_000,"bad snippet")
        # No native path, embedded vector, thumbnail, arbitrary extra metadata.
        output.append({"source_sha256":allowed[uri],"snippet":snippet[:800]})
        seen.add(uri)
    return {"request_digest":plan.fingerprint,"hits":output,"indexed_sources":len(allowed)}
# TIMESTAMP END 2026-12-24T12:23:30-05:00 | REVISION R000054
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
