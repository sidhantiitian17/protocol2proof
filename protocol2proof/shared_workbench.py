"""Opt-in, authenticated fictional-study workbench. Never mounts the private localhost app."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from threading import RLock
import time
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from .export import build_workbook
from .service import StudyCatalog
from .workflow import ReviewStore, WorkflowError

SESSION_TTL = 1800
COOKIE = "__Host-p2p_session"
SYNTHETIC = frozenset(("lantern:1", "lantern:2", "orbit:1", "lantern-workbook:1"))
UI = Path(__file__).with_name("shared_web")


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _private_dir(path, *, create=False):
    path = Path(path)
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid()):
        raise ValueError("Use a private owner-controlled 0700 state directory.")
    return path


def _db(path):
    return sqlite3.connect(path / "accounts.sqlite", timeout=5)


def provision(state_dir, user, role, workspace, studies, *, participant=None):
    """Offline enrollment; returns a 256-bit random key once. No default accounts."""
    if not all(re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", s) for s in (user, workspace)):
        raise ValueError("Invalid account or workspace identifier.")
    from .participant_review_config import selection
    cfg,_catalog=selection(participant,"https://localhost")
    allowed=set(cfg["studies"]) if cfg else SYNTHETIC
    if role not in {"viewer", "reviewer"} or not studies or not set(studies) <= allowed:
        raise ValueError("Choose one supported role and explicitly scoped study versions.")
    root = _private_dir(state_dir, create=True)
    key = secrets.token_urlsafe(32)
    with closing(_db(root)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS accounts(user TEXT PRIMARY KEY,role TEXT NOT NULL,
                   workspace TEXT NOT NULL, studies TEXT NOT NULL, key_hash TEXT NOT NULL, enabled INTEGER NOT NULL)""")
        # No silent overwrite or role escalation on duplicate enrollment.
        db.execute("INSERT INTO accounts(user,role,workspace,studies,key_hash,enabled) VALUES(?,?,?,?,?,1)",
                   (user, role, workspace, json.dumps(sorted(set(studies))), _digest(key)))
        if cfg:
            db.execute("CREATE TABLE IF NOT EXISTS participant_grants(user TEXT PRIMARY KEY,namespace TEXT NOT NULL)")
            db.execute("INSERT INTO participant_grants VALUES(?,?)",(user,cfg["namespace"]))
    return key


def revoke(state_dir, user):
    """Disable the account, including existing sessions on the next request."""
    with closing(_db(_private_dir(state_dir))) as db, db:
        if db.execute("UPDATE accounts SET enabled=0 WHERE user=?", (user,)).rowcount != 1:
            raise ValueError("Unknown account.")


class _Access:
    def __init__(self, root, now, participant=None):
        self.root, self.now = root, now
        self.participant=participant
        self.lock = RLock()
        self.sessions, self.stores = {}, {}
        with closing(_db(root)) as db:
            db.execute("SELECT user FROM accounts LIMIT 1")

    def _account(self, user):
        with closing(_db(self.root)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM accounts WHERE user=? AND enabled=1", (user,)).fetchone()
            if not row:return None
            a=dict(row)
            if set(json.loads(a["studies"])) <= SYNTHETIC:return a
            if self.participant is None:return None
            binding=db.execute("SELECT namespace FROM participant_grants WHERE user=?", (user,)).fetchone()
            if not binding or binding[0]!=self.participant["namespace"]:return None
            visible=sorted(set(json.loads(a["studies"])) & set(self.participant["studies"]))
            if not visible:return None
            a["studies"]=json.dumps(visible)
            a["workspace_label"]=a["workspace"]
            a["workspace"]+="--"+self.participant["namespace"]
            return a

    def login(self, user, key):
        account = self._account(user)
        expected = account["key_hash"] if account else "0"*64
        if not secrets.compare_digest(_digest(key), expected) or not account:
            raise HTTPException(401, "Invalid credentials.")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.lock:
            t = self.now()
            # One session per account; rotation, bounded memory, restart revokes all.
            self.sessions = {k:v for k,v in self.sessions.items() if v[0]!=user and v[2]>t}
            self.sessions[_digest(token)] = (user, csrf, t + SESSION_TTL)
        return token, csrf

    def principal(self, request, *, write=False):
        token = request.cookies.get(COOKIE, "")
        with self.lock:
            value = self.sessions.get(_digest(token))
        if not value or value[2] <= self.now():
            raise HTTPException(401, "Sign in again.")
        account = self._account(value[0])
        if not account:
            raise HTTPException(401, "Sign in again.")
        if write and not secrets.compare_digest(request.headers.get("x-p2p-csrf","").encode(), value[1].encode()):
            raise HTTPException(403, "CSRF check failed.")
        return account

    def authorize(self, request, study, version, *, write=False):
        account = self.principal(request, write=write)
        if (study+":"+version not in json.loads(account["studies"]) or
                (write and account["role"] != "reviewer")):
            raise HTTPException(403, "Not authorized.")
        return account

    def store(self, account):
        workspace = account["workspace"]
        with self.lock:
            if workspace not in self.stores:
                self.stores[workspace] = ReviewStore(self.root / ("reviews-"+workspace+".sqlite"))
            return self.stores[workspace]


def _valid_text(value):
    # JSON can represent strings that SQLite/OOXML cannot later serialize.
    return (isinstance(value,str) and 0<len(value)<=2048 and all(
        ch in "\t\n\r" or 0x20<=ord(ch)<=0xd7ff or 0xe000<=ord(ch)<=0xfffd or
        0x10000<=ord(ch)<=0x10ffff for ch in value))


async def _json(request, required, optional=()):
    if request.headers.get("content-type","").split(";")[0] != "application/json":
        raise HTTPException(415, "JSON required.")
    raw = bytearray()
    async for part in request.stream():
        if len(raw)+len(part)>16384:
            raise HTTPException(413, "Request too large.")
        raw.extend(part)
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Invalid JSON.") from None
    if (not isinstance(body,dict) or not set(required)<=set(body)<=set(required)|set(optional)
            or not all(_valid_text(v) for v in body.values())):
        raise HTTPException(400, "Unexpected fields.")
    return body


def create_shared_app(state_dir, origin, *, now=time.monotonic, participant=None):
    """Single-process, HTTPS-only, synthetic-only. Host+port and Origin must match exactly."""
    url = urlsplit(origin)
    if (url.scheme != "https" or not url.hostname or url.username or url.password or
            url.path or url.query or url.fragment or not origin.isascii()):
        raise ValueError("An exact HTTPS origin without a path is required.")
    from .participant_review_config import selection
    participant,catalog=selection(participant,origin)
    access = _Access(_private_dir(state_dir), now, participant)
    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)

    @app.middleware("http")
    async def gate(req, next_handler):
        if (req.url.scheme != "https" or req.headers.get("host") != url.netloc or
                (req.method not in ("GET","HEAD") and req.headers.get("origin") != origin)):
            return JSONResponse({"detail":"HTTPS and matching origin required."}, status_code=403)
        resp = await next_handler(req)
        resp.headers.update({"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"no-referrer","X-Frame-Options":"DENY",
            "Content-Security-Policy":"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"})
        return resp

    @app.exception_handler(WorkflowError)
    async def workflow_rejection(req, exc):
        return JSONResponse({"detail":exc.code},status_code=409)

    @app.get("/")
    def home(): return FileResponse(UI/"index.html")
    @app.get("/shared.js")
    def script(): return FileResponse(UI/"shared.js")
    @app.get("/shared.css")
    def style(): return FileResponse(UI/"shared.css")

    @app.post("/shared/session")
    async def login(req:Request):
        body = await _json(req, {"user","key"})
        token, csrf = access.login(body["user"],body["key"])
        resp = JSONResponse({"csrf":csrf})
        resp.set_cookie(COOKIE,token,max_age=SESSION_TTL,secure=True,httponly=True,samesite="strict",path="/")
        return resp

    @app.post("/shared/logout")
    def logout(req:Request):
        access.principal(req,write=True)
        with access.lock: access.sessions.pop(_digest(req.cookies[COOKIE]),None)
        resp=JSONResponse({"signed_out":True})
        resp.delete_cookie(COOKIE,path="/",secure=True,httponly=True,samesite="strict")
        return resp

    @app.get("/shared/me")
    def me(req:Request):
        a=access.principal(req)
        ordered=json.loads(a["studies"])
        granted=set(ordered)
        neighbors={}
        for scoped in catalog.list()["studies"]:
            study=scoped["id"]
            for before,after in zip(scoped["versions"],scoped["versions"][1:]):
                left,right=f"{study}:{before}",f"{study}:{after}"
                if left in granted and right in granted:
                    neighbors[left]=after
        return {"user":a["user"],"workspace":a.get("workspace_label",a["workspace"]),"role":a["role"],
                "studies":[({"key":s,"next_version":neighbors[s]} if s in neighbors else {"key":s}) for s in ordered],"draft_only":True}

    def permitted_prior(a,study,version):
        versions=next(s["versions"] for s in catalog.list()["studies"] if s["id"]==study)
        idx=versions.index(version)
        prior=versions[idx-1] if idx else None
        return prior if prior and (study+":"+prior in json.loads(a["studies"])) else None

    def selected_view(a,study,version):
        return catalog.view(study,version,include_previous=bool(permitted_prior(a,study,version)))

    @app.get("/shared/{study}/{version}/view")
    def study_view(study:str,version:str,req:Request):
        a=access.authorize(req,study,version)
        return selected_view(a,study,version)

    @app.get("/shared/{study}/{version}/personas/{persona}")
    def perspective(study:str,version:str,persona:str,req:Request,focus:str="all",
                    encounter_id:str|None=None,offset:int=0,limit:int=30,expected_view_sha256:str|None=None,
                    include_amendment:bool=False):
        a=access.authorize(req,study,version)
        from .persona_desk import persona_desk
        prior=permitted_prior(a,study,version) if include_amendment else None
        if include_amendment and not prior:
            raise HTTPException(403,"Both study versions must be granted.")
        try:
            return persona_desk(catalog,study,version,persona,focus=focus,encounter_id=encounter_id,
                offset=offset,limit=limit,expected_view_sha256=expected_view_sha256,comparison_version=prior)
        except ValueError as exc:
            raise HTTPException(409 if expected_view_sha256 else 400,"Stale or invalid task perspective.") from exc

    def check_pin(result):
        if result["status"] in ("stale_source","stale_build"): raise HTTPException(409,"STALE_BUILD")
        return result

    @app.get("/shared/{study}/{version}/questions")
    def questions(study:str,version:str,q:str,req:Request,expected_sha256:str|None=None,expected_build_sha256:str|None=None):
        access.authorize(req,study,version)
        if not 0<len(q)<=500: raise HTTPException(400,"Invalid question length.")
        from .grounded_queries import answer
        return check_pin(answer(catalog.build(study,version),q,expected_sha256=expected_sha256,
                                 expected_build_sha256=expected_build_sha256))

    @app.get("/shared/{study}/{version}/lineage")
    def lineage(study:str,version:str,req:Request,expected_sha256:str|None=None,expected_build_sha256:str|None=None):
        access.authorize(req,study,version)
        from .grounded_queries import lineage
        return check_pin(lineage(catalog.build(study,version),expected_sha256=expected_sha256,
                                 expected_build_sha256=expected_build_sha256))

    @app.get("/shared/{study}/{version}/queue")
    def queue(study:str,version:str,req:Request):
        a=access.authorize(req,study,version)
        return access.store(a).queue(catalog.build(study,version))

    @app.get("/shared/{study}/{version}/history")
    def history(study:str,version:str,req:Request):
        a=access.authorize(req,study,version)
        return access.store(a).history(catalog.build(study,version))

    @app.post("/shared/{study}/{version}/decision")
    async def decision(study:str,version:str,req:Request):
        a=access.authorize(req,study,version,write=True)
        body=await _json(req,{"build_id","expected_token","family","row_id","reason","decision"},{"classification"})
        return access.store(a).decide(catalog.build(study,version),reviewer=a["user"],**body)

    @app.get("/shared/{study}/{version}/export.xlsx")
    def export(study:str,version:str,req:Request):
        a=access.authorize(req,study,version)
        events=access.store(a).history(catalog.build(study,version))
        data=build_workbook(selected_view(a,study,version),mode="draft",review_history=events)
        return Response(data,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition":'attachment; filename="synthetic-review-draft.xlsx"'})
    @app.get("/shared/{study}/{version}/source")
    def source(study:str,version:str,pointer:str,req:Request):
        access.authorize(req,study,version)
        if len(pointer)>2048: raise HTTPException(400,"Invalid pointer.")
        try: return catalog.source(study,version,pointer)
        except KeyError: raise HTTPException(404,"Not a cited source pointer.") from None

    @app.get("/shared/{study}/{version}/cell-trace")
    def trace(study:str,version:str,protocol_sha256:str,req:Request):
        access.authorize(req,study,version)
        build=catalog.build(study,version)
        if build["source_binding"]["protocol_sha256"] != protocol_sha256:
            raise HTTPException(409,"STALE_PROTOCOL")
        # Avoid the operator-local evidence attachment reader in the shared service.
        from .candidate_matrix import build_candidate_decision_trace, build_candidate_matrix
        from .cell_trace_desk import project
        from .evidence_ladder import digest
        matrix=build_candidate_matrix(build["ledger"],build["library"])
        decisions=build_candidate_decision_trace(build["ledger"],build["library"])
        base=dict(study_id=build["ledger"]["study_id"],version=build["ledger"]["version"],
                  source_sha256=protocol_sha256,record_sha256=digest(build),
                  metrics={"candidate_cells":len(matrix["rows"]),"strict_draft_rows":len(build["artifacts"]["collation"])})
        return project(base,matrix,decisions)

    @app.get("/shared/{study}/{version}/comparison/{other}/{other_version}")
    def compare(study:str,version:str,other:str,other_version:str,req:Request):
        access.authorize(req,study,version)
        access.authorize(req,other,other_version)
        return catalog.compare(study,version,other,other_version)

    @app.post("/shared/{study}/{version}/amend/{next_version}")
    async def amend(study:str,version:str,next_version:str,req:Request):
        a=access.authorize(req,study,version,write=True)
        access.authorize(req,study,next_version,write=True)
        body=await _json(req,{"from_build_id","to_build_id","confirm"})
        versions=next(s["versions"] for s in catalog.list()["studies"] if s["id"]==study)
        if body["confirm"]!="carry_draft_decisions" or versions.index(next_version)!=versions.index(version)+1:
            raise HTTPException(400,"Explicit forward amendment required.")
        store=access.store(a)
        old, new=catalog.build(study,version),catalog.build(study,next_version)
        if body["from_build_id"]!=store.queue(old)["build_id"] or body["to_build_id"]!=store.queue(new)["build_id"]:
            raise HTTPException(409,"STALE_BUILD")
        return {**store.amend(old,new),"requested_by":a["user"]}

    @app.get("/shared/{study}/{version}/crosswalk")
    def crosswalk(study:str,version:str,req:Request):
        a=access.authorize(req,study,version)
        return access.store(a).crosswalk_view(catalog.crosswalk(study,version))

    @app.post("/shared/{study}/{version}/crosswalk-review")
    async def crosswalk_review(study:str,version:str,req:Request):
        a=access.authorize(req,study,version,write=True)
        body=await _json(req,{"build_id","review_key","reason","confirm"})
        if body.pop("confirm")!="record_draft_attestation": raise HTTPException(400,"Explicit review required.")
        return access.store(a).attest_crosswalk(catalog.crosswalk(study,version),
                    reviewer=a["user"],attest=True,**body)

    @app.get("/shared/{study}/{version}/sponsor.xlsx")
    def sponsor(study:str,version:str,build_id:str,req:Request):
        a=access.authorize(req,study,version)
        view=access.store(a).crosswalk_view(catalog.crosswalk(study,version))
        if not view["build_id"] or view["build_id"]!=build_id: raise HTTPException(409,"STALE_BUILD")
        from .sponsor_workbook import workbook
        draft=catalog.reviewed_sponsor_draft(study,version,view,build_id)
        return Response(workbook(draft),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition":'attachment; filename="synthetic-sponsor-draft.xlsx"'})
    from .proposal_service import attach
    attach(app,catalog,access,participant,_db,_valid_text)
    return app


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir",type=Path,required=True)
    subs=parser.add_subparsers(dest="command",required=True)
    add=subs.add_parser("provision"); add.add_argument("--user",required=True)
    add.add_argument("--role",choices=("reviewer","viewer"),required=True)
    add.add_argument("--workspace",required=True); add.add_argument("--study",action="append",required=True)
    remove=subs.add_parser("revoke"); remove.add_argument("--user",required=True)
    serve=subs.add_parser("serve"); serve.add_argument("--port",type=int,default=8443)
    serve.add_argument("--cert",required=True); serve.add_argument("--key",required=True)
    for sub in (add,serve):sub.add_argument("--participant-config",type=Path,help="private offline configuration with exact paths, SHA pins and selected versions")
    args=parser.parse_args()
    from .participant_review_config import load_settings
    participant=load_settings(args.participant_config) if getattr(args,"participant_config",None) else None
    if args.command=="provision":
        import sys
        if not sys.stdout.isatty(): parser.error("Provision at a private terminal; do not log credentials.")
        print("One-time display; give only to the named user:",provision(args.state_dir,args.user,args.role,args.workspace,args.study,participant=participant))
    elif args.command=="revoke": revoke(args.state_dir,args.user)
    else:
        import uvicorn
        origin=f"https://localhost:{args.port}"
        uvicorn.run(create_shared_app(args.state_dir,origin,participant=participant),host="127.0.0.1",port=args.port,
                    ssl_certfile=args.cert,ssl_keyfile=args.key,proxy_headers=False,access_log=False)


if __name__=="__main__": main()
