"""Conservative amendment comparison; never grants new-version authority.

Callers derive complete dependency records from canonical source, not client input.
A citation's evidence must bind its content, not merely a paragraph identifier.
"""
import hashlib
import json
import re

def _encoded(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()

def _hash(x):
    return hashlib.sha256(_encoded(x)).hexdigest()

def witness(manifest,row):
    """Bind the reviewed decision to this workspace and this exact source revision."""
    return _hash([manifest[k] for k in ("workspace","study","version","source_sha256","catalogue_sha256")]+[row])

def _index(m):
    if not all(isinstance(m.get(k),str) and m[k].strip() for k in ("workspace","study","version")):
        raise ValueError("invalid study/version scope")
    if not all(re.fullmatch("[0-9a-f]{64}",m.get(k,"")) for k in ("source_sha256","catalogue_sha256")):
        raise ValueError("invalid source or catalogue pin")
    out={}
    for r in m["rows"]:
        k=r.get("key")
        if not isinstance(k,str) or not k.strip() or k in out:raise ValueError("missing or duplicate identity")
        out[k]=r
    return out

def compare_amendment(previous,current,approved):
    """Compare two caller-selected adjacent versions. Unchanged never means auto-approved."""
    a,b=_index(previous),_index(current)
    if any(previous[k]!=current[k] for k in ("workspace","study")) or previous["version"]==current["version"]:
        raise ValueError("require separate versions within the same workspace/study")
    if set(approved)-set(a):raise ValueError("decision outside prior scope")
    fields=("activity","form","scope","evidence","fields","route","schedule")
    statuses={}
    for k in sorted(set(a)|set(b)):
        if k not in a:status="new"
        elif k not in b:status="removed"
        elif k not in approved:status="not_previously_approved"
        elif (all(a[k].get(f) for f in fields) and _encoded(a[k])==_encoded(b[k])
              and previous["catalogue_sha256"]==current["catalogue_sha256"]
              and approved[k]==witness(previous,a[k])):
            status="eligible_for_reconfirmation"
        else:status="review_required"
        statuses[k]=status
    return statuses

def rebuild_matches(incremental,clean):
    """Exact logical artifact parity. No normalization that drops changed rows or provenance."""
    return _encoded(incremental)==_encoded(clean)
