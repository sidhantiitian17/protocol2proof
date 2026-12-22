# Private activity blind scoring (software only)

Use the neutral `activity_packet` JSON and its original manifest. Give reviewers only those materials and two blank responses. Keep predictions, candidate-build details, ablations, developer benchmark results and reproducibility archives separate. The source list may have been seen by developers; this is prediction-blinded for reviewers, not necessarily developer-unseen.

Before collecting reviews, on a source-only path, freeze one JSON prediction per neutral packet key. Join using study, version, design and local activity, never local activity alone. The JSON top level is:

```text
{"schema":"blind-activity-prediction/1","packet_sha256":"<packet digest>","prediction_origin":"source_only_attested","answers":[{"key":"<packet row key>","decision":"undetermined","library_forms":[],"new_form_titles":[]}]}
```

Each answer has exactly those four keys. Put official library IDs in `library_forms`, source-derived provisional titles in `new_form_titles`. Use `library_only`, `new_only`, `mixed`, `no_crf`, or `undetermined` consistently. Empty/withheld matches are `undetermined` unless the source independently supports `no_crf`. A provisional title is not a sponsor OID. If a prediction can only nominate generic New, use the appropriate New/mixed decision with an empty title list, never a placeholder title or identifier. This can receive activity-level New category agreement only, not primary exact-set or named-New-link credit. Reviewers cannot supply generic unnamed New as a final positive reference: cite a specific provisional form or use undetermined. Preserve both baseline and separately registered amendment keys when both are present. Record the exact candidate version/profile, packet digest and prediction-byte digest separately before reviewers receive the neutral packet. The scorer cannot authenticate this chronology.

Each reviewer completes the existing private activity-packet response with cited rationale. A third distinct adjudicator supplies only disagreements or both-reviewer undetermined cases, using the same answer shape and envelope except for schema `blind-activity-adjudication/1`. If no cases have yet been adjudicated, use a valid packet-bound envelope with null reviewer ID/timestamp, false attestation and empty answers. Do not fabricate a third sign-off. A real adjudication may retain a cited undetermined judgment, which is not a negative label.

Run locally, without opening any raw reference workbook:

```sh
python -m protocol2proof.blind_activity_scoring \
  --packet "$PACKET" --packet-sha256 "$PACKET_PIN" \
  --manifest "$MANIFEST" --manifest-sha256 "$MANIFEST_PIN" \
  --prediction "$PRED" --prediction-sha256 "$PRED_PIN" \
  --reviewer-a "$A" --reviewer-a-sha256 "$A_PIN" \
  --reviewer-b "$B" --reviewer-b-sha256 "$B_PIN" \
  --adjudication "$ADJ" --adjudication-sha256 "$ADJ_PIN"
```

Inputs are six separate byte-pinned artifacts. Exit 2 rejects malformed/incomplete input, 1 reports required adjudications still missing and withholds scores, 0 reports completed software scoring. Exact-role positive sets are one-to-one per activity; OIDs and normalized provisional-title identities do not substitute for each other. `no_crf` is an explicit negative; `undetermined` is counted separately and excluded from determined-link precision and recall. Keep cohort denominator, determined count, withheld cases, and off-target suggestions visible. Baseline and amendment metrics are separate. The report is aggregate-only. Hashes identify bytes and declared reviewer IDs must differ, but neither authenticates reviewer identity, reviewer independence, or time of sealing. Independent expert validation remains pending unless separately demonstrated.



## One-shot evaluation and output boundary

This scorer is deterministic and read-only: replaying the identical pinned artifacts
prints the same aggregate result. Substituting bytes while retaining old pins fails,
and a reviewer response from another packet fails even with its own correct byte pin.
An operator could replace pins and rerun a new prediction against earlier labels.
This software does not enforce one-shot access, prevent reopening a process, guard
against filesystem rollback, or prove that instructions were followed. One-shot
discipline requires a custodian independent of the predictor: register the exact
profile/commit, scope and predictions first, keep labels separate, then score once
and preserve that aggregate report and pins in an independent immutable record.
Treat any predict-after-scoring rerun on the same labels as a retrospective analysis,
not a fresh blind result. Tune only on development sets; use a new sealed cohort to
make a new blind claim.

The scorer does not print per-activity answer vectors, identities, citations or
rationales. Keep its aggregate report and digest list with the evaluation custodian;
do not distribute it to reviewers while labels are being created or adjudicated.

### From a spreadsheet to a sealed review
`python -m protocol2proof.blind_worksheet LABELS.xlsx PACKET.json --packet-sha256 "$PACKET_SHA"`
checks an intake sheet against the baseline activity identities, source metadata and catalogue.
It accepts blank sheets and reports only how many votes exist; a malformed vote is an error.
It does not generate scores, sign anyone's name, or pretend that a bare NEW vote names a distinct
form. Reviewers must finish cited, independent structured responses for adjudication.

To freeze a prediction for every source activity, run
`python -m protocol2proof.activity_prefreeze KIT.zip PACKET.json --packet-sha256 "$PACKET_SHA" --recipe "$RECIPE" --recipe-sha256 "$RECIPE_SHA" --routes "$ROUTES" --routes-sha256 "$ROUTES_SHA" --profile no-bc-plus --catalogue-sha256 "$FULL_CATALOGUE_SHA" --candidate-revision "$BUILD_SHA" --out PRIVATE-PREDICTIONS.json --sidecar PRIVATE-TIERS.json`.
Use the neutral packet and blank responses for reviewers, **never the predictions**. Keep an
independent receipt for the emitted SHA, the candidate revision and the declared profile before
collecting labels. The tool refuses an existing output path. That is not an authenticated
timestamp, a one-shot scoring guarantee, or independent clinical validation.

Pin the complete normalized matcher catalogue (all form fields, including keywords), not merely the form OIDs. The reviewer-visible catalogue projection is also checked. Keep the tier sidecar and receipt with the evaluation custodian, never with reviewers. An existing prediction cannot be reclassified after seeing labels.
## Owner-only source-tier audit

Freeze the source-only provenance sidecar before obtaining any labels, and keep it
away from reviewers. Use an independently pinned sidecar generated from the exact
registered source, configuration and nomination decision trace. The sidecar schema
is `blind-activity-provenance/1`: `packet_sha256`, `prediction_sha256`, registered
`profile` (`no-bc-auto` or `no-bc-plus`) and `rows`. Each activity appears once with
`key`, `tier` (`BC`, `CITED`, `NAME`, `CLASS` or `PENDING`), a closed per-tier
`rule` code, and `decision_sha256` (canonical JSON hash of the original prediction
answer row, including the activity key, decision, official library IDs and
provisional titles). In `no-bc-plus`, only `PENDING` represents `undetermined`.
In `no-bc-auto`, `CLASS` configurations remain visible but intentionally
abstain along with `PENDING`; a CLASS row may not emit as an automatic decision. Do
not include source text, evidence details, names or answer values in provenance
records. Digests detect substitution against the preregistered record, not false
claims by the recording tool or a custodian who substitutes the pins.

Add `--provenance "$SIDECAR" --provenance-sha256 "$SIDECAR_PIN"` to the
command above to audit the frozen tiers without changing the prediction bytes.
The tiered report contains per-cohort, per-tier and per-rule aggregates only. It
distinguishes incorrect recommendations (including unsupported extra forms),
exact decisions, partially supported sets, category-only New, model abstention,
unresolved reviews and adjudicated undetermined reference answers. Undetermined
reference answers cannot establish correctness; a generic New suggestion still
counts as a nomination if one was made on such a case.

Under the fixed software-only `blind-tier-promotion/1` policy, no tier can use
partial success, abstention or missing authority to pass: a candidate needs exact
decisions for every registered activity, every required adjudication, and no
undetermined reference. Any incorrect determined recommendation from a `CITED` or
`NAME` rule requires demoting that specific rule to CLASS/manual in a future
frozen run, not rewriting or rescoring this run. Positive/negative, tier and
denominator counts are preserved. Exit 1 with provenance can also mean the
promotion gate withheld eligibility despite completed scoring; check the report.
A pass does not authorize clinical use, publication or a rule upgrade.
