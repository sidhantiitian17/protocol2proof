"""Loopback workbench only. Never mounted by the shared HTTPS application."""
import ipaddress
import json

from fastapi import HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

FORMATS = {
    "text/plain": "txt",
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}


def _local_origin(request: Request):
    # Network peer is the socket peer, never a client-controlled forwarded IP.
    # Reverse proxies are intentionally unsupported for local document reads.
    host = request.url.hostname
    try:
        peer_is_loopback = ipaddress.ip_address(request.client.host).is_loopback
    except (AttributeError, ValueError):
        peer_is_loopback = False
    if not peer_is_loopback or host not in ("localhost", "127.0.0.1", "::1"):
        raise HTTPException(403, "Loopback access required.")
    expected = f"{request.url.scheme}://{request.url.netloc}"
    if request.headers.getlist("origin") != [expected] or any(k in request.headers for k in
            ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto")):
        raise HTTPException(403, "Direct same-origin loopback access required.")


def attach_local_engineering(app, catalog, workflow):
    @app.post("/api/local/narrative")
    async def local_narrative(request: Request):
        from .narrative import intake, MAX_BYTES, NarrativeError
        _local_origin(request)
        mediatype = request.headers.get("content-type","").partition(";")[0].strip().lower()
        if mediatype not in FORMATS or request.headers.get("content-encoding","identity").lower() != "identity":
            raise HTTPException(415,"Use plain text, PDF or DOCX raw bytes.")
        length = request.headers.get("content-length")
        if length is not None:
            if not length.isascii() or not length.isdigit() or len(length) > 12:
                raise HTTPException(400,"Invalid size.")
            if int(length) > MAX_BYTES:
                raise HTTPException(413,"8 MiB limit.")
        buf=bytearray()
        async for chunk in request.stream():
            if len(buf)+len(chunk)>MAX_BYTES:
                raise HTTPException(413,"8 MiB limit.")
            buf.extend(chunk)
        try:
            return await run_in_threadpool(intake, bytes(buf), FORMATS[mediatype])
        except NarrativeError as exc:
            raise HTTPException(400,"Unsupported, invalid or over-limit document.") from exc

    @app.post("/api/local/narrative-preview")
    async def local_preview(request: Request, format: str="txt"):
        # Explicitly framed: 4 byte big-endian plan length, bounded JSON span
        # selection, then source bytes. No paths, base64 expansion, saved state or registration.
        from .narrative import MAX_BYTES
        from .narrative_bridge import preview
        _local_origin(request)
        if (format not in ("txt","pdf","docx") or
            request.headers.get("content-type")!="application/vnd.p2p.narrative-preview" or
            request.headers.get("content-encoding","identity").lower()!="identity"):
            raise HTTPException(415,"Unsupported narrative preview input.")
        max_plan=64*1024; buf=bytearray(); plan_size=None
        async for chunk in request.stream():
            if len(buf)+len(chunk)>4+max_plan+MAX_BYTES:
                raise HTTPException(413,"Preview exceeds source or selection limits.")
            buf.extend(chunk)
            if len(buf)>=4 and plan_size is None:
                plan_size=int.from_bytes(buf[:4],"big")
                if not 1<=plan_size<=max_plan:
                    raise HTTPException(400,"Invalid selection length.")
            if plan_size is not None and len(buf)>4+plan_size+MAX_BYTES:
                raise HTTPException(413,"8 MiB source limit.")
        if plan_size is None or len(buf)<=4+plan_size:
            raise HTTPException(400,"Missing source or complete selection.")
        def unique(pairs):
            value=dict(pairs)
            if len(pairs)!=len(value):
                raise ValueError("duplicate key")
            return value
        try:
            plan=json.loads(buf[4:4+plan_size].decode("utf-8"),object_pairs_hook=unique)
            if not isinstance(plan,dict) or not isinstance(plan.get("items"),list) or len(plan["items"])!=1:
                raise ValueError("single selection required")
            return await run_in_threadpool(preview,bytes(buf[4+plan_size:]),format,plan)
        except (ValueError,RecursionError) as exc:
            raise HTTPException(400,"Selection does not bind to the supplied source.") from exc

    @app.get("/api/local/dmp-report")
    def run_dmp(study:str,version:str,build_id:str=Query(min_length=64,max_length=64)):
        from .dmp_execution import tutorial_report
        if (study,version)!=("lantern-workbook","1"):
            raise HTTPException(400,"Synthetic Lantern Workbook version 1 only.")
        if build_id != catalog.crosswalk(study,version)["build_id"]:
            raise HTTPException(409,"Stale build. Reload the study.")
        return tutorial_report(catalog,workflow(),build_id)

    def bound_build(study, version, source_sha256):
        base=catalog.build(study,version)
        if source_sha256!=base["source_binding"]["protocol_sha256"]:
            raise HTTPException(409,"Stale source. Reload the study.")
        return base

    @app.get("/api/local/persona")
    def get_persona(study:str,version:str,source_sha256:str,persona:str,
                    focus:str="all",offset:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=100),
                    view_sha256:str|None=None):
        from .persona_desk import persona_desk
        bound_build(study,version,source_sha256)
        try:
            return persona_desk(catalog,study,version,persona,focus=focus,offset=offset,limit=limit,expected_view_sha256=view_sha256)
        except ValueError as exc:
            if str(exc)=="Stale persona task view":
                raise HTTPException(409,"Stale persona view.") from exc
            raise

    @app.post("/api/local/question")
    async def get_answer(request:Request,study:str,version:str,source_sha256:str,build_sha256:str|None=None):
        from .grounded_queries import answer
        _local_origin(request)
        if request.headers.get("content-type","").partition(";")[0]!="text/plain":
            raise HTTPException(415,"Plain question text required.")
        buf=bytearray()
        async for chunk in request.stream():
            if len(buf)+len(chunk)>1024:
                raise HTTPException(413,"Question too long.")
            buf.extend(chunk)
        try:
            question=bytes(buf).decode("utf-8")
        except UnicodeError as exc:
            raise HTTPException(400,"Question must be UTF-8.") from exc
        out=answer(bound_build(study,version,source_sha256),question,expected_sha256=source_sha256,expected_build_sha256=build_sha256)
        if out["status"]=="stale_build":
            raise HTTPException(409,"Stale build. Reload the study.")
        return out

    @app.get("/api/local/lineage")
    def get_lineage(study:str,version:str,source_sha256:str,build_sha256:str|None=None):
        from .grounded_queries import lineage
        out=lineage(bound_build(study,version,source_sha256),expected_sha256=source_sha256,expected_build_sha256=build_sha256)
        if out["status"]=="stale_build":
            raise HTTPException(409,"Stale build. Reload the study.")
        return out
