"""Launch the local rehearsal workspace in a fresh process."""
import argparse
import os
import shutil
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory


def _serve(kit, host, port, ai="", binary="", home="", codex_home="", model="", ai_cache=""):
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
        if ai:
            from .ai_core import LAUNCH
            kind, usual = LAUNCH[ai]
            client = catalog.ai_client = kind(binary=binary, home=home or None, codex_home=codex_home or None, model=model or usual, cache=ai_cache or None)
            print(f"AI core: {client.model} through {client.client}. Protocol excerpts are sent to {client.host} when you use it.", flush=True)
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
    parser.add_argument("--ai", choices=["codex", "antigravity", "claude", "local"], help="Use this logged-in command line client as the AI core. Sends protocol excerpts to OpenAI, Google or Anthropic. local uses a model server on this computer and sends nothing out.")
    parser.add_argument("--ai-model", help="A model of that client, for example gpt-6.2-sol, gemini-helium or claude-sonnet-5-6.")
    parser.add_argument("--ai-cache", type=Path, help="Folder that keeps model answers, so a repeated build is instant.")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535: parser.error("port must be between 1 and 65535")
    if args.kit and not args.kit.is_file(): parser.error("Explicit kit is not a regular file.")
    # Pass only the Windows system root for the interpreter DLL loader. No HOME,
    # user site, provider keys, database paths, proxy, PATH or local kit settings.
    env = {k:os.environ[k] for k in ("SYSTEMROOT",) if os.name=="nt" and k in os.environ}
    extra = []
    if args.ai:
        command = {"antigravity": "agy"}.get(args.ai, args.ai)
        binary = "" if args.ai == "local" else shutil.which(command)
        if args.ai == "local": env["P2P_LOCAL_AI"] = os.environ.get("P2P_LOCAL_AI", "http://127.0.0.1:8080")
        elif not binary: parser.error(f"{command} is not installed, or not on the path.")
        env["PATH"] = os.environ.get("PATH", os.defpath)
        # Codex needs only its own folder. The other two clients look for their login under HOME.
        home = "" if args.ai == "codex" else str(Path.home())
        codex_home = (os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")) if args.ai == "codex" else ""
        extra = [args.ai, binary, home, codex_home, args.ai_model or "", str(args.ai_cache.resolve()) if args.ai_cache else ""]
    elif args.ai_cache or args.ai_model: parser.error("--ai-cache and --ai-model need --ai")
    bootstrap = ("import sys;sys.path.insert(0,sys.argv[1]);"
                 "from protocol2proof.__main__ import _serve;_serve(*sys.argv[2:])")
    with TemporaryDirectory(prefix="p2p-launch-") as private:
        env.update(HOME=private, USERPROFILE=private, TMPDIR=private,TEMP=private,TMP=private)
        return subprocess.run([sys.executable,"-I","-c",bootstrap,str(Path(__file__).resolve().parent.parent),
                  str(args.kit.resolve()) if args.kit else "",args.host,str(args.port),*extra],env=env,cwd=private).returncode


if __name__=="__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))      # stopping the launcher also stops the server it started
    raise SystemExit(main())
