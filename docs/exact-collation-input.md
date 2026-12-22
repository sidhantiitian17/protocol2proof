# Exact collation diagnostic inputs

Use privately and offline. Historical sample matrices (labels, X marks, crosswalks and research profiles) keep their existing research scorer. They are not directly interchangeable with this scorer: a folder label or activity ID alone cannot identify an occurrence or conditional branch. A reference custodian must independently map exact source identifiers before creating this workbook; unresolved identity is not a negative or an invented occurrence. Do not derive the reference from predictions. Neither scorer establishes independent clinical approval.

A long-format XLSX has exactly two sheets, with these headers and illustrative values:

- **Identity** (one data row): `study | version | source_sha256 | role`. Use `SYNTH | 1.0 | <same source pin> | reference` or prediction. Version is text.
- **Cells**: `design_id | activity_id | form_oid | axis | encounter_id | occurrence_id | condition_ids | state`. Example: `DESIGN-A | ACT-A | FORM.A | scheduled | VIS-BASE | INST-1 | [] | positive`. A repeated occurrence uses its distinct source occurrence ID, not a generated counter. Explicit condition IDs appear as a JSON array of exact strings. The logs axis is `logs`, with blank encounter/occurrence fields. Only predictions may have `pending`, which earns no positive credit. Do not enter locally proposed New IDs as positives. Formula or error cells, duplicates and blank/unclear identities are rejected. Reorder neither roles nor source scope to obtain credit.

Set workbook and pinned reference digests independently before score. Use private files, with no patient records.

```sh
python -m protocol2proof.collation_xlsx Reference.xlsx --workbook-sha256 "$REF_XLSX_PIN" --source-sha256 "$SOURCE_PIN" > reference.json
python -m protocol2proof.collation_xlsx Prediction.xlsx --workbook-sha256 "$PRED_XLSX_PIN" --source-sha256 "$SOURCE_PIN" > prediction.json
python -m protocol2proof.collation_diagnostic --prediction prediction.json --prediction-sha256 "$PRED_JSON_PIN" --reference reference.json --receipt reference-receipt.json --receipt-sha256 "$RECEIPT_PIN" --source-sha256 "$SOURCE_PIN"
```

The independent reference custodian provides the exact receipt bytes (and pins their SHA-256 separately). Example layout: `{"schema":"collation-reference-receipt/1","study":"SYNTH","version":"1.0","source_sha256":"<source pin>","reference_sha256":"<normalized reference JSON pin>","positive_count":1}`. The scorer refuses altered receipts, scope disagreement, or a changed positive denominator. A correct digest establishes reproducible identity, not independence, correct source mapping, or an authenticated approval.
