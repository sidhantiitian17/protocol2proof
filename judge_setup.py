"""Bootstrap or launch Protocol2Proof without activating a shell environment."""
import argparse
import os
from pathlib import Path
import stat
import subprocess
import sys


def venv_python(root):
    return root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _kind(path):
    try:
        return stat.S_IFMT(path.lstat().st_mode)
    except FileNotFoundError:
        return None


def _runtime(root, required):
    kind = _kind(root / ".venv")
    if kind is None and not required:
        return False
    if kind != stat.S_IFDIR:
        raise ValueError("Run python judge_setup.py first; .venv must be a real local directory.")
    python = venv_python(root)
    if (_kind(root / ".venv" / "pyvenv.cfg") != stat.S_IFREG
            or _kind(python.parent) != stat.S_IFDIR or _kind(python) != stat.S_IFREG):
        raise ValueError("The local .venv is incomplete or linked. Use a fresh checkout.")
    return True


def _environment():
    # Do not inherit provider keys, PYTHONPATH, dotenv values, pip settings or URL overrides.
    names = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR",
             "HOME", "USERPROFILE", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR")
    return {name: os.environ[name] for name in names if name in os.environ}


def _install_environment():
    env = _environment()
    # Corporate proxies are allowed only for package installation, never model or app traffic.
    for name in ("HTTPS_PROXY", "NO_PROXY", "https_proxy", "no_proxy"):
        if name in os.environ:
            env[name] = os.environ[name]
    # Disable local/global pip configuration so the package source cannot be redirected.
    env["PIP_CONFIG_FILE"] = os.devnull
    return env


def _create_env(root):
    path = root / ".env"
    kind = _kind(path)
    if kind == stat.S_IFREG:
        return
    if kind is not None:
        raise ValueError(".env must be a regular file, not a link or directory.")
    template = root / ".env.example"
    if _kind(template) != stat.S_IFREG or template.stat().st_size > 65536:
        raise ValueError("The .env.example template is missing or invalid.")
    contents = template.read_bytes()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        # Concurrent bootstrap: preserve an intervening regular file, never follow a link.
        if _kind(path) == stat.S_IFREG:
            return
        raise ValueError(".env must be a regular file.") from None
    with os.fdopen(fd, "wb") as f:
        f.write(contents)


def main(argv=None, *, root=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=("start", "check"), help="start opens the app; check tests your API key with one question")
    parser.add_argument("--kit")
    parser.add_argument("--port", type=int)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--allow-model-egress", action="store_true")
    options.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent if root is None else Path(root)
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535.")
    if args.action != "start" and (args.kit or args.allow_model_egress or args.offline or args.port is not None):
        parser.error("Launch flags require the start command.")
    try:
        if _kind(root / ".env") not in (None, stat.S_IFREG):
            raise ValueError(".env must be a regular file, not a link or directory.")
        if args.action == "check":
            _runtime(root, required=True)
            return subprocess.run([str(venv_python(root)), "-m", "protocol2proof", "check"], cwd=root, env=_environment(), check=False).returncode
        if args.action == "start":
            _runtime(root, required=True)
            command = [str(venv_python(root)), "-m", "protocol2proof", "start"]
            if args.kit:
                command += ["--kit", args.kit]
            if args.allow_model_egress:
                command += ["--allow-model-egress"]
            if args.offline:
                command += ["--offline"]
            if args.port is not None:
                command += ["--port", str(args.port)]
            return subprocess.run(command, cwd=root, env=_environment(), check=False).returncode

        if not _runtime(root, required=False):
            subprocess.run([sys.executable, "-I", "-m", "venv", "--copies", str(root / ".venv")],
                           cwd=root, env=_environment(), check=True)
        _runtime(root, required=True)
        requirements = root / "requirements.txt"
        if _kind(requirements) != stat.S_IFREG:
            raise ValueError("requirements.txt is missing or invalid.")
        try:
            subprocess.run([str(venv_python(root)), "-I", "-m", "pip", "--isolated",
                            "--disable-pip-version-check", "install", "--index-url", "https://pypi.org/simple",
                            "--retries", "2", "--timeout", "15",
                            "-r", str(requirements)],
                           cwd=root, env=_install_environment(), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            # Pip errors may contain credential-bearing package URLs. Never echo subprocess output.
            print("Could not install the pinned dependencies. Check package-index/network access and Python compatibility; "
                  "then retry python judge_setup.py. Existing .env was not changed.", file=sys.stderr)
            return 1
        _create_env(root)
        print("Setup ready. Edit .env locally (optional), then run python judge_setup.py start.")
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, subprocess.CalledProcessError):
        print("Setup or launch failed. Check Python, network access for package installation, and the local checkout.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
