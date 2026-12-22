"""Bounded operational configuration for a registered local build and report.

Configuration selects complete builds and filters the report view only. It cannot
change protocol facts, edit checks, evidence requirements or clinical decisions.
"""
import argparse
from hashlib import sha256
import json
import os
import re
import sys
from .service import FAMILIES, StudyCatalog

SCHEMA = "p2p.ops.v1"
MAX_CONFIG_BYTES = 16_384


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",",":"),
                             ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def parse(raw: bytes) -> dict:
    if len(raw)>MAX_CONFIG_BYTES: raise ValueError("Configuration too large.")
    def unique(items):
        obj={}
        for k,v in items:
            if k in obj: raise ValueError("Duplicate configuration property.")
            obj[k]=v
        return obj
    return normalized(json.loads(raw,object_pairs_hook=unique))


def normalized(config: dict) -> dict:
    if (not isinstance(config,dict) or set(config)!={"schema","selections","show_families","max_unresolved_rows"}
        or config["schema"]!=SCHEMA): raise ValueError("Unsupported operational configuration.")
    cap=config["max_unresolved_rows"]
    if type(cap)!=int or not 0<=cap<=1_000_000: raise ValueError("Invalid unresolved-row budget.")
    families=config["show_families"]
    if not isinstance(families,list) or not 1<=len(families)<=len(FAMILIES) or not all(
        isinstance(f,str) and f in FAMILIES for f in families) or len(set(families))!=len(families):
        raise ValueError("Expected a nonempty unique set of supported families.")
    selections=config["selections"]
    if not isinstance(selections,list) or not 1<=len(selections)<=16:
        raise ValueError("Expected 1-16 registered study/version selections.")
    clean=[]; seen=set()
    for s in selections:
        if not isinstance(s,dict) or set(s) not in ({"study","version"},{"study","version","source_sha256"}):
            raise ValueError("Unsupported selection transformation.")
        keys=[]
        for field in ("study","version"):
            if not isinstance(s[field],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}",s[field]):
                raise ValueError("Expected a study/version key, not a path.")
            keys.append(s[field])
        key=tuple(keys)
        if key in seen: raise ValueError("Repeated study/version selection.")
        seen.add(key)
        if "source_sha256" in s and (not isinstance(s["source_sha256"],str) or
                                     not re.fullmatch(r"[0-9a-f]{64}",s["source_sha256"])):
            raise ValueError("Invalid source pin.")
        clean.append(dict(s))
    return {"schema":SCHEMA,"selections":sorted(clean,key=lambda s:(s["study"],s["version"])),
            "show_families":sorted(families),"max_unresolved_rows":cap}


def pin(config: dict) -> str:
    return _digest(normalized(config))


def _unresolved(row):
    return bool(row.get("classification") not in {"Reused","Modified","New"} or
                row.get("uncertain") or row.get("unresolved") or row.get("ambiguities"))


def run(config: dict, expected_sha256: str, catalog: StudyCatalog) -> dict:
    norm=normalized(config)
    ident=_digest(norm)
    if ident!=expected_sha256: raise ValueError("Configuration pin mismatch.")
    registered={(s["id"],v):s["source"] for s in catalog.list()["studies"] for v in s["versions"]}
    # Validate every requested key before starting the first compilation.
    for sel in norm["selections"]:
        pair=sel["study"],sel["version"]
        if pair not in registered: raise ValueError("Study/version not registered.")
        if registered[pair]!="synthetic" and "source_sha256" not in sel:
            raise ValueError("Private registered builds require their original source digest.")
    studies=[]
    for sel in norm["selections"]:
        build=catalog.build(sel["study"],sel["version"])
        source=build["source_binding"]["protocol_sha256"]
        if "source_sha256" in sel and sel["source_sha256"]!=source: raise ValueError("Registered source pin mismatch.")
        rows=build["artifacts"]
        counts={f:{"rows":len(rows[f]),"unresolved":sum(map(_unresolved,rows[f]))} for f in FAMILIES}
        studies.append({"study":sel["study"],"version":sel["version"],"source_sha256":source,
                       "build_sha256":_digest(build),"build_config_sha256":ident,
                       "families":{f:counts[f] for f in norm["show_families"]},
                       "all_families_unresolved":sum(v["unresolved"] for v in counts.values())})
    total=sum(s["all_families_unresolved"] for s in studies)
    report={"schema":"p2p.ops-report.v1","config_sha256":ident,"studies":studies,
            "all_studies_unresolved":total,"max_unresolved_rows":norm["max_unresolved_rows"],
            "status":"WITHIN_BUDGET" if total<=norm["max_unresolved_rows"] else "OVER_BUDGET",
            "clinical_approval":False,"scope":"Operational draft backlog; not clinical validation."}
    return {**report,"run_sha256":_digest(report)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    opts=p.add_mutually_exclusive_group(required=True)
    opts.add_argument("--pin",action="store_true",help="Print normalized configuration SHA-256")
    opts.add_argument("--expect-sha256",help="Run only this pinned operational configuration")
    p.add_argument("--use-configured-kit",action="store_true",
                   help="Additionally use the operator's existing P2P_LOCAL_KIT local registration")
    a=p.parse_args()
    try:
        c=parse(sys.stdin.buffer.read(MAX_CONFIG_BYTES+1))
        if a.pin:
            print(pin(c))
            return 0
        if pin(c)!=a.expect_sha256: raise ValueError("Configuration pin mismatch.")
        kit=os.environ.get("P2P_LOCAL_KIT") if a.use_configured_kit else None
        if a.use_configured_kit and not kit: raise ValueError("No operator kit configured.")
        report=run(c,a.expect_sha256,StudyCatalog(kit))
    except (ValueError,KeyError,OSError,RecursionError) as exc:
        p.exit(2,f"Configuration refused: {exc}\n")
    print(json.dumps(report,sort_keys=True,indent=2))
    return 0 if report["status"]=="WITHIN_BUDGET" else 1

if __name__=="__main__": raise SystemExit(main())
