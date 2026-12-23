# One-branch synthetic CORE SQL execution

The temporary workflow exists only to run the two invented fixtures in
[XPT-rehearsal.md](XPT-rehearsal.md). It takes no dataset, URL, image, credential
or user-defined parameter. It is not a release or clinical validation workflow.

**Trigger:** an authorized push of the frozen source tree to exactly
`proof/core-sql-v025-managed` in `sidhantiitian17/protocol2proof`.
An ordinary push to that branch triggers the job even if it already exists; other
branches, main, pull requests and fork repositories do not. No default-branch
registration or workflow dispatch is needed. Additional pushes to the same branch
would run it again. Do not mix unrelated work into the branch.

**Acquisition vs execution:** only the public repository revision, verified
upstream tag, immutable official Python linux/amd64 image manifest, and 55 locked
binary wheels from PyPI are acquired. The image manifest and its config were
independently hashed and identify Python 3.12.16. No application data,
credentials or Actions token enter the validation container. At runtime there is
no external network, writable host mount, privileged capability or host database.
This separately authorized retry uses the standard GitHub-managed Docker daemon, not a rootless daemon. Its workload is non-root, with zero capabilities and a checked read-only root, private tmpfs, offline namespace, default seccomp, no-new-privileges, effective memory/PID limits and a local socket check before engine startup. If the runner lacks them it stops; no system security policy is
weakened. The VM is ephemeral and the workflow has a 60-minute job limit.

**Read the result:** each completed case gets a separate summary with the
report digest and counts per domain. An unobserved case has a null summary, not
zero findings. A target-control success requires the complete 562-rule published
roster to be identified in both reports, plus the previously specified
CORE-000173/TA change (success without a finding in baseline, finding in mutation).
Even if unrelated rules report findings or incomplete scope, the target control
can be verified; report each case's overall verdict and coverage separately.
Neither clinical review, full submission conformance nor a clean participant
study follows from this rehearsal. No private participant data is used.

If any isolation check fails, the job reports INCONCLUSIVE. No private-kit conformance was tested.
