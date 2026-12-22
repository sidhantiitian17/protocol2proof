# Run the local review workbench

Requires Python 3.12. From the repository root, in a virtual environment:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m protocol2proof start
```

Open **http://127.0.0.1:8000/**. No account, secret, browser upload or external model
is required. The Studio opens two authored practice studies (including one with two versions).
Default startup ignores ambient kit, review database and provider settings. Restarting the
CLI discards session decisions. To use an existing authorized local kit, start a new session
with `python -m protocol2proof start --kit /absolute/path/to/participant-kit.zip`.
The five perspectives filter the overview; none authorizes a user. The local search returns
source excerpts, not verified clinical answers, and never sends protocol text to a provider.
Choose **Open evidence desk** at `/evidence` for the original workflow. Its LANTERN
versions below are compiled from source; they are not canned API responses.

| Request | Result |
| --- | --- |
| `GET /api/demo?version=1` | Original LANTERN draft, with a deliberately unresolved external test mapping |
| `GET /api/demo?version=2` | Recompiled amendment: a wider follow-up window and an additional scheduled score, plus row-level diff vs v1 |
| `python -m protocol2proof.service --demo 2` | Same structured build in the terminal, no server needed |

Programmatic entry point: `compile_study(protocol_dict, library_dict)` in
`protocol2proof.service`. It returns `study` (source obligations and pointers),
`artifacts` (eight row families and warnings), `verification` (structural checks),
and `comparison` (absent/null until compared). A supported caller can also feed
`demo.other_protocol()` and `demo.library()` into that function for an independently
authored synthetic study, ORBIT, with a different schedule and a rolling log.

Both protocols and the tiny reference library are synthetic. Missing references,
unsupported mappings and missing vendor codes must remain visible for review.
A successful structural check is **not** proof that clinical rules are valid,
a document is submission-ready, or a human has signed off. Do not use the demo
as a validated clinical system or put confidential participant data in it.

## Optional private participant kit

The application also supports a **local** participant ZIP. Do not upload it, add
it to Git, forward the output to a public host, or expose this server on a LAN.
The server reads only protocol/companion DOCX entries in the participant
protocol directory and the seven recognized participant library workbooks.
It never extracts the archive or reads organizer-only answer workbooks. The
ZIP stays outside this repository. Start a new process if its contents change.
For disposable Studio use the explicit `--kit` launcher above. For the **advanced
legacy direct-ASGI interface only**, you may explicitly configure the process
environment and optional persistence as follows. The Studio launcher intentionally
does **not** inherit these environment variables.

```sh
export P2P_LOCAL_KIT='/absolute/path/to/participant-kit.zip'
# Optional: persist review decisions in a private local directory you control.
export P2P_REVIEW_DB='/absolute/path/to/private-directory/decisions.sqlite'
python -m protocol2proof.service --list
python -m uvicorn protocol2proof.api:app --host 127.0.0.1 --port 8000
```

Use the exact study and version keys returned by `--list`. For example, to export
the bundled synthetic amendment without starting a server:

```sh
python -m protocol2proof.service --study lantern --version 2 --xlsx lantern-draft.xlsx
```

This writes only a **new** local file. The workbook includes one sheet per output
family plus Manifest, Evidence and Issues; it is not the official sponsor template.
Keep private outputs and the optional DB outside Git. Do not enter personal health
information in review rationale.

### Local API

* `GET /api/studies`: allowed study/version keys, origin (synthetic vs private).
* `GET /api/study?study=…&version=…`: ledger, eight draft row families, structural
  verification, library diagnostics, and a read-only amendment diff when available.
  If a matching M11 document exists, reconciliation reports observed scheduled
  activity × encounter cell evidence. It does not validate all narrative rules.
* `GET /api/export?study=…&version=…`: download the local draft workbook.
* `GET /api/question?q=…`: exact, case-insensitive obligation ID, activity ID,
  concept, test code, or visit-label search with source pointers. Not a general
  clinical question-answering model. `GET /api/source?pointer=…` reads an exact
  protocol pointer cited in the selected ledger. Both accept study/version.
* `GET /api/queue` (optional persona) and `GET /api/history` accept study/version.
  `POST /api/decision` accepts the current build ID and row token, the family,
  row ID, reviewer label, reason, and accept/reject/reclassify decision. No
  approval is inferred from a view or a download. An obsolete token must be
  refreshed; unresolved rows cannot be accepted. Reviewer labels are **not
  authenticated**; without a local DB path history disappears on restart.
* `GET /api/compare?study=…&version=…&other_study=…&other_version=…`: read-only
  comparison. `POST /api/amend?study=…&version=…&other_version=…`, JSON
  `{"confirm": true}`, separately evaluates previous human decisions for carry
  to the immediately following version. Stale decisions need fresh review.

The single-user server is designed for **localhost** only, with no external calls or hosted storage. The optional Local engineering desk sends bounded narrative bytes to this same-origin loopback process only; no document or derived text is persisted. It is not an authenticated service,
GxP environment, certified standards implementation, or clinical decision system.

`verification.ok` is a structural/evidence check over the generated families
against the selected ledger and library. The independent `readiness` field lists
draft blockers, unresolved rows by family, and M11 coverage separately. Even an
all-matching schedule-cell comparison is not a clinical approval.

### Hypothetical window preview

From **Scenario lab**, select a fixed encounter and a different before/after
window (integers, 0–365 days). `POST /api/what-if?study=lantern&version=1`
accepts e.g. `{"encounter_id":"follow","window_before":2,"window_after":5}`.
It copies the normalized ledger and rebuilds all eight draft families. Original
source pointers remain, with a separate `hypothetical:` marker denoting the
assumption. Inspect changed visit checks, affected rows/teams, unchanged row
count, and affected existing decisions. It does not edit the source, update
M11, save the preview, invalidate real decisions, or carry approvals forward.

### Crosswalk evidence and attributed local review

`GET /api/crosswalk?study=lantern&version=1` evaluates the included synthetic
source package against a separate pinned source registry. The response distinguishes
unresolved, ambiguous, documented-no-map and evidence-checked chains. It returns
citations and digests, **not** clinical approval or auto-generated production mappings.
No bundled authority package is assumed for other versions.

A local operator can set **both** `P2P_CROSSWALK_PACKAGE` and
`P2P_CROSSWALK_REGISTRY` to **separate local JSON files** before starting the
server. The first file follows `protocol2proof.crosswalk.v1`; the second is a
source-ID object with independently chosen `kind`, `authority`, `revision`,
`sha256`, `synthetic` boolean and `data_utf8` (exact UTF-8 source document as a JSON
string). Exactly five bounded sources are required. The operator is responsible
for the provenance of those trust anchors and any applicable licenses.
Do not commit private package/registry files. There is no package or registry HTTP upload.

`POST /api/crosswalk-review` takes explicit boolean `attest`, `build_id`,
`review_key`, `reviewer`, and `reason`. Only a checked chain without a conflicting
companion can receive this local record. It is not an authenticated SME signature,
is separate from ordinary draft decisions and never carries to another crosswalk
build. Draft XLSX downloads from the API include only the selected build's ordinary
local decision history; CLI exports do not query the review database.

Private review build identity includes the original protocol JSON byte digest,
the original companion DOCX byte digest (if present) and the digest of its
reconciliation result. A different source snapshot needs new private review.
Missing/inconclusive companions limit work to USDM-only drafts. Wrong or
unverified companion identity and conflicting schedule cells block acceptance.

### Inspect relocated evidence and review dependencies
The comparison reports `source_evidence_relocated` when an obligation's content
and its cited identity/value witnesses agree, but its JSON positions changed.
The raw coordinates and artifact diff remain visible; this diagnostic does not
transfer a review token. Private builds still bind to the exact source and
companion bytes. A changed source object, or a pointer without a matching
identity/value witness, is not treated as relocation. Supported direct
concept/activity/visit facts are compared against the raw JSON when supplied;
this is a bounded consistency check, not semantic or clinical validation.

Form Collation depends on the actual eCRF fields for that form, a reported
DMP link on its contributing plan rows, and SDTM proposals on their cited
CDASH rows. Changing a contributor review invalidates a previous local
aggregate acceptance. A rejected, reclassified or stale contributor blocks
accepting the dependent draft. Resolve the contributor first and review
the aggregate again. Pending is not approval; no status constitutes a
clinical sign-off.

**Operator-pinned SDTM value-level conditions.** For the crosswalk v1 evidence
check, an SDTM target record accepts `id`, `type`, `domain`, `variable`,
`version`, `unit_codelist` and optional `where`. A target without `where`
is the unqualified-record case. If provided, a condition must be a single
case-sensitive test-code equality, for example `LBTESTCD EQ "LANTERN"` or
`LBTESTCD = "LANTERN"`, and agree with both the protocol obligation and the
selected component's registered scope. The checked row retains this condition.
Other fields, compound expressions, unknown qualifiers or malformed inputs
stay unresolved and cannot receive a local attestation. This is a small
deterministic subset, not a general SDTM expression language or validation.

### Local engineering desk

On the **Local engineering desk**, choose a perspective or ask a supported study
question. Every result is read-only. Answers bind to the selected protocol
digest; lineage displays actual draft dependencies, not validated sponsor mappings.
Personas change task emphasis, not permissions. For a report choose **Lantern
Workbook → version 1**, then **Run fictional DMP cases**. All five cases remain
visible even without independent reviewer attestations. No data or decisions
are fabricated to make them pass.

Optional narrative reading is direct same-origin, loopback-peer only, raw
TXT/PDF/DOCX (8 MiB, no multipart, proxy or encoded body). Browser and Python
process handle the bytes in memory; no application-level document store or
outbound service. Do not deploy this local process behind a proxy or enable
body logging. To preview a single pending obligation, select the exact source units and text for study ID, version, activity, concept and visit. The parser rechecks the source digest and quoted spans. Ambiguous or unsupported scope produces no compiled study. The preview is never a new registered study; the CLI also accepts author-supplied selection files. The separate shared HTTPS application has none of these local routes.

The same Lantern Workbook panel offers two fixed fictional ZIP downloads: a sponsor workbook package and a Define XML draft. Both use simulated authoring in an isolated read-only tutorial; neither exports the selected user’s data or claims sponsor approval. The XML download is graph-checked only, without an XSD verdict.

### Word, PDF, and worksheet rehearsal

The local Studio can preview a constrained table layout in DOCX or ruled, text-based PDF. Previewing is read-only. Confirm the displayed **study, version and source SHA-256** to register that proposal locally. Confirmation does not approve any mapping. Reopen and confirm each amendment separately. The workbook receipt identifies the uploaded bytes; arbitrary JSON origin labels confer no authority. Unsupported or ambiguous schedules must be reconciled against structured USDM rather than interpreted as unconditional visits. Free-form narrative, OCR, endpoint interpretation and autonomous patient eligibility are not supported.

For scalar supplied values, download the scoped workbook, enter plain text and preview it. Select individual returned rows to save. If the study or decisions changed, get a fresh preview. This is a single-process rehearsal; names are self-declared, and saving values is not approval of the reviewed export. Complex field designs/test cases still use the existing dedicated workflow.

See [exact diagnostic collation inputs](exact-collation-input.md) for cell-level TP/FP/FN with pinned study, version, source, scope and occurrence IDs. A spreadsheet author’s name or sample flag does not establish independent expert review.

For an existing registered kit companion, an exact unique file match can open a **paired reconciliation**, not a fresh reconstruction. It uses the existing USDM to compare Word evidence and reports unresolved or discrepant cells. Explicit confirmation opens the existing version; it cannot approve mappings, import expert labels or replace the source. When only a standalone document inventory is supported, no study build is registered: inspect the source identifiers and pending scope, then supply the structured protocol or resolve the source ambiguity separately.

**What worked on the seven supplied companion versions:** Word alone exposed 95 visit and 233 activity identifiers in their appendices and 1,333 nonblank schedule marks with source locations. None of those marks had both activity and encounter independently confirmed by the strict standalone reader: **zero verified standalone schedule occurrences**. Abbreviated visit labels, split tables and notes require review. A visit number and a similar time window are not independent confirmation. The separately registered USDM path reconciled seven byte-matched companions across 12 schedule tables: 406 positive and 512 negative comparisons matched, and 1,041 entries remained unevaluated. These are comparisons on the development kit, not sensitivity or precision on a blind clinical reference. This prototype does not reconstruct arbitrary Word or PDF protocols. Independent clinical expert review is still pending.
