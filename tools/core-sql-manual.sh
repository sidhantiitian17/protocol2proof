#!/usr/bin/env bash
# Manual rehearsal, NEVER a PR workflow. Only authored TA/TE/TV/TI/TS; no corpus argument.
# On a dedicated Linux/amd64 host with an approved Docker daemon, pre-load an independently
# verified official Python 3.12 Debian image by immutable digest, and acquire the
# v1.0.0 git objects and lock-matching binary wheels separately. No engine install
# or download here on the host. Requires disk/RAM for published caches and temp DB.
# Usage: bash tools/core-sql-manual.sh ENGINE_GIT WHEELHOUSE python@sha256:<digest>
# stdout = pins and bounded aggregate diagnostics, NEVER raw reports. Exit 0 = the one
# predeclared mutation was detected, NOT full study conformance; exit 3 = inconclusive.
set -euo pipefail
umask 077
test "$#" = 3 || { echo "usage: $0 ENGINE_GIT WHEELHOUSE python@sha256:<digest>" >&2; exit 2; }
[[ $3 =~ ^python@sha256:[0-9a-f]{64}$ ]] || exit 2
engine=4a734105540a83f1df80d061df5049bd4b6bda4d
repo=$(git rev-parse --show-toplevel); app=$(git rev-parse HEAD)
test "$(git -C "$1" rev-parse 'v1.0.0^{commit}')" = "$engine"
test "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$3")" = linux/amd64
root=$(mktemp -d); trap 'rm -rf -- "$root"' EXIT
bundle="$root/bundle"; mkdir -p "$bundle/app/protocol2proof" "$bundle/wheels"
git -C "$1" archive --format=tar "$engine" > "$bundle/engine.tar"
for f in __init__ core_check draft_design draft_quality xpt_bridge core_sql_report synthetic_sql_compare synthetic_sql_proof; do
  git -C "$repo" show "$app:protocol2proof/$f.py" > "$bundle/app/protocol2proof/$f.py"
done
git -C "$repo" show "$app:tools/core-runtime-check.py" > "$bundle/preflight.py"
git -C "$repo" show "$app:tools/core-sql-linux-py312.lock" > "$bundle/deps.lock"
# Stage only wheel bytes actually named by a SHA in the pinned lock. Never expose
# the supplied directories, repository, user home, .env, git config or other files.
python3 - "$bundle" "$2" <<'PY'
from pathlib import Path
from hashlib import sha256,file_digest
import re,sys,shutil
dest,src=map(Path,sys.argv[1:])
wanted=set(re.findall(r'--hash=sha256:([0-9a-f]{64})\b',(dest/'deps.lock').read_text()))
if not wanted:sys.exit("empty or unsupported wheel lock")
for p in src.glob('*.whl'):
    if p.is_symlink() or not p.is_file():continue
    with p.open('rb') as f: digest=file_digest(f,'sha256').hexdigest()
    if digest in wanted:shutil.copyfile(p,dest/'wheels'/p.name)
PY
chmod -R a+rX "$bundle"
printf 'engine=%s app=%s image=%s ' "$engine" "$app" "$3"; sha256sum "$bundle/deps.lock" | cut -d' ' -f1
docker run --rm --cpus 2 --ipc private --cgroupns private --pull never --platform linux/amd64 --network none --read-only \
  --cap-drop ALL --security-opt no-new-privileges --user 65534:65534 \
  --tmpfs /tmp:rw,exec,nosuid,nodev,mode=1777,size=8g --pids-limit 512 --memory 8g \
  --mount "type=bind,source=$bundle,target=/proof,readonly" \
  --entrypoint /usr/bin/env "$3" -i PATH=/usr/local/bin:/usr/bin:/bin HOME=/tmp/home \
  LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 /bin/sh -eu -c '
  python -I -B /proof/preflight.py || exit 3
  umask 077; mkdir -p /tmp/home /tmp/engine /tmp/job
  python -c "import sys,pwd,os;assert sys.version_info[:2]==(3,12);print(sys.version, pwd.getpwuid(os.getuid()).pw_name)"
  tar -xf /proof/engine.tar -C /tmp/engine
  cd /tmp/engine; test ! -e .env
  python -m venv /tmp/venv
  /tmp/venv/bin/pip --isolated install --disable-pip-version-check --no-index --require-hashes --only-binary=:all: --find-links=/proof/wheels -r /proof/deps.lock >/dev/null
  /tmp/venv/bin/pip check
  for case in baseline mutation; do
    d=/tmp/job/$case
    if ! (cd /proof/app; /tmp/venv/bin/python -m protocol2proof.synthetic_sql_proof prepare "$case" "$d") >/tmp/job/prepare.log 2>&1; then
      mkdir -p "$d"
      printf "%s" fixture_prepare_failed >"$d/engine.status"
      continue
    fi
    mkdir "$d/report"
    if /tmp/venv/bin/python core.py validate -mem -s sdtmig -v 3-4 -ct sdtmct-2025-09-26 -ft xpt -rr -of JSON -d "$d/xpt" -o "$d/report/core" >"$d/engine.log" 2>&1; then
      printf "%s" completed >"$d/engine.status"
    else
      printf "%s" engine_process_failed >"$d/engine.status"
    fi
  done
  cd /proof/app; /tmp/venv/bin/python -m protocol2proof.synthetic_sql_compare
'
