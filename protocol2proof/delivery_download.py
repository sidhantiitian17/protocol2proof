"""Local, synthetic-only downloads. The request cannot select files, studies or reviewers."""
from fastapi import APIRouter, HTTPException, Request, Response

from .delivery_tutorial import synthetic_outputs
from .sponsor_delivery import digest


def router():
    api=APIRouter()
    @api.get("/api/demo/sponsor-delivery/{kind}")
    def download(kind: str, request: Request):
        if kind not in ("sponsor","define"):
            raise HTTPException(404,"Unknown synthetic artifact")
        if request.url.query or request.headers.get("content-length","0")!="0" or request.headers.get("transfer-encoding"):
            raise HTTPException(400,"Synthetic demo accepts no study, build, profile, approval or uploaded input")
        # Fresh in-memory review store and reserved fictional catalog only. Never read the
        # caller's live session or environment-configured private study, schema or SQLite.
        raw=synthetic_outputs()[kind+"-bundle.zip"]
        return Response(raw,media_type="application/zip",headers={
            "Content-Disposition":f'attachment; filename="synthetic-{kind}-demo.zip"',
            "Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Artifact-SHA256":digest(raw)})
    return api
