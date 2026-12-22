"""Start the workspace: ``python -m protocol2proof``. Without a kit it opens two invented studies."""
import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m protocol2proof", description="Open the study build workspace on this device.")
    p.add_argument("--kit", default=os.environ.get("P2P_LOCAL_KIT"), help="participant kit ZIP; leave out to use invented studies")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    if a.kit and not Path(a.kit).is_file():
        p.error(f"No file at {a.kit}")
    with TemporaryDirectory() as folder:
        if a.kit:
            kit = Path(a.kit).resolve()
        else:
            from .demo_kit import write
            kit = write(Path(folder) / "demo-kit.zip")
        os.environ["P2P_LOCAL_KIT"] = str(kit)                    # read once, when the app is imported below
        import uvicorn
        from .api import app
        print(f"Open http://127.0.0.1:{a.port}/  ({'your kit' if a.kit else 'invented demo studies'}). Press Ctrl+C to stop.", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
