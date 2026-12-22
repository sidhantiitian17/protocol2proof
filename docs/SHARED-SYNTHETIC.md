# Authenticated review workspace (synthetic deployment)
This opt-in app is a separate HTTPS listener. It does **not** mount the legacy
API, expose a participant-kit upload, or import a private catalogue. It
contains only fictional Lantern, Orbit and Lantern Workbook. It is not a
clinical sign-off system. No account name proves clinical qualifications.

## Start, review, stop

With Python 3.12 and repository requirements installed, run from the checkout:

```sh
STATE="$HOME/.local/state/protocol2proof"
TLS="$HOME/.config/protocol2proof"
mkdir -p "$HOME/.local/state"; install -d -m 700 "$TLS" "$STATE"
# Install a localhost certificate trusted on the review machine and its private
# key as "$TLS/localhost.crt" and "$TLS/localhost.key"; protect the key (0600).
# Do not post keys, accept bypassed certificate warnings, or use plain HTTP.
python -m protocol2proof.shared_workbench --state-dir "$STATE" provision --user alice --workspace alpha --role reviewer --study lantern:1 --study lantern:2
python -m protocol2proof.shared_workbench --state-dir "$STATE" provision --user bob --workspace alpha --role viewer --study lantern:1
python -m protocol2proof.shared_workbench --state-dir "$STATE" serve --cert "$TLS/localhost.crt" --key "$TLS/localhost.key"
```

Provision at a private terminal: each enrollment key is random and displayed
once. Give it only to the named user through a private channel. Keys are not
command-line parameters. Sign into **https://localhost:8443/** in separate
browser profiles. Choose a study and version, inspect row citations, enter a
reason and record a decision; the viewer can read but not write. The server
records the authenticated account, never a client-supplied reviewer name.
Each workspace has its own decision SQLite file even when two workspaces share
the same fictional study. Download the draft XLSX; no production approval is
implied. Sign out to revoke the session. Restart invalidates all sessions;
workspace decisions persist. Ctrl-C stops the foreground service.

Optional Linux user service: copy the repo and its venv to the paths shown in
`deploy/shared/protocol2proof.service`, provision matching state and TLS files,
install the unit under `~/.config/systemd/user/`, then use
`systemctl --user daemon-reload` and `systemctl --user start protocol2proof`.
Stop with `systemctl --user stop protocol2proof`. Nothing is auto-installed;
systemd availability and automatic boot startup are not assumed or verified.
No public hosting, tunnel, DNS, proxy or cloud provider is configured. To use
a remote controlled private machine, infrastructure access, hostname/cert and
explicit authorization are separate requirements. Do not expose the original
localhost app or its private inputs.

## Boundary and evidence

* One process, exact HTTPS host/port and same-Origin writes; proxy headers
  disabled. Random 256-bit enrollment secrets are stored as SHA-256 digests in
  an owner-only directory. Keys are machine-generated (not user passwords).
  Revoking an account with `revoke --user alice` denies new requests with its
  existing session as well as future logins. Backup/retention and OS-account
  administration belong to the operator.
* Cookie is Secure, HttpOnly, SameSite=Strict, host-only. Absolute 30-minute
  expiry, one live session per account, per-write CSRF header. CSRF is kept
  in page memory; refreshing asks for login again. Trusted service operator
  and same OS user. No SSO/MFA, team directory, tamper-evident audit, rate-based
  denial-of-service testing, or certified GxP service.
* Grants are exact fictional study:version keys. Reads: assigned queue,
  history, cited source, exact-cell trace, grounded Q&A, visual draft-to-source
  lineage, five read-only task perspectives, crosswalk, ordinary and sponsor
  draft XLSX; comparison requires both study versions. Reviewers may record
  design decisions, evidence-checked crosswalk attestations, and explicitly
  carry existing eligible decisions from one version to its immediately
  following version. Carry requires both granted versions and current build
  IDs. No clinical threshold, mapping, or expert label is invented.
* Operator data stays outside this service. Do not enter personal or
  real study information in decisions. Narrative input and DMP execution
  are separate local tools unless explicitly routed here.
* Verify locally: `python -m unittest discover -s tests -p test_shared_workbench.py -v`
  and `python tests/shared_https_smoke.py` (includes real subprocess TLS with a
  disposable trusted fixture cert). With Playwright/Chromium installed,
  `python tests/shared_https_smoke.py --browser` additionally drives the actual
  sign-in, review, history and logout screen. No external traffic is required
  by the running workbench.
