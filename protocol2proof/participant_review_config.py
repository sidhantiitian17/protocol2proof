"""Explicit local participant selection, never environment discovery or web upload."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from .nomination_compat import read_recipe
from .no_bc_diagnostic import load_routes
from .recall_dev import canonical, digest
from .service import StudyCatalog

def _local_file(path, limit):
    p=Path(path)
    if not p.is_file() or p.is_symlink() or p.stat().st_size>limit:
        raise ValueError("invalid participant source")
    with p.open("rb") as f:
        b=f.read(limit+1)
    if len(b)>limit:raise ValueError("participant source exceeds limit")
    return b

def load_settings(path):
    cfg=json.loads(_local_file(path,65536))
    if not isinstance(cfg,dict):raise ValueError("invalid configuration")
    for k in ("kit","recipe","routes"):
        if not isinstance(cfg.get(k),str) or not Path(cfg[k]).is_absolute():
            raise ValueError("configuration requires absolute, explicitly chosen paths")
    return cfg

def selection(cfg,origin):
    if cfg is None:return None,StudyCatalog()
    url=urlsplit(origin)
    if url.scheme!="https" or url.hostname not in {"localhost","127.0.0.1","::1"}:
        raise ValueError("private participant mode must be loopback HTTPS")
    if not isinstance(cfg,dict) or set(cfg)!={"kit","kit_sha256","recipe","recipe_sha256","routes","routes_sha256","studies"}:
        raise ValueError("invalid private participant configuration")
    names=cfg["studies"]
    if not isinstance(names,list) or not names or len(set(names))!=len(names) or not all(
            isinstance(x,str) and re.fullmatch(r"[A-Z]{2,12}-[0-9]{2,8}:[0-9]+\.[0-9]+",x) for x in names):
        raise ValueError("explicit unique participant versions required")
    k=Path(cfg["kit"]); kit_digest=hashlib.sha256(_local_file(k,32*1024*1024)).hexdigest()
    if kit_digest!=cfg["kit_sha256"]:raise ValueError("participant kit pin mismatch")
    cat=StudyCatalog(k)
    available={r['id']+':'+v for r in cat.list()['studies'] for v in r['versions'] if r['source']=='private_participant_kit'}
    if not set(names)<=available:raise ValueError("selection not available in chosen kit")
    reg=dict(cfg,kit=k,recipe=read_recipe(_local_file(cfg["recipe"],65536),cfg["recipe_sha256"]),
             routes=load_routes(_local_file(cfg["routes"],65536),cfg["routes_sha256"]))
    reg['namespace']=digest(canonical([kit_digest,cfg["recipe_sha256"],cfg["routes_sha256"]]))
    return reg,cat
