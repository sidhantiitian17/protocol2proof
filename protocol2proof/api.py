"""Read-only local demo HTTP API; no uploads, default external docs, or outbound calls."""
from pathlib import Path
from typing import Annotated
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from .service import compile_demo

PUBLIC_ASSETS = {"index.html", "styles.css", "app.js", "logic.js"}


def create_app(*, compiler=compile_demo, web_dir=None):
    root = Path(web_dir) if web_dir is not None else Path(__file__).resolve().parent.parent / "web"
    app = FastAPI(title="Protocol2Proof", docs_url=None, redoc_url=None)

    @app.get("/api/demo")
    def demo(version: Annotated[int, Query(ge=1, le=2)] = 1):
        return compiler(version)

    def asset(name):
        path = root / name
        if name not in PUBLIC_ASSETS or path.is_symlink() or not path.is_file():
            raise HTTPException(404, "Workbench asset not found.")
        return FileResponse(path, headers={"X-Content-Type-Options":"nosniff"})

    @app.get("/")
    def index():
        return asset("index.html")

    @app.get("/web/{name}")
    @app.get("/{name}")
    def static_asset(name: str):
        return asset(name)

    return app


app = create_app()
