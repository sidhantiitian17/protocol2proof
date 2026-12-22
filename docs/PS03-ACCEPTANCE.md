# PS-03 prototype acceptance matrix

The NEST 3.0 PS-03 problem statement and participant guide request reviewable draft study artifacts, traceability, reuse decisions, evidence-backed review, amendment analysis, cross-study comparison, role-oriented workflows and cross-verification. This matrix has no invented numeric judging weights. It describes the engineering acceptance cases; it does not substitute for organizer scoring.

| Requirement | Observable engineering gate | Limits |
| --- | --- | --- |
| Eight draft output families (seven downstream families plus Form Collation) | Compile independent synthetic source; reopen exported workbook and compare row identities and obligation links; pinned simple eight-sheet template with unprojected-column report and canonical evidence workbook. | Sponsor-specific commercial template acceptance and mappings not independently approved. |
| CDASH/SDTM and NEW library entry | Preserve typed protocol properties and source IDs, project New entries as Study-level review proposals; refuse unsupported mapping or unknown CT. Generate Define-XML metadata, exercise pinned official XSD and value-level equality negative control. | Narrow value-level predicate and explicit local terms/units only, not full SDTMIG or official controlled-terminology conformance. |
| Protocol provenance and knowledge graph | Follow source coordinate→obligation→artifact row and back; distinguish protocol evidence from catalogue evidence, refuse stale pins and missing edges. | A linked source is not a clinical applicability judgment. |
| Clinical applicability, reuse and DTA | Keep unknown visit/condition/population/admin route or vendor assignment pending; demonstrate exact scoped positive and negative examples; independent source witness and explicit no-map outcomes. | Sponsor crosswalk and qualified expert decisions pending; no estimated score constitutes calibrated clinical probability. |
| DMP, edit checks and reports | Pinned independently authored synthetic observation inventory and reviewed rule; missing/wrong units remain unevaluable; report accounts for every planned case. | No invented thresholds or real patient observations; study-specific rule authoring/approval pending. |
| Amendment, hypothetical and cross-study impact | Compare two synthetic versions, added/removed/modified/unchanged; reject stale review, compare separate study; verify unaffected links; sealed amendment oracle fixed before compiler run. | Synthetic holdout is not unseen clinical expert validation. Empty target/threshold expectations in that holdout do not establish target/threshold accuracy. |
| Five persona views and grounded Q&A | Distinct Clinical Data Manager, Clinical & Medical Experts, Central Monitor, Statistician, Trial Leads perspectives; bounded natural-language query forms and source-cited results; refuse ambiguity, no writes. | Explicit templates, not a general conversational clinical advice model; personas are task views, separate from auth roles. |
| Narrative protocol input | Local bounded selectable-text PDF, DOCX and text, exact input pin and page/paragraph witnesses, ambiguity/scanned-page refusal. | No automatic clinical understanding or OCR; qualified reviewer must resolve narrative interpretation. |
| Deployment and feasibility | Real local TLS, separate workspace/roles, attributed draft review, cross-version/tenant and CSRF negative controls; synthetic desktop/phone browser and export. | No public clinical data hosting or GxP certification; synthetic data by default; operator-selected participant versions require pinned files, scoped reviewer enrollment and local HTTPS. Native and actual image execution are distinct gates. |
| Evaluation and configuration | Frozen synthetic predictions and separate oracle, reproducible config/run digests, eight-family projection and operational gates. Independent reviewer packets support blind expert assessment. | **Independent clinical expert review pending.** Synthetic checks, aggregate reference diagnostics and unit tests do not establish clinical accuracy. |

## Study drafts

The matrix above describes the strict compiler, which leaves a row empty until sponsor evidence exists. The [study draft](study-drafts.md) sits beside it and goes from a protocol file to a reviewed workbook.

| Step | What a person can do | Observable gate | Limits |
| --- | --- | --- | --- |
| Open | Load a USDM v4 JSON file against the participant library | Broken files are refused with a reason and not listed | No Word or PDF drafting |
| Suggest and decide | Approve, change or reject a form for each activity, vendor transfers, visit checks, trial design and endpoints | Reviewed download holds approved items only and is refused while any is open | A suggestion score is not clinical accuracy |
| Complete | Supply vendor values, codes, variables, fields, limits and test cases | Append-only log with names; a changed row asks again | Checked for format only |
| Check | See broken links, missing cases and SDTM limits; download trial design for CDISC CORE | Each rule has a test that breaks it | CORE covers five trial design datasets, not subject data |
| Amend | See every element as added, removed, modified or unchanged, with affected outputs, teams and decisions | Renumbering or reordering shows no change | Does not judge clinical importance |
| Try a change | Change a visit, endpoint, activity or sample size and draft the study again | Real versions and decisions stay as they were | One change at a time; changes can be combined |
| New forms | Get proposed variables, checks, metadata and a library-candidate mark | Approved with the form, replaceable field by field | Wording rules; needs a standards specialist |
| Trace | Walk from a protocol element to its outputs and back; one record for each artifact | Every edge is a link the draft used | A link is not a clinical judgment |
| Compare | See what two studies share | Same library item in both | Not clinical equivalence |
| Roles | See one role's outputs and review items | Five roles, set in configuration | A view, not access control |
| Ask | Search the study, or get cited sentences from a connected model | Sentences without support from their cited passage are removed | A cited answer can still misread its source |

`python tests/browser_study_draft.py` runs these steps in a real browser on synthetic data.

## Reproduce engineering gates

- `python -m unittest discover -s tests -v`
- `node --test web/tests/*.test.mjs tests/shared_reviewed_download.test.cjs`
- `python tests/browser_smoke.py`; `python tests/browser_engineering.py`; `python tests/shared_https_smoke.py --browser` (requires pinned Playwright Chromium; browser unavailability is not a pass).
- Follow [official pinned XSD acquisition and validation](SPONSOR-DELIVERY.md); verify against generated bytes, not only an internally built tree.
- `python -m protocol2proof.sealed_holdout tests/fixtures/holdout/alderglass --manifest-sha256 a4aa56817c8ac388e3e34b755e30fb9ff21f4836e5a68a6c0d2fc2f630918fe6`.

The primary remaining external dependency is independently sourced, study-specific sponsor metadata and qualified clinical expert review. The prototype deliberately refuses to assert unsupported associations rather than fill gaps with invented clinical facts.
