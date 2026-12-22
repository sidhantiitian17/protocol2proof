# Plan a private evidence request

On the local review server, open **GET /api/evidence-gaps?study=lantern&version=1**. For a selected participant study replace both identifiers. This report has no write, approval or import operation. It is keyed to the original protocol digest and source library digests where available. Keep participant results private.

Start with `requests`, ordered by the number of distinct affected obligations, not by presumed clinical severity. One occurrence can need multiple independent facts; summing queue sizes does not count unique occurrences. Each request names the responsible source authority, the minimum data to ask for, and the occurrences where a reviewer can check its scope. This does not infer that a sponsor possesses those data.

Use an occurrence's `families` to distinguish:

- **unknown_route**: request channel evidence before requesting collection/vendor specifics.
- **outside_declared_route**: this family is outside the evidenced acquisition route; not a clinical contraindication.
- **missing_artifact**: expected by route/generation policy, but no linked draft row exists.
- **unresolved_draft**: a row exists but lacks the concrete draft linkage; placeholders do not close a request.
- **draft_link_only**: a draft has the indicated IDs or bounds; not necessarily correct and never a clinical approval.
- **unknown / explicitly_not_required**: no confirmed report linkage, versus a checked, attributable and occurrence-specific source decision that no report is needed. A null ReportID alone cannot establish nonrequirement.

Candidate cell counts and scope fact names are navigation aids, not sponsor evidence. Study population membership is not per-patient eligibility. Taking action on a request requires checking exact source applicability, registering evidence via the separate operator workflow, and independent clinical review. A shorter queue is not a clinical accuracy metric.

## Reproduce coverage (not accuracy)

The following source-only local check enumerates the registered private protocol versions. It does not use organizer files, expected Collation rows, or adjudicated labels. It prints counts, not source content. It cannot measure clinical precision/recall.

```python
import os
from collections import Counter
from protocol2proof.candidate_matrix import build_candidate_matrix
from protocol2proof.evidence_gaps import compile_gaps
from protocol2proof.service import StudyCatalog

catalog = StudyCatalog(os.environ["P2P_LOCAL_KIT"])
totals, states, requests = Counter(), Counter(), Counter()
for study in catalog.list()["studies"]:
    if study["source"] != "private_participant_kit":
        continue
    for version in study["versions"]:
        key = study["id"], version
        build = catalog.build(*key)
        matrix = build_candidate_matrix(build["ledger"], build["library"])
        result = compile_gaps(build, catalog.occurrence_graph(*key), matrix)
        totals.update(versions=1, occurrences=result["occurrence_count"], cells=result["candidate_cell_count"])
        states.update(s for row in result["rows"] for s in row["families"].values())
        requests.update({r["request_id"]: r["occurrence_count"] for r in result["requests"]})
assert sum(states.values()) == 8 * totals["occurrences"]
print(totals, states, requests)
```
