Linux local HTTPS demonstration only. The app binds loopback inside the container;
a bridge port mapping alone will not reach it. With a rootless runtime that supports
the host network namespace, use host networking only on a trusted local machine.
If rootless host networking is not supported use the documented native HTTPS service.
Do not change the listener to a public interface.

Build from a clean source checkout: `docker build -f deploy/shared/Dockerfile -t p2p-local .`.
Use a private named volume mounted at /state; confirm UID 10001 owns it with mode 0700.
Run provision once per account, then serve using the same volume:
```
docker volume create p2p-state
docker run --rm -it --network none -v p2p-state:/state p2p-local provision --user alice --workspace alpha --role reviewer --study lantern:1
docker run --rm --network host --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp -v p2p-state:/state -v "$TLS:/tls:ro" p2p-local
```
TLS must be operator-provisioned for localhost, readable by the mapped runtime UID only
for private keys. Check `curl --cacert "$CA" https://localhost:8443/`; a login page
is not an authenticated workflow test. Restart with the same volume; decisions should
persist while old browser sessions cease working. For acceptance run the actual
HTTPS smoke in tests/shared_https_smoke.py. No credentials or private kit belong in
the build context. No public deployment, clinical validation, or image build proof
is implied by this recipe. Base tag and transitive dependencies are not digest locked.

The COPY manifest includes the authenticated UI and named authored fictional workbook resources used during startup; external kits, labels, keys and reviewer state are never baked into the image. `python -m unittest discover -s tests -p test_container_recipe.py` starts the app from the exact native COPY payload in an isolated temporary directory and checks authenticated proposal and workbook delivery. That check does not build a container image.
