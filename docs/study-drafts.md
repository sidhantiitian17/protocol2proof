# Reviewable study drafts

The first section of the local workbench turns a participant kit into a filled draft that a person reviews. It needs `P2P_LOCAL_KIT`; the bundled examples have no participant library, so the section says so and stays closed.

1. Every protocol activity gets a suggestion: **Reused**, **New**, or nothing when there is no decisive evidence. Each shows its evidence, source and score. A score states what it measures; matches on activity type alone have none.
2. A reviewer approves, changes or rejects it. Only a single existing library form with exact BC coverage is eligible for batch selection in this local rehearsal. Name and citation nominations, type-only matches and new forms each need a separate decision. Changing or rejecting needs a reason.
3. Outputs are rebuilt from the library's declared links: forms, fields, codelists, Collation, CDASH, edit checks, DMP items, reports and SDTM metadata, in the library's column order.

| Download | Contains |
|---|---|
| Draft | Suggested and approved mappings, labelled in **Review State** |
| Reviewed | Approved mappings only. Refused while any mapping is open or stale, or a New form's log setting is undecided |

**New forms** take their fields from the protocol concept. CDASH and SDTM variables are marked `PENDING`; they are never guessed. The `N…` form name is provisional.

**Amendments.** A local decision is for one study and one exact version. The newest decision for that key wins; changing versions never restores or transfers it. For numerically ordered versions, the queue distinguishes relevant input changes from rows eligible for reconfirmation. Both need a new decision. Reopening an older version does not import a newer decision. Even within a version, changes to the selected alternative form, field, linked terminology or report can invalidate a decision; stale browser tabs must reload before writing. The comparison is evidence for local review, not proof of clinical applicability.

**Visit scope and identifiers.** Inspect the Occurrences sheet for instance-specific conditions and population, timing and encounter evidence before interpreting a form-by-visit cell. Conditional and mixed cases are not unconditional attendance. Provisional New identities use the complete study/design/activity key and concept/property identity, not a terminal ID suffix or property order. They are not sponsor-assigned OIDs.

**Export receipt.** The workbook Content SHA-256 binds the visible worksheet values, their order, scope, version, lineage, decision history and open items. It is deterministic for those values, not a signature or a hash of the ZIP bytes. Recompute on an unmodified workbook with `draft_content_digest(load_workbook(path, data_only=False))`.

| Item | What it drafts | What stays open |
|---|---|---|
| Vendor transfer, one per external data source | Tests, visits, file rules, variables, checks against EDC and unit conversions from the library's transfer template, with a one-row plain-language summary | Vendor name, visit codes, dates, and any test the library has no code for |
| Visit window checks | One check for each visit with a fixed day, plus test cases for the target day, both limits, one day outside each limit, and no date | Windows for repeats of a recurring visit |
| SDTM trial design | TA, TE, TV, TI and TS, from what the protocol file states | Element durations, short forms of criteria over 200 characters, terminology confirmation |
| Endpoints and critical data | Each endpoint linked to its activities, visits and forms, and a critical-to-quality item for each form behind a primary endpoint | Role and review frequency |

A protocol test is **Reused** only for one template-specific matching test name, registered vendor code, specimen and case-sensitive unit. An incompatible or missing registration remains pending; a missing test code does not expand the template. Mixed routes do not assign all linked tests to every vendor. A unit conversion for a test does not register it. An external source that fits no template is listed as an open item.

Days are counted without a Day 0 unless the protocol schedules one. Library checks also get test cases when their wording fixes the outcome: a numeric range, a future date, or an end before a start. The rest are counted as needing a person.

## Open a protocol file
Choose a USDM v4 JSON, Word (`.docx`) or PDF file under **Open protocol**. It is drafted against the participant library already loaded, and appears in the study and version lists. A file is refused, with the reason, when it is not one study version, when its schedule uses IDs it does not define, or when that study version is already open. Files stay in memory (32 MB each, eight at most) and are gone when the server stops. Decisions about them stay in `P2P_REVIEW_DB` if it is set.

### Word and PDF protocols
Use the JSON file when there is one. It says more. A Word or PDF file must follow the ICH M11 template, because only named tables, numbered headings and numbered criteria are read. Nothing is inferred from prose.

| Read from the document | Where |
|---|---|
| Study, version, titles, sponsor, phase | Title page table |
| Design, planned participants, age, condition | Overall design table (1.1) |
| Arms, epochs and elements | Trial schema table (1.2) |
| Visits, windows, activities, every schedule mark, lettered notes | Schedule of activities (1.3), in one or more parts |
| Criteria | `IN-01`, `EX-01` and so on, in 5.2 and 5.3 |
| Objectives and endpoints | Section 3 and the endpoint table in 12.4 |
| Tests with specimen, unit and fasting | Laboratory table (12.1) |
| Visit, activity and concept identifiers | Tables in 12.4. If a Word file has none, they are numbered in schedule order. A PDF without them is refused |

**Checks.** The schedule must agree with the visit and activity tables, and the arms with the stated number of arms. The file is refused when they disagree, when a schedule cell holds more than a mark, or when it has tracked changes.

**What a document leaves open.** M11 has no place for the fields and codes of a concept, the SDTM domain, the endpoint-to-activity links, or, outside central laboratory sections, whether data come from a site or a vendor. So more activities have no suggested form, some vendor transfers are missing, and endpoint critical-data items are not drafted. The reading report lists this for each file. It also appears in the review list as **Protocol read from Word** or **Protocol read from PDF**. A person must compare it with the document and approve it before a reviewed export; rejecting it blocks the export.

A PDF needs selectable text and ruled tables. Scanned files are refused. Parsing runs in a separate process with time and memory limits.

## What a change touches
**Changes since the previous version** lists the protocol differences, the draft outputs that gain, lose or change rows, the team behind each output, and the decisions to look at again. Facts match on unique source IDs within their entity type, not on similar wording. Reordering alone is not a change; replacing an ID without a verified crosswalk can appear as a removal and addition. It reads visits, activities, eligibility, endpoints, objectives, study design, conditions and protocol text.

**What depends on…** takes one visit, endpoint or activity and lists the output rows that follow from it. For a visit these are the schedule, visit check, trial visit and vendor visit, not the fields of every form used there.

Both describe the draft, including suggestions nobody has approved. Team names are set in `draft_rules.json`.

**Amendment triage.** The impact view identifies changed source dependencies such as visits, tests or endpoints. An unchanged suggestion is eligible for manual reconfirmation only; no prior approval authorizes the new version. Renumbering source IDs without an authoritative alias may require further review.

**Settings.** `protocol2proof/draft_rules.json` describes the forms the matcher needs by domain and name, and which data source wording belongs to which transfer template. Set `P2P_DRAFT_RULES` to use another file. If a description matches no form, or more than one, the draft is refused.

Decisions are stored in `P2P_REVIEW_DB`, or in memory when it is unset. The table refuses updates and deletes. Reviewer names are typed, not authenticated. An administrator name entered here conveys no authority. JSON decisions and exported workbooks identify this as a local rehearsal. Use a separately configured authenticated shared workspace for actor-attributed review; decisions and workbooks from this screen cannot be imported as shared approvals.

## Score a draft against a person's list
The supplied sample lists were used while building the tool, so a score on them is development data. For a score that means more, a person who has not seen the draft makes the list for another study:

```sh
python -m protocol2proof.collation_score blank --protocol PROTOCOL --kit KIT.zip --out BLANK.xlsx
python -m protocol2proof.collation_score score --reference FILLED.xlsx --draft DRAFT.xlsx --details DETAILS.json
```

The blank list holds the visits, activities and library forms, and no suggestion. The score counts form-and-visit cells: expected, found, missed, left open and extra. A library form matches by its ID and a new form by a shared protocol activity. The result says "independent" only when the person states on the Statement sheet that they had not seen the draft and that the study was not used to build the tool. The statement is recorded, not verified. The tool changes neither file and adjusts nothing. It scores form placement only.

## Limits
- A Word or PDF protocol gives a thinner draft than the JSON file of the same version. Agreement was checked on the participant kit, whose documents share one template; another sponsor's layout may be refused.
- A change list shows where to look. It does not judge clinical importance.
- An approval is a draft review, not clinical, sponsor or regulatory approval.
- The strict compiler, its workbook and the authenticated shared workspace are unchanged and separate.
- "Reused with modification" is not suggested automatically.
- DMP and report rows are review candidates. All source-declared required domains and cross-forms must be represented; an eligible filter is not proof a study needs a rule. A missing, duplicate or undeclared field target stays pending and is named in Open_Items. Such an issue does not block downloading an explicitly local mapping rehearsal, and no dataset or SUPP variable is invented.
- Transfer, trial-design, executable visit-window examples and endpoint critical-data outputs are local drafts, not validated sponsor deliverables. Independent clinical review, vendor agreement, regulator conformance, study-specific KRI/QTL limits and validated rule execution remain outstanding. No provider or external API receives an uploaded protocol.

## Review values, checks, and source search
The local desk accepts manual vendor values, new fields, and test-case specifications. A saved entry belongs to its exact version and source obligation. It is not approval of a clinical mapping. To include entries in the **locally reviewed** workbook, review the current value snapshot with a name and reason, separately from approving its underlying forms, design or transfer. A later edit invalidates that snapshot. Reviewer names are self-declared; neither reviewed workbook nor supplied figures are sponsor or expert signoff.

### Fill in the open values with Excel
**Download worksheet** gives an Excel file of every open value in this version, for people who do not use the screen: a vendor, a data standards expert, a test designer.

| Sheet | For | Filled in |
|---|---|---|
| Variables | Data standards expert | CDASH variable, SDTM domain and variable for each new-form field. Library fields with the same or similar question, in the domain the protocol names, are quoted for comparison. They are not filled in |
| Vendor and study values | Vendor, data manager | Vendor name, test and visit codes, dates, limits, roles, short criterion texts |
| New form fields | Form designer | Questions, types and choices for a form the protocol does not describe |
| Test cases | Test designer | A case for each outcome of a check whose wording does not fix one |

Fill in the yellow cells, add a name on the README sheet, then use **Check worksheet**. It shows how many answers are new and which rows are left out, and why. Nothing is stored until **Save**. A blank cell means "not answered" and never erases an answer. A row is left out when the protocol or library behind it has changed. Loaded values follow the same rules as typed ones: the snapshot still needs its separate review, and an SDTM pair must match one library row.

Automatic checks are project-authored consistency checks. Their test cases specify intended examples; they are not executed in an EDC. The reviewed trial-design Dataset-JSON export requires current version-specific design approval. An explicitly requested draft export is a candidate, not a validated submission. The optional CORE wrapper accounts for passed, failed and incomplete outcomes; simulated reports verify the wrapper only. Actual engine conformance has not been independently established here.

**Ask about this study** searches local evidence, including uncertainty and conditional visits. Results are source excerpts, not generated medical interpretations. No provider is contacted, no API key is needed and environment variables cannot enable transmission. Hosted-model support is intentionally unavailable pending separate study/destination authorization.

## Explore planning scenarios and source links (local desk)
Under **Explore a planning scenario**, choose one change to the selected source protocol. A preview recompiles the before/after drafts with **zero saved mappings, approvals or supplied values**. The response shows row-count changes and a preview hash bound to the source, rule and library inputs and the reported impact. It is not a registered study version, workbook, decision token, or editable patient record. Refreshing or restarting cannot promote it. The tool refuses ambiguous schedule occurrences, event visits, shared timing dependencies and endpoint moves without the necessary measures already present at the new visit. A new enrollment total is a planning input, not power or safety validation.

**Trace an activity** follows explicit source IDs in the chosen version and scope. Form membership alone does not prove an activity collected each field. A matching metadata row is not sponsor validation. The workbook includes bounded `Lineage_Records` and `Lineage_Coverage`; inspect truncation, unresolved sources and the individually listed artifact families with no traced origin. Coverage counts are not global per-row completeness. No blanket “whole-study” source or visit row-position pairing is used.

**Compare identifiers** compares separately selected local source drafts, not reviewer choices. Shared library identifiers are descriptive overlap, not equivalent clinical meaning. New forms with the same name in two studies remain distinct. Missing/duplicate keys and unconfirmed specimen, unit or route are unresolved. Amendment labels distinguish removed attributes, added entries and unchanged facts; no approval moves to a new version.

**New fields.** A declared domain can be shown as a design hint. An activity label, datatype, question, or approved form does not establish a CDASH/SDTM variable, test code or clinical edit rule. An exact individually supplied domain/variable pair must match a unique catalogue row and be included in the separately reviewed snapshot before it appears as a local New-field target. Unverified CDASH names remain in draft or audit only, not reviewed target columns. Trial and report outputs remain candidates. Expert review, sponsor mapping authority and external conformance remain pending.
