"""Launch the local rehearsal workspace in a fresh process."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def _serve(kit, host, port):
    # Called only in the isolated child. No review state is inherited.
    import uvicorn
    from .api import create_app
    from .service import StudyCatalog
    with TemporaryDirectory(prefix="p2p-demo-") as folder:
        mode = "explicit_kit" if kit else "synthetic_demo"
        if not kit:
            from .demo_kit import write
            kit = write(Path(folder) / "invented.zip")
        catalog = StudyCatalog(Path(kit))
        catalog.launch_mode = mode
        app = create_app(catalog=catalog)
        address = "[::1]" if host == "::1" else host
        print(f"Open http://{address}:{port}/ (local rehearsal; expert review pending).", flush=True)
        uvicorn.run(app, host=host, port=int(port), proxy_headers=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Start a local synthetic study rehearsal, or explicitly choose a kit.")
    parser.add_argument("command", choices=["start"], nargs="?")
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1","localhost","::1"])
    parser.add_argument("--port", default=8000,type=int)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535: parser.error("port must be between 1 and 65535")
    if args.kit and not args.kit.is_file(): parser.error("Explicit kit is not a regular file.")
    # Pass only the Windows system root for the interpreter DLL loader. No HOME,
    # user site, provider keys, database paths, proxy, PATH or local kit settings.
    env = {k:os.environ[k] for k in ("SYSTEMROOT",) if os.name=="nt" and k in os.environ}
    bootstrap = ("import sys;sys.path.insert(0,sys.argv[1]);"
                 "from protocol2proof.__main__ import _serve;_serve(*sys.argv[2:])")
    with TemporaryDirectory(prefix="p2p-launch-") as private:
        env.update(HOME=private, USERPROFILE=private, TMPDIR=private,TEMP=private,TMP=private)
        return subprocess.run([sys.executable,"-I","-c",bootstrap,str(Path(__file__).resolve().parent.parent),
                  str(args.kit.resolve()) if args.kit else "",args.host,str(args.port)],env=env,cwd=private).returncode


if __name__=="__main__":
    raise SystemExit(main())
