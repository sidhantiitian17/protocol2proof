# What the evidence desk measures

In **Structural and evidence checks**, follow **Open the study evidence ladder** for the active version. The printable page and its JSON counterpart report local measurements, not a completion score. The URL pins the selected protocol. A missing, malformed or changed pin refuses the request. The report carries separate protocol, normalized library, draft artifact, review-candidate, package source and record digests. These identify data and code, not investigator identity. The record digest is SHA-256 of compact, key-sorted UTF-8 JSON excluding the record digest itself.

The synthetic workbook check exports an XLSX, opens it again and compares each family's ordered row identifiers and full obligation links against its source draft. An empty sheet with zero expected rows is a valid structural comparison, not a populated artifact. This is not an independent clinical reference, row-value equality, or an export of reviewer-accepted rows. Private participant inputs do not run the synthetic check.

Candidate cells, candidate-covered obligations, strict draft rows and independently reviewed mappings have different units. A draft row does not count as a correct prediction. An obligation with no candidate is not automatically a justified abstention or a proven omission. No linked reference means these measures and clinical accuracy are **not evaluated** rather than zero. The private study inventory is never pooled.

A standards comparison, public metadata comparator, agreement across sources, genuine expert adjudication and organizer blind scoring are separate rungs. They remain **No linked score** on this study unless an integration can bind the actual evidence to its inputs. Neither a public source's existence, an old result on another scope, nor a fictional tutorial ballot fills these rows. Optional local evidence, described below, is displayed as a separate operator-bound evaluation. It cannot set any independent rung to verified. An organizer-permitted study and authenticated independent reviewers are external prerequisites, not software output.

API: GET /api/evidence-ladder (JSON) or /api/evidence-ladder/report (printable HTML) with study, version and full protocol_sha256 from the selected study's source_binding.

## Optional owner-local evaluation attachments

Default: no files read. For a deliberate attachment, obtain the base JSON on the target revision **without** either environment variable. Copy its exact study ID (not the GUI alias), protocol version and pins. Separately freeze the inputs/outputs of `python -m protocol2proof.selection_metrics` or `python -m protocol2proof.candidate_adjudication` at production time. The external digest identifies the bytes an owner selected; it cannot prove when they were pre-registered.

Compose one private UTF-8 JSON envelope. Do not put private packs, result rows or published participant references in Git, CI or URLs. Manifest/report are JSON objects, not file paths. The operator can include one result of each producer.

```text
schema: local-evaluation-binding/1
authority: owner_asserted_scope
study_id, version: exactly as in the base ladder
protocol_sha256: base.source_sha256
ladder_base_sha256: base.record_sha256
evidence: [
  {manifest, report,
   run: {producer, producer_sha256, input_sha256, output_sha256},
   run_sha256}
]
```

* `producer` is `selection_metrics` or `candidate_adjudication`. Freeze `producer_sha256` from the exact producer module file used in that local run. It must equal the installed file's raw-byte SHA-256.
* The selection manifest is the scoring input and report is its `reference-selection/1` output. The importer recomputes the full score, checks equality, and returns only the study/version row's aggregate numerators and denominators. Since the scoring manifest does not identify the protocol bytes, linkage to those bytes is **the operator's assertion**.
* For candidate adjudication use the blind packet as manifest and `adjudicated-cells/1` result as report. Every one of 60–100 packet items must bind the exact study/version/protocol hash. Mixed-study packets, including the default six-study demo, cannot establish per-study results. The importer checks packet pin, exact item membership, decisions, resolutions and counts. It does **not** reread the ballots, authenticate raters or report expert accuracy. A synthetic source always displays synthetic evaluation.
* `input_sha256`, `output_sha256` and `run_sha256` are the canonical JSON digests of manifest, report and run. Use `protocol2proof.blind_validation.digest`; do not hash pretty-printed JSON for these fields. They bind the supplied artifacts, not an external signature or proof of execution.
* Store the envelope owner-locally. Set `P2P_EVALUATION_BUNDLE` to its path and `P2P_EVALUATION_SHA256` to its separately approved **raw file** SHA-256 when launching the desk. Neither configuration key is an HTTP parameter. The digest is checked before parsing. Missing pins, stale inputs or packages, contradictory scores, a different active study and a changed result are rejected, not shown as empty success. Unset both variables to detach. Only projected numbers, fixed caveats and digests enter the JSON or HTML result.

## Inspect exact form/visit decisions

Open **Inspect the cell decision trace** on the selected study's evidence ladder. The read-only page and its JSON download bind the exact study, version, protocol pin and full ladder record SHA. It separates emitted suggestions, considered-but-not-emitted form/visit cells, and strict draft rows. Expand a reason for its protocol and catalogue citation coordinates; the output omits condition narratives and proposed values. Unrecognized locator formats are represented by a digest. These files remain private to the operator.

A cited matcher refusal is not a clinician's determination that the protocol is insufficient. Without an external exact-cell reference, unlinked reference cells have no measured count or denominator. A self-attested ballot is not an independently authenticated label. Neither absence of a trace row nor an empty results table means a form was clinically unnecessary.
