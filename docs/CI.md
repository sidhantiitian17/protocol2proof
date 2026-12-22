# Synthetic integration gates

The GitHub workflow runs on pushes to `integration/**` and pull requests targeting
those branches. The logic job uses Ubuntu 24.04; the sandboxed browser job uses Ubuntu 22.04.
Both have read-only repository access. Neither deploys, uses repository secrets, reads a participant kit, or uploads
reports, screenshots, workbooks or clinical records.

| Gate | Reproduce from repository root | Required result |
|---|---|---|
| Python | Python 3.12: `python -m pip install -r requirements.txt`, then `python -m unittest discover -s tests -v` | Exit 0; review any skips in the job log. |
| JS | Node 22: `node --test web/tests/*.test.mjs` | Exit 0; JS logic/markup is not a browser result. |
| Browser | On non-root Linux: install the same requirements plus `playwright==1.62.0`; `python -m playwright install --with-deps chromium`; `python tests/browser_smoke.py` | Exit 0 and explicit PASS from a real browser. Missing packages/binary, sandbox failure, or blocked launch are **not** a pass. |

The browser test starts its own local server on an ephemeral loopback port.
Unset `P2P_LOCAL_KIT` and `P2P_REVIEW_DB`; pre-set values are rejected.
Only the two synthetic studies and fresh in-memory review state are allowed.
It checks study/version changes, all eight family views, keyboard focus, a
source excerpt, the review form, the actual downloaded workbook’s study ID,
version and draft status, and overflow/focus on a 390px viewport.

Keep the Chromium sandbox enabled. If the runner cannot launch the sandbox or
download the pinned browser, report the browser gate as blocked/failed; do not
suppress that job, switch browser versions, or disable isolation to get green.
Desktop Chromium at phone width is not physical-device or screen-reader testing.
Same-origin request checks are not proof of OS-level network isolation. A green run
is prototype evidence for its tested commit, not a clinical validation or approval.

Hosted run 50649645032 could not start sandboxed Chromium on the Ubuntu 24.04
runner. Changing the browser runner image is an environment-only retry, not a
passing result. The same pinned browser and sandbox requirement still apply.
