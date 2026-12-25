# TIMESTAMP START 2026-12-24T15:35:20-05:00 | REVISION R000092
# TIMESTAMP START 2026-12-24T11:55:28-05:00 | REVISION R000053
"""Bounded local Sourcebook exact-search adapter contract.

No provider, credentials, model fallback, filesystem reads or network in this
adapter. The trusted caller must construct an isolated native plugin profile
from only the approved pinned sources, and supply live authority/egress
checks. Do not expose this as a generic native dispatch endpoint.
"""
from dataclasses import dataclass
import json
import re
from broker import digest, require

HEX = re.compile(r"[0-9a-f]{64}\Z")
NB = re.compile(r"nb_[0-9a-f]{10}\Z")
SRC = re.compile(r"s_[0-9a-f]{10}\Z")
TOOL = "sourcebook_search"

@dataclass(frozen=True)
class ExactPlan:
    notebook: str
    sources: tuple
    query: str
    limit: int

    @property
    def arguments(self):
        return {"notebook":self.notebook,"source_ids":[sid for sid,_ in self.sources],
                "query":self.query,"mode":"exact","k":self.limit}

    @property
    def fingerprint(self):
        return digest({"tool":TOOL,"arguments":self.arguments,
                       "pinned_sources":[list(x) for x in self.sources]})

def exact_plan(notebook, sources, query, limit=5):
    require(isinstance(notebook,str) and NB.fullmatch(notebook),"specific notebook required")
    require(isinstance(sources,list) and 1<=len(sources)<=8,"specific sources required")
    seen=set();bound=[]
    for s in sources:
        require(isinstance(s,dict) and set(s)=={"id","sha256"},"invalid pinned source")
        sid,sha=s["id"],s["sha256"]
        require(isinstance(sid,str) and SRC.fullmatch(sid) and sid not in seen,"invalid or repeated source")
        require(isinstance(sha,str) and HEX.fullmatch(sha),"missing source content hash")
        seen.add(sid);bound.append((sid,sha))
    require(isinstance(query,str) and query==query.strip() and 1<=len(query)<=200
            and all(ch.isprintable() for ch in query),"bounded literal query required")
    require(type(limit) is int and 1<=limit<=5,"result limit invalid")
    return ExactPlan(notebook,tuple(bound),query,limit)

def reduce_result(plan,raw):
    """Never return the native full chunk, arbitrary plugin prose, or other sources."""
    require(isinstance(raw,str) and len(raw.encode())<=256_000,"invalid native response")
    try: payload=json.loads(raw)
    except (ValueError,TypeError): require(False,"invalid native JSON")
    require(isinstance(payload,dict) and payload.get("mode")=="exact" and payload.get("query")==plan.query
            and not payload.get("error"),"unexpected native result")
    hits=payload.get("hits"); groups=payload.get("by_source")
    require(isinstance(hits,list) and isinstance(groups,list) and len(hits)<=plan.limit,"bad hits")
    require(type(payload.get("sources_scanned")) is int and payload["sources_scanned"]==len(plan.sources),
            "missing or unexpected selected source")
    require(type(payload.get("total_hits")) is int and payload["total_hits"]==len(hits),"bad hit count")
    allowed={sid for sid,_ in plan.sources}
    reduced=[]
    for hit in hits:
        require(isinstance(hit,dict) and hit.get("source_id") in allowed,"out-of-scope result")
        snip=hit.get("snippet")
        require(isinstance(snip,str) and len(snip)<=800,"invalid snippet")
        # No raw chunk or unneeded source metadata leaves this boundary.
        reduced.append({"source_id":hit["source_id"],"snippet":snip})
    group_ids=[]
    for group in groups:
        require(isinstance(group,dict) and group.get("source_id") in allowed,"out-of-scope summary")
        group_ids.append(group["source_id"])
    require(len(set(group_ids))==len(group_ids) and set(group_ids)=={h["source_id"] for h in reduced},
            "source summary mismatch")
    return {"mode":"exact","sources_scanned":len(plan.sources),"hits":reduced,
            "request_digest":plan.fingerprint}

def invoke_exact(plan, expected_fingerprint, *, verify_live_lease,
                 verify_isolated_pins, native_dispatch):
    """Adapters must prove the actual current lease and isolated source bytes at egress.
    A callback is a trusted process boundary, not an assertion from a plugin/model/card.
    The returned result stays within the caller's authorized data destination.
    """
    require(isinstance(plan,ExactPlan) and plan.fingerprint==expected_fingerprint,"material request changed")
    require(all(callable(x) for x in (verify_live_lease,verify_isolated_pins,native_dispatch)),
            "trusted adapters required")
    require(verify_live_lease(plan.fingerprint) is True and verify_isolated_pins(plan.sources) is True,
            "missing live authority or isolated pinned copies")
    # Fixed tool, exact known args, no dispatch to any other tool/model/shell.
    result=native_dispatch(TOOL,plan.arguments)
    require(verify_live_lease(plan.fingerprint) is True and verify_isolated_pins(plan.sources) is True,
            "authority or pinned input changed during call")
    return reduce_result(plan,result)
# TIMESTAMP END 2026-12-24T11:55:28-05:00 | REVISION R000053
# TIMESTAMP END 2026-12-24T15:35:20-05:00 | REVISION R000092
