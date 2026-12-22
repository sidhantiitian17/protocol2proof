# Reviewed metadata interchange (fictional tutorial only)

For a local developer, select the lantern-workbook study, make local review
attestations in the crosswalk, and read its build_id. Download
`GET /api/metadata-interop.xlsx?study=lantern-workbook&version=1&build_id=<build_id>`.
An old build gets 409; an unreviewed study exports headers and the draft status only.

* **Study mappings** uses the column dictionary in pharmaverse's
  [sdtm.oak 0.2.0 Path to Automation](https://pharmaverse.github.io/sdtm.oak/articles/study_sdtm_spec.html).
  This is a *draft*, not a published executable workbook schema. The 33 columns
  follow the published dictionary, normalizing its typographical wrap in
  `target_sdtm_variable_controlled_terms_or_format`. The package is
  [Apache-licensed](https://pharmaverse.github.io/sdtm.oak/index.html);
  no R source, bundled examples or trial-derived datasets were copied.
  Only authored metadata for condition_add with assign_no_ct or assign_ct
  is projected. We do not execute R expressions, transform observations,
  derive semantic equivalence, or claim the R package reads this file.
  A conditional assignment must declare its raw predicate. A codelist ID
  for assign_ct is preserved, not evidence for any individual term mapping.
* **Row evidence** binds each physical spreadsheet row to a locally reviewed
  decision, build, source revision digest and occurrence scope. Read it with
  Study mappings; the latter alone is not evidence of study applicability.
  **Unresolved** records attested mappings with missing/unsupported OAK metadata.
  A DTA ID is not a raw dataset name; a sponsor method description is not an
  algorithm. No defaults substitute for either.
* **Transfer draft** lists source-backed registered lab test identifiers,
  specimen, unit and visit, with unagreed collection timepoint and transfer
  frequency left blank. Collection visit is not file-delivery frequency.
  This locally designed worksheet is not a standard LAB message, a signed
  DTA, or a regulatory export. The [HL7/CDISC STU1 Laboratory guide](https://hl7.org/fhir/uv/cdisc-mapping/STU1/lb.html)
  explicitly separates SDTM LB mappings from LAB transfers. No licensed
  mapping tables or terminology inventories were redistributed.
* **Oracle and boundaries:** independent expected literals in the workbook
  read-back test are authored fictional regression expectations, not an
  independent clinician's assessment. No claims of accuracy, external
  software execution, or production transfer qualification follow.
