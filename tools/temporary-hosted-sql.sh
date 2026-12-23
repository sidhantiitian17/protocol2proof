#!/usr/bin/env bash
# Only for the dedicated branch creation workflow. No input arguments or study paths.
set -euo pipefail
umask 077
bad(){ printf '{"hosted_status":"INCONCLUSIVE","reason":"%s"}\n' "$1"; exit 3; }
[[ $# == 0 && $(id -u) != 0 ]] || bad HOST_SCOPE
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_REF:-} == refs/heads/proof/core-sql-v025-managed ]] || bad HOST_SCOPE
root=$(mktemp -d /tmp/core-hosted.XXXXXXXX)
unset DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH
export DOCKER_CONFIG="$root/dockerconfig" DOCKER_HOST=unix:///var/run/docker.sock
mkdir -m 700 "$DOCKER_CONFIG"
shopt -s nullglob
py=("${RUNNER_TOOL_CACHE:?}"/Python/3.12.*/x64/bin/python3.12)
(( ${#py[@]} > 0 )) || bad HOST_PYTHON_MISSING
export PATH="$(dirname "${py[-1]}"):$PATH"
[[ -S /var/run/docker.sock ]] || bad MANAGED_DAEMON_UNAVAILABLE
docker info --format '{{json .SecurityOptions}}' | grep -Eq 'name=seccomp,profile=(builtin|default)' || bad DAEMON_SECCOMP_UNAVAILABLE
image=python@sha256:139b4d7d7a59d354cc889099e972f4b3e1652b71ee03209024e74c76660d8ac7
docker pull --platform linux/amd64 "$image" >"$root/image.log" 2>&1 || bad PINNED_IMAGE_UNAVAILABLE
git clone --quiet --depth 1 --single-branch --branch v1.0.0 --no-checkout https://github.com/verisianHQ/cdisc-rules-engine.git "$root/engine" || bad ENGINE_FETCH
test "$(git -C "$root/engine" rev-parse 'v1.0.0^{commit}')" = 4a734105540a83f1df80d061df5049bd4b6bda4d || bad ENGINE_PIN
mkdir "$root/wheels"
python3 tools/temporary-proof-wheels.py "$root/wheels" || bad PINNED_WHEEL_UNAVAILABLE
# Contains no tokens or real records. Emit only structured, bounded evidence from the reviewed harness.
rc=0
bash tools/core-sql-manual.sh "$root/engine" "$root/wheels" "$image" >"$root/proof.log" 2>&1 || rc=$?
# The proof emits this bounded single event before extracting or loading the engine.
if ! grep -Fxq '{"managed_preflight": "CONFIRMED"}' "$root/proof.log"; then
  grep -Ex '\{"managed_preflight": "(IDENTITY|PRIVILEGES|NETWORK|ROOTFS|TMPFS|LIMITS|CREDENTIALS|LOCAL_IPC|UNOBSERVED)"\}' "$root/proof.log" | head -1 || true
  bad MANAGED_PREFLIGHT_MISSING
fi
printf '%s\n' '{"managed_preflight":"CONFIRMED"}'
python3 -m protocol2proof.hosted_core_evidence "$root/proof.log" "$rc" || bad HARNESS_INCONCLUSIVE
