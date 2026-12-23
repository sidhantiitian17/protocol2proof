"""Launch the local rehearsal workspace in a fresh process."""
import argparse
import json
import os
import shutil
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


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
        if ai == "judge-api":
            # Read once from a private parent→child pipe. Never passed on argv or via the environment.
            from .judge_providers import JudgeClient
            settings = json.load(sys.stdin)
            catalog.ai_client = JudgeClient(settings["provider"], settings["model"], settings["key"])
            del settings
            # Only the explicitly selected initial dataset may be used with this provider.
            catalog.judge_allowed_studies = frozenset(catalog._members)
            print(f"Judge API: {catalog.ai_client.host}, model {catalog.ai_client.model}. "
                  "Ask and Build with AI send study excerpts and may incur charges.", flush=True)
        elif ai:
            from .ai_core import LAUNCH
            kind, usual = LAUNCH[ai]
            client = catalog.ai_client = kind(binary=binary, home=home or None, codex_home=codex_home or None, model=model or usual, cache=ai_cache or None)
            print(f"AI core: {client.model} through {client.client}. Protocol excerpts are sent to {client.host} when you use it.", flush=True)
        app = create_app(catalog=catalog)
        address = "[::1]" if host == "::1" else host
        print(f"Open http://{address}:{port}/ (local rehearsal; expert review pending).", flush=True)
        uvicorn.run(app, host=host, port=int(port), proxy_headers=False)


QUESTION = "Which visits collect the Seated pulse recording?"


def check(judge, transport=None):
    """Send one question about the invented study through the same path as Ask. Returns 0 when the API works."""
    from .ai_core import Core, CoreFailed
    from .demo_kit import STUDY, write
    from .judge_providers import JudgeClient
    from .service import StudyCatalog
    from .study_drafts import DraftDesk
    client = JudgeClient(judge.provider, judge.model, judge.key, transport=transport)
    print(f"Provider: {client.host}. Model: {client.model}. Study: {STUDY} (invented).\nQuestion: {QUESTION}", flush=True)
    with TemporaryDirectory(prefix="p2p-check-") as folder:
        core, began = Core(DraftDesk(StudyCatalog(write(Path(folder) / "invented.zip"))), client), time.monotonic()
        try:
            got = core.answer(STUDY, "1.0", QUESTION)
        except CoreFailed as exc:
            print(f"API call: failed. {exc}")
            return 1
    print(f"API call: works ({time.monotonic() - began:.1f} s).")
    if got["mode"] == "answer":
        for s in got["sentences"]:
            print(f"Answer: {s['text']} [{', '.join(got['passages'][n - 1]['title'] for n in s['sources'])}]")
    else:
        print(f"Written answer: none passed the source checks ({got.get('removed', 0)} sentences removed), so the app shows source excerpts instead.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Start a local synthetic study rehearsal, or explicitly choose a kit.")
    parser.add_argument("command", choices=["start", "check"], nargs="?", help="check sends one question about an invented study to the provider in .env.")
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1","localhost","::1"])
    parser.add_argument("--port", default=8000,type=int)
    parser.add_argument("--ai", choices=["codex", "antigravity", "claude", "local"], help="Use this logged-in command line client as the AI core. Sends protocol excerpts to OpenAI, Google or Anthropic. local uses a model server on this computer and sends nothing out.")
    parser.add_argument("--ai-model", help="A model of that client, for example gpt-6.2-sol, gemini-helium or claude-sonnet-5-6.")
    parser.add_argument("--ai-cache", type=Path, help="Folder that keeps model answers, so a repeated build is instant.")
    parser.add_argument("--offline", action="store_true", help="Ignore .env and disable all AI providers.")
    parser.add_argument("--allow-model-egress", action="store_true",
                        help="Allow direct API calls on the explicit, authorized sample --kit (no patient data).")
    args = parser.parse_args(argv)
    from .judge_config import load
    if args.offline and (args.ai or args.allow_model_egress):
        parser.error("--offline cannot be combined with an AI provider or kit egress.")
    try:
        judge = None if args.offline else load(Path.cwd() / ".env")
    except ValueError as exc:
        parser.error(str(exc))
    if args.command == "check":
        if args.kit or args.ai or args.allow_model_egress or args.offline:
            parser.error("check uses only .env and the invented study.")
        if not judge:
            parser.error("Set a provider, model and key in .env first. It is set to offline.")
        return check(judge)
    if judge and (args.ai or args.ai_cache or args.ai_model):
        parser.error("Choose either direct API settings in .env or --ai, not both.")
    if args.allow_model_egress and not (judge and args.kit):
        parser.error("--allow-model-egress requires direct API settings and an explicit --kit.")
    if judge and args.kit and not args.allow_model_egress:
        parser.error("An explicit sample kit requires --allow-model-egress. Use --offline for private data.")
    if not 1 <= args.port <= 65535: parser.error("port must be between 1 and 65535")
    if args.kit and not args.kit.is_file(): parser.error("Explicit kit is not a regular file.")
    # Pass only the Windows system root for the interpreter DLL loader. No HOME,
    # user site, provider keys, database paths, proxy, PATH or local kit settings.
    env = {k:os.environ[k] for k in ("SYSTEMROOT",) if os.name=="nt" and k in os.environ}
    extra = []
    pipe = {}
    if judge:
        extra = ["judge-api"]
        pipe["input"] = json.dumps({"provider": judge.provider, "model": judge.model, "key": judge.key}).encode("utf-8")
    elif args.ai:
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
                  str(args.kit.resolve()) if args.kit else "",args.host,str(args.port),*extra],env=env,cwd=private,**pipe).returncode


if __name__=="__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))      # stopping the launcher also stops the server it started
    raise SystemExit(main())
