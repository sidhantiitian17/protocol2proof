"""Local study workbench; transient loopback narrative reads, no external docs or outbound calls."""
import json
import os
from threading import Lock
from urllib.parse import urlsplit
from zipfile import BadZipFile
from pathlib import Path
from typing import Annotated
from fastapi import FastAPI, HTTPException, Query, Request
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, Response, JSONResponse
from .service import compile_demo, StudyCatalog, configured_crosswalk

PUBLIC_ASSETS = {"home.html", "home.js", "home.css", "graph-model.js", "index.html", "styles.css", "app.js", "logic.js", "workbench.js", "engineering-desk.js", "study-draft.js", "draft-impact.js", "draft-values.js", "draft-ask.js", "draft-ai.js", "draft-preview.js", "draft-lineage-scoped.js", "draft-map.js", "studio.html", "studio.css", "studio.js", "studio-queue.js", "studio-intake.js"}


class _LoopbackHost(TrustedHostMiddleware):
    async def __call__(self, scope, receive, send):
        # Older Starlette versions split on colon; recognize only the exact
        # bracketed IPv6 loopback authority, leaving Origin and Host unchanged.
        import re
        hosts = [v for k,v in scope.get("headers",()) if k.lower()==b"host"]
        if len(hosts)==1 and re.fullmatch(rb"\[::1\](?::[0-9]{1,5})?", hosts[0]):
            return await self.app(scope,receive,send)
        return await super().__call__(scope,receive,send)


def create_app(*, compiler=compile_demo, web_dir=None, catalog=None, store=None):
    root = Path(web_dir) if web_dir is not None else Path(__file__).resolve().parent.parent / "web"
    app = FastAPI(title="Protocol2Proof", docs_url=None, redoc_url=None)

    # Deliberately disallow public-host access and cross-origin mutation. This is
    # a local review application, not an authenticated shared deployment.
    app.add_middleware(_LoopbackHost, allowed_hosts=["localhost","127.0.0.1","testserver"])
    from .reviewed_rule_export import configured_rule_inputs
    catalog=catalog or StudyCatalog(os.environ.get("P2P_LOCAL_KIT"),crosswalk_inputs=configured_crosswalk(os.environ),
                                    rule_inputs=configured_rule_inputs(os.environ))

    # A cached function may execute twice on a concurrent first miss. Two
    # independent in-memory stores would then disagree about decision history.
    store_lock = Lock()
    def workflow():
        nonlocal store
        with store_lock:
            if store is None:
                from .workflow import ReviewStore
                store = ReviewStore(os.environ.get("P2P_REVIEW_DB") or ":memory:")
            return store

    @app.middleware("http")
    async def private_headers(request, call_next):
        response=await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"]="no-store"
            response.headers["X-Content-Type-Options"]="nosniff"
        return response

    @app.exception_handler(KeyError)
    async def not_found(request, exc):
        return JSONResponse({"detail":"Unknown study, version or evidence reference."},status_code=404)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        code=getattr(exc,"code","INVALID_LOCAL_INPUT")
        return JSONResponse({"detail":code},status_code=409 if code in
            {"STALE_TOKEN","STALE_BUILD","DUPLICATE_DECISION","BLOCKED_EVIDENCE"} else 400)

    @app.exception_handler(BadZipFile)
    async def invalid_zip(request, exc):
        return JSONResponse({"detail":"INVALID_LOCAL_ARCHIVE"},status_code=400)

    @app.get("/api/studies")
    def studies():
        result=catalog.list()
        mode=getattr(catalog,"launch_mode",None)
        options=[s for s in result["studies"] if s["source"]=="private_participant_kit"]
        if mode=="synthetic_demo":
            for s in options:
                s["source"]="synthetic_demo"
                s["version_sources"]={v:("synthetic_demo" if src=="private_participant_kit" else src) for v,src in s["version_sources"].items()}
        selected=options[0]["id"] if options and mode in {"explicit_kit","synthetic_demo"} else result["default_study"]
        return {**result,"studio_default":selected,"local_rehearsal":True,
                "launch_mode":mode if mode in {"explicit_kit","synthetic_demo"} else "legacy"}

    @app.get("/api/study")
    def study_view(study:str="lantern",version:str="1"):
        out=catalog.view(study,version)
        assessed=catalog.crosswalk(study,version)
        return {**out,"crosswalk":{k:assessed[k] for k in ("scope","counts","build_id","blockers")}}

    @app.get("/api/export")
    def export(study:str="lantern",version:str="1",mode:str="draft"):
        from .export import build_workbook,export_filename
        if mode!="draft":
            raise HTTPException(400,"Only draft export is supported.")
        compiled=catalog.view(study,version)
        history=workflow().history(catalog.build(study,version))
        return Response(build_workbook(compiled,mode=mode,review_history=history),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition":f'attachment; filename="{export_filename(compiled)}"',"Cache-Control":"no-store"})

    @app.get("/api/queue")
    def queue(study:str="lantern",version:str="1",persona:str|None=None):
        return workflow().queue(catalog.build(study,version),persona=persona)

    @app.get("/api/history")
    def history(study:str="lantern",version:str="1"):
        return {"history":workflow().history(catalog.build(study,version))}

    @app.get("/api/compare")
    def compare(study:str,version:str,other_study:str,other_version:str):
        result=catalog.compare(study,version,other_study,other_version)
        if result.get("family_impact") is not None:
            from .family_impact import sponsor_review_impact
            store=workflow()
            reviewed={(e["family"],e["row_id"]) for e in store.history(catalog.build(study,version))}
            for f, data in result["family_impact"]["families"].items():
                for row in data["rows"]:
                    row["requires_review"]=(f,row["id"]) in reviewed and (row["status"]!="unchanged" or not data["parity"])
            result["sponsor_review_impact"]=sponsor_review_impact(
                store.crosswalk_view(catalog.crosswalk(study,version)),catalog.crosswalk(other_study,other_version))
        return result

    @app.get("/api/source")
    def source(pointer:Annotated[str,Query(max_length=2048)],study:str="lantern",version:str="1"):
        return catalog.source(study,version,pointer)

    @app.get("/api/question")
    def question(q:Annotated[str,Query(max_length=250)],study:str="lantern",version:str="1"):
        return catalog.question(study,version,q)

    async def local_body(request,limit=16384,what="Decision",types=("application/json",)):
        origin=request.headers.get("origin")
        if origin and (urlsplit(origin).netloc != request.headers.get("host") or urlsplit(origin).scheme != request.url.scheme):
            raise HTTPException(403,"Cross-origin decision not allowed.")
        if request.headers.get("content-type","").split(";")[0].strip() not in types:
            raise HTTPException(415,"Unsupported request content type.")
        data=bytearray()
        async for chunk in request.stream():
            if len(data)+len(chunk)>limit: raise HTTPException(413,f"{what} exceeds size limit.")
            data.extend(chunk)
        return bytes(data)

    async def local_json(request,limit=16384,what="Decision"):
        data=await local_body(request,limit,what)
        try: return json.loads(data)
        except (ValueError,RecursionError): raise HTTPException(400,"Invalid JSON.")

    def page(result,offset,limit):
        rows=result["rows"]
        return {**result,"rows":rows[offset:offset+limit],"total":len(rows),"offset":offset,"limit":limit}

    @app.get("/api/crosswalk-preparation")
    def crosswalk_preparation(study:str="lantern",version:str="1",offset:Annotated[int,Query(ge=0)]=0,
                              limit:Annotated[int,Query(ge=1,le=100)]=50):
        from .crosswalk_prep import prepare_crosswalk
        build=catalog.build(study,version)
        return page(prepare_crosswalk(build["ledger"],build["library"]),offset,limit)

    @app.get("/api/candidate-matrix")
    def candidate_matrix(study:str="lantern",version:str="1",download:bool=False):
        from .candidate_matrix import build_candidate_matrix
        build=catalog.build(study,version)
        result=build_candidate_matrix(build["ledger"],build["library"])
        data={**result,"importable":False,"scope":"clinical_review_hypotheses_only",
              "notice":"Private reviewer aid. Not a strict draft, sponsor mapping or clinical approval."}
        headers={"Content-Disposition":'attachment; filename="private-candidate-matrix.json"'} if download else {}
        return JSONResponse(data,headers=headers)

    @app.get("/api/evidence-ladder")
    def ladder_json(study:str, version:str, protocol_sha256:Annotated[str,Query(min_length=64,max_length=64)]):
        from .evidence_ladder import evidence_ladder
        return evidence_ladder(catalog,study,version,protocol_sha256)

    @app.get("/api/evidence-ladder/report")
    def ladder_page(study:str, version:str, protocol_sha256:Annotated[str,Query(min_length=64,max_length=64)]):
        from .evidence_ladder import report_html
        return Response(report_html(ladder_json(study,version,protocol_sha256)),media_type="text/html",
                        headers={"Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})

    @app.get("/api/cell-trace")
    def cell_trace(study:str,version:str,protocol_sha256:Annotated[str,Query(min_length=64,max_length=64)],
                   build_id:Annotated[str,Query(min_length=64,max_length=64)]):
        from .cell_trace_desk import for_study
        return for_study(catalog,study,version,protocol_sha256,build_id)

    @app.get("/api/cell-trace/report")
    def cell_trace_page(study:str,version:str,protocol_sha256:Annotated[str,Query(min_length=64,max_length=64)],
                        build_id:Annotated[str,Query(min_length=64,max_length=64)]):
        from .cell_trace_desk import render,link
        result=cell_trace(study,version,protocol_sha256,build_id)
        return Response(render(result,link(study,version,protocol_sha256,build_id)),media_type="text/html",
                        headers={"Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})

    @app.get("/api/evidence-gaps")
    def evidence_gaps(study:str="lantern",version:str="1"):
        from .candidate_matrix import build_candidate_matrix
        from .evidence_gaps import compile_gaps
        build=catalog.build(study,version)
        return compile_gaps(build,catalog.occurrence_graph(study,version),
                            build_candidate_matrix(build["ledger"],build["library"]))

    @app.get("/api/occurrence-scope")
    def occurrence_scope(obligation_id:Annotated[str,Query(min_length=1,max_length=256)],
                         study:str="lantern",version:str="1"):
        graph=catalog.occurrence_graph(study,version)
        row=graph["occurrences"].get(obligation_id)
        if row is None: raise HTTPException(404,"Unknown study occurrence")
        return {key:value for key,value in graph.items() if key!="occurrences"} | {
            "row":row,"review_only":True,"clinical_signoff":False,"sponsor_form_usage":False}

    @app.get("/api/field-review-queue")
    def field_review_queue(study:str="lantern",version:str="1",offset:Annotated[int,Query(ge=0)]=0,
                           limit:Annotated[int,Query(ge=1,le=100)]=50):
        from .field_queue import grouped_queue
        build=catalog.build(study,version)
        return page(grouped_queue(build["ledger"],build["library"],
                    protocol_sha256=build["source_binding"]["protocol_sha256"]),offset,limit)

    @app.get("/api/form-fields")
    def form_fields(form_oid:Annotated[str,Query(min_length=1,max_length=128)],study:str="lantern",version:str="1",
                    q:Annotated[str,Query(max_length=250)]="",offset:Annotated[int,Query(ge=0)]=0,
                    limit:Annotated[int,Query(ge=1,le=100)]=50):
        from .crosswalk_prep import browse_form_fields
        build=catalog.build(study,version)
        return page(browse_form_fields(build["library"],form_oid,query=q,ledger=build["ledger"]),offset,limit)

    @app.get("/api/field-evidence")
    def field_evidence(form_oid:Annotated[str,Query(min_length=1,max_length=128)],
                       field_oid:Annotated[str,Query(min_length=1,max_length=128)],study:str="lantern",version:str="1"):
        from .crosswalk_prep import field_evidence_packet
        build=catalog.build(study,version)
        return field_evidence_packet(build["library"],form_oid,field_oid,ledger=build["ledger"])

    @app.get("/api/dmp-candidates")
    def dmp_candidates(study:str="lantern",version:str="1"):
        return catalog.dmp_candidates(study,version)

    @app.get("/api/crosswalk")
    def crosswalk(study:str="lantern",version:str="1"):
        return workflow().crosswalk_view(catalog.crosswalk(study,version))

    @app.get("/api/sponsor-usage-template")
    def sponsor_usage_template(study:str="lantern",version:str="1",build_id:str|None=None):
        from .sponsor_usage import anchor
        if build_id is not None and (not build_id or build_id!=catalog.crosswalk(study,version).get("build_id")):
            from .workflow import WorkflowError
            raise WorkflowError("STALE_BUILD")
        build=catalog.build(study,version); ledger=build["ledger"]
        return {"study_id":ledger["study_id"],"version":ledger["version"],
                "build_id":build_id,"clinical_signoff":False,"draft_only":True,
                "rows":[{"obligation_id":ob["id"],"usage":{"anchor":anchor(ob),"scheduled":None,"log":None}}
                        for ob in ledger["obligations"]]}

    @app.get("/api/sponsor-draft")
    def sponsor_draft(build_id:str,study:str="lantern",version:str="1"):
        return catalog.reviewed_sponsor_draft(study,version,workflow().crosswalk_view(catalog.crosswalk(study,version)),build_id)

    @app.get("/api/sponsor-draft.xlsx")
    def sponsor_workbook(build_id:str,study:str="lantern",version:str="1"):
        from .sponsor_workbook import workbook
        return Response(workbook(sponsor_draft(build_id,study,version)),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition":'attachment; filename="local-reviewed-draft.xlsx"'})

    @app.get("/api/metadata-interop.xlsx")
    def metadata_interop(build_id:str,study:str="lantern-workbook",version:str="1"):
        from .metadata_interop import workbook
        if (study,version) != ("lantern-workbook","1"):
            raise HTTPException(400,"Metadata interchange is scoped to the fictional workbook tutorial.")
        return Response(workbook(sponsor_draft(build_id,study,version)),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition":'attachment; filename="synthetic-metadata-interop.xlsx"'})

    @app.post("/api/crosswalk-review")
    async def crosswalk_review(request:Request,study:str="lantern",version:str="1"):
        body=await local_json(request)
        if not isinstance(body,dict) or set(body)!={"build_id","review_key","reviewer","reason","attest"}:
            raise HTTPException(400,"Expected a build-bound reviewer attestation.")
        return workflow().attest_crosswalk(catalog.crosswalk(study,version),**body)

    @app.post("/api/decision")
    async def decision(request:Request,study:str="lantern",version:str="1"):
        body=await local_json(request)
        required={"build_id","family","row_id","expected_token","reviewer","reason","decision"}
        if (not isinstance(body,dict) or not required<=body.keys()<=required|{"classification"} or
            not all(isinstance(body[k],str) and len(body[k])<=2048 for k in required) or
            (body.get("classification") is not None and not isinstance(body["classification"],str))):
            raise HTTPException(400,"Invalid decision fields.")
        return {"decision":workflow().decide(catalog.build(study,version),**body)}

    @app.post("/api/what-if")
    async def what_if(request:Request,study:str="lantern",version:str="1"):
        from .whatif import preview_window
        body=await local_json(request)
        base=catalog.build(study,version)
        return preview_window(base,body,history=workflow().history(base))

    @app.post("/api/amend")
    async def amend(request:Request,study:str,version:str,other_version:str):
        body=await local_json(request)
        if (not isinstance(body,dict) or set(body)!={"confirm"} or
            body["confirm"] is not True or version==other_version):
            raise HTTPException(400,"Confirm carry-forward to a different study version.")
        versions=next((s["versions"] for s in catalog.list()["studies"] if s["id"]==study),[])
        if version not in versions or other_version not in versions or versions.index(other_version)!=versions.index(version)+1:
            raise HTTPException(400,"Select the immediately following version.")
        return workflow().amend(catalog.build(study,version),catalog.build(study,other_version))

    @app.get("/api/demo")
    def demo(version: Annotated[int, Query(ge=1, le=2)] = 1):
        return compiler(version)

    from .local_engineering import attach_local_engineering
    attach_local_engineering(app, catalog, workflow)
    from .study_drafts import attach as attach_study_drafts
    attach_study_drafts(app, catalog, local_json, local_body)
    from .delivery_download import router as sponsor_demo_router
    app.include_router(sponsor_demo_router())

    def asset(name):
        path = root / name
        if name not in PUBLIC_ASSETS or path.is_symlink() or not path.is_file():
            raise HTTPException(404, "Workbench asset not found.")
        return FileResponse(path, headers={"X-Content-Type-Options":"nosniff"})

    @app.get("/")
    def index():
        if (root/"home.html").is_file():
            return asset("home.html")
        return asset("studio.html" if (root/"studio.html").is_file() else "index.html")

    @app.get("/workspace")
    def workspace():
        return asset("studio.html")

    @app.get("/evidence")
    def evidence_index():
        return asset("index.html")

    @app.get("/web/{name}")
    @app.get("/{name}")
    def static_asset(name: str):
        return asset(name)

    return app


app = create_app()
