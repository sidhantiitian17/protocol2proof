# Replaying data-management checks (synthetic observations only)

Run `python -m protocol2proof.dmp_execution --demo`. An isolated memory-only store simulates a tutorial operator's review on the fictional workbook study. The authored five-case inventory gives **1 manual-review flag, 2 within-rule, 2 not evaluable**: a missing observation and an incompatible unit. Exit zero means the report was generated, **not** that every check evaluated or that the plan is clinically approved.

For other authorized studies configure the existing operator-local pinned crosswalk and rule sources, and review the desired current build in the workbench. This CLI reads those existing local decisions; it cannot create a decision. Use invented nonidentifying synthetic observations only. Never include subject identifiers, patient records, credentials or free-text clinical narratives.

```sh
python -m protocol2proof.dmp_execution \
  --study STUDY_KEY --version CATALOG_VERSION_KEY --review-db existing-local.sqlite \
  --plan plan.json --plan-sha256 "$PLAN_PIN" \
  --observations synthetic-batch.json --observations-sha256 "$BATCH_PIN"
```

Plan schema `p2p-dmp-plan-v1`: exact ledger `study_id` and `version` (not the short catalog key), crosswalk `build_id`, and `expected`: up to 4,096 unique `{case_id, rule_id}` entries covering **every** registered rule. Set expected test cases independently before evaluating. Record the SHA-256 of canonical UTF-8 JSON (sorted keys, compact separators, no ASCII escaping or NaN) separately. This pins inputs; it cannot prove who authored them or whether a synthetic case universe is clinically representative.

Observation schema `p2p-synthetic-observations-v1`: pinned `plan_sha256` and `rows` of `{case_id, observation}`. Each observation includes study_id, version, obligation_id, mapping_id, encounter_id, condition, population, timing, measure, unit, acquisition (EDC form/field or registered vendor), numeric value. These are supplied by the observation author, **not** filled from the predicted rule. Unplanned/duplicate case IDs, mixed plan identities, unknown top-level fields, stale builds, extra rules and pin mismatches refuse the run. Missing rows and nonmatching scope/value are counted as not evaluable, not quietly dropped. A zero-length plan cannot pass. CLI JSON files are capped at 4 MiB, duplicate property names refused. The synthetic schema label is an operator contract, not a de-identification classifier.

An operator's pinned rule optionally declares `day_window: {anchor_id, min_day, max_day}` with literal integer, inclusive bounds. These are calendar-day offsets (not ISO durations or elapsed hours). The observation must additionally carry `time_evidence: {anchor_id, anchor_date, observed_date}` with the exact anchor and two ISO calendar dates. Missing/wrong anchors, dates or out-of-window observations do not evaluate. Without a numeric window the trace explicitly says `label_only`: only exact scope labels are checked, and clock-time applicability is **not** verified. The system does not infer a date window, population, unit conversion or numeric boundary from prose or unverified metadata.

The report groups each expected case under its **source-linked** report ID, retaining outcomes and review-key/source citations. Unreviewed or unsupported rules still count in the case inventory, but never receive an invented report ID. Rule and case evidence are not clinical signatures. Output includes no observation values or reviewer identities. No patient action is ever taken. No authentic sponsor inputs, true patient timestamps or clinical judgment are established by passing these fixtures.

For the workbench, `tutorial_report(catalog, store, build_id)` is read-only and uses the same current crosswalk review as the workbook download. Without those reviewed mappings the tutorial cases are deliberately unresolved. Unlike `--demo` it never simulates attestations.
