#!/usr/bin/env bash
# Only for the dedicated branch creation workflow. No input arguments or study paths.
set -euo pipefail
umask 077
bad(){ printf '{"hosted_status":"INCONCLUSIVE","reason":"%s"}\n' "$1"; exit 3; }
[[ $# == 0 && $(id -u) != 0 ]] || bad HOST_SCOPE
root=$(mktemp -d /tmp/core-hosted.XXXXXXXX); unit=
cleanup(){ if [[ -n "$unit" ]]; then systemctl --user stop "$unit" >/dev/null 2>&1 || true; fi; }
trap cleanup EXIT
# Hosted VM is disposable. No socket/config/credentials inherited; never use system Docker.
unset DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH
export DOCKER_CONFIG="$root/dockerconfig" XDG_RUNTIME_DIR="$root/runtime" DOCKER_HOST="unix://$root/runtime/docker.sock"
mkdir -m 700 "$DOCKER_CONFIG" "$XDG_RUNTIME_DIR"
# System Python on Ubuntu 22.04 is 3.10; hash verification uses the preinstalled hosted 3.12.
shopt -s nullglob
py=("${RUNNER_TOOL_CACHE:?}"/Python/3.12.*/x64/bin/python3.12)
(( ${#py[@]} > 0 )) || bad HOST_PYTHON_MISSING
export PATH="$(dirname "${py[-1]}"):$PATH"
python3 -c 'import sys; assert sys.version_info[:2]==(3,12)' || bad HOST_PYTHON_MISSING
for tool in systemctl systemd-run dockerd-rootless.sh rootlesskit newuidmap newgidmap docker; do command -v "$tool" >/dev/null || bad ROOTLESS_UNAVAILABLE; done
# Require the hosted user's subordinate ID range; never alter kernel policy/permissions.
awk -F: -v u="$(id -un)" '$1==u && $3>=65536 {ok=1} END {exit !ok}' /etc/subuid || bad ROOTLESS_UNAVAILABLE
awk -F: -v u="$(id -un)" '$1==u && $3>=65536 {ok=1} END {exit !ok}' /etc/subgid || bad ROOTLESS_UNAVAILABLE
# Use the installed user manager only; do not create one, relax AppArmor/sysctls,
# install packages, or request privileged cgroup delegation. The UID must own the bus.
bus=/run/user/$(id -u)/bus
[[ -S "$bus" && -O "$bus" ]] || bad USER_MANAGER_UNAVAILABLE
export DBUS_SESSION_BUS_ADDRESS="unix:path=$bus"
systemctl --user show-environment > /dev/null 2>&1 || bad USER_MANAGER_UNAVAILABLE
unit="p2p-core-rootless-${root##*.}.service"
systemd-run --user --quiet --unit="$unit" --collect --property=Delegate=yes \
  --property=Type=exec --property=RuntimeMaxSec=3100 \
  --setenv="XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" --setenv="DOCKER_CONFIG=$DOCKER_CONFIG" \
  "$(command -v dockerd-rootless.sh)" --host="$DOCKER_HOST" --data-root="$root/data" \
  --exec-root="$root/exec" --pidfile="$root/daemon.pid" || bad USER_SERVICE_START
for _ in {1..60}; do
  if [[ -S "$XDG_RUNTIME_DIR/docker.sock" ]] && docker info > /dev/null 2>&1; then break; fi
  systemctl --user is-failed --quiet "$unit" && bad USER_SERVICE_EXITED
  sleep 1
done
docker info --format '{{json .SecurityOptions}}' 2>/dev/null | grep -q '"name=rootless"' || bad ROOTLESS_UNAVAILABLE
image=python@sha256:139b4d7d7a59d354cc889099e972f4b3e1652b71ee03209024e74c76660d8ac7
docker pull --platform linux/amd64 "$image" >"$root/image.log" 2>&1 || bad PINNED_IMAGE_UNAVAILABLE
# Check uid_map, memory & PID limits ACTUALLY effective. Fail if hosted cgroup delegation is unavailable.
docker run --rm --pull never --platform linux/amd64 --network none --cap-drop ALL --security-opt no-new-privileges --read-only --user 65534:65534 --pids-limit 512 --memory 8g --entrypoint /bin/sh "$image" -ec '
   awk "\$1 == 0 && \$2 != 0 {ok=1} END {exit !ok}" /proc/self/uid_map
   test "$(cat /sys/fs/cgroup/memory.max)" = 8589934592
   test "$(cat /sys/fs/cgroup/pids.max)" = 512
' >"$root/isolation.log" 2>&1 || bad ROOTLESS_RESOURCE_LIMITS
git clone --quiet --depth 1 --single-branch --branch v1.0.0 --no-checkout https://github.com/verisianHQ/cdisc-rules-engine.git "$root/engine" || bad ENGINE_FETCH
test "$(git -C "$root/engine" rev-parse 'v1.0.0^{commit}')" = 4a734105540a83f1df80d061df5049bd4b6bda4d || bad ENGINE_PIN
mkdir "$root/wheels"
python3 tools/temporary-proof-wheels.py "$root/wheels" || bad PINNED_WHEEL_UNAVAILABLE
# Contains no tokens or real records. Emit only structured, bounded evidence from the reviewed harness.
rc=0
bash tools/core-sql-manual.sh "$root/engine" "$root/wheels" "$image" >"$root/proof.log" 2>&1 || rc=$?
python3 -m protocol2proof.hosted_core_evidence "$root/proof.log" "$rc" || bad HARNESS_INCONCLUSIVE
