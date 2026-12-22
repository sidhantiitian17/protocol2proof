# Reviewable study drafts

The workspace turns a protocol and a library into a filled draft that a person reviews. Start it with invented studies, or with your own kit:

```sh
python -m protocol2proof                       # two invented studies, nothing to set up
python -m protocol2proof --kit /path/to/kit.zip
```

The first study opens by itself. **Overview** shows progress and the next step as one button. **Review**, **Outputs**, **Changes**, **Lineage** and **Ask** hold the rest. **Show for** narrows the page to one role: Clinical Data Manager, Clinical and Medical Experts, Central Monitor, Statistician or Trial Lead. Each role's outputs and review items are set in `draft_rules.json`. The older evidence desk and strict compiler are at `/evidence`.

1. Every protocol activity gets a suggestion: **Reused**, **New**, or nothing when there is no decisive evidence. Each shows its evidence, source and score. A score states what it measures; matches on activity type alone have none.
2. A reviewer approves, changes or rejects it. Strong matches can be approved together. Type-only matches and New forms need their own decision. Changing or rejecting needs a reason.
3. Outputs are rebuilt from the library's declared links: forms, fields, codelists, Collation, CDASH, edit checks, DMP items, reports and SDTM metadata, in the library's column order.

| Download | Contains |
|---|---|
| Draft | Suggested and approved mappings, labelled in **Review State** |
| Reviewed | Approved mappings only. Refused while any mapping is open or stale, or a New form's log setting is undecided |

**New forms** take their fields from the protocol concept and bring what a form needs:
- **Variables.** Each field gets a proposed CDASH and SDTM variable from its wording, type and domain, with the reason. Results in a Findings domain go to `--ORRES` and still need a test code. A field with no standard home is proposed as a supplemental qualifier. Approving the form approves its proposals, and any of them can be replaced.
- **Checks and metadata.** Dates must not be in the future, and limits printed in a question become range checks. SDTM variables the library does not describe get a row, and so does each test.
- **Library candidate.** *Yes* when another study in the kit needs a similar form, *Consider* for published scales and tests, otherwise *No*.

The `N…` form name is provisional.

## Study-level items
These sit at the end of the same list and are decided the same way.

| Item | What it drafts | What stays open |
|---|---|---|
| Vendor transfer, one per external data source | Tests, visits, file rules, variables, checks against EDC and unit conversions from the library's transfer template, with a one-row plain-language summary | Vendor name, visit codes, dates, and any test the library has no code for |
| Visit window checks | One check for each visit with a fixed day, plus test cases for the target day, both limits, one day outside each limit, and no date | Windows for repeats of a recurring visit |
| SDTM trial design | TA, TE, TV, TI and TS, from what the protocol file states | Element durations, short forms of criteria over 200 characters, terminology confirmation, study start date and SDTM versions |
| Endpoints and critical data | Each endpoint linked to its activities, visits and forms, and a critical-to-quality item for each form behind a primary endpoint | Role and review frequency |

A protocol test is **Reused** when test, specimen and unit agree with the template, **Reused with modification** when the code or unit differs, and **New** when no library code exists. A unit conversion for a test does not register it. An external source that fits no template is listed as an open item.

Days are counted without a Day 0 unless the protocol schedules one. Library checks also get test cases when their wording fixes the outcome: ranges, future dates, date order, required-if, must-be-blank, a linked record, one value above another, repeated records, and show-only-when rules. Wording with an exception or a second rule is left to a person and counted.

## Open a protocol file
Choose a USDM v4 JSON file with **Open protocol**. It is drafted against the participant library already loaded, and appears in the study and version lists. A file is refused, with the reason, when it is not one study version, when its schedule uses IDs it does not define, or when that study version is already open. Files stay in memory (32 MB each, eight at most) and are gone when the server stops. Decisions about them stay in `P2P_REVIEW_DB` if it is set.

## Ask about this study
Type a question to search this study's protocol facts, schedule, decisions, output rows and open items. With no model connected, the closest passages are shown.

To get written answers, connect any service with an OpenAI-style chat endpoint, hosted or on this device:

```sh
export P2P_LLM_URL='https://your-provider.example/v1'   # http is accepted for localhost only
export P2P_LLM_MODEL='model-name'
export P2P_LLM_KEY='...'                                 # leave out if the service needs none
export P2P_LLM_TIMEOUT='300'                             # seconds; 90 when unset, more for a model on this device
```

The question and up to 14 matching passages are sent to that service. Check that you may share the protocol with it. The page names the model and host before you ask.

Each sentence must cite passages it was given, and each number in it must appear in them. When the question names a number, such as Week 26, at least one cited passage must have one of its numbers. A bare yes or no is not shown. Sentences that fail are removed and counted. If none pass, or the model fails, the passages are shown instead. Answers never change a decision or an output.

## Values a person supplies
**Values to supply** lists every cell the protocol and library leave open, grouped by vendor transfer, new form and data management plan: vendor names, versions, dates, visit and test codes, variables for new forms, study limits, and short forms of long criteria. A saved value fills its cell in every output, and the workbook's *Supplied_Values* sheet shows who entered it.

- A new form with no protocol fields can be designed here, one field per line.
- An edit check whose wording does not fix an outcome can be given test cases. Each set needs one case that raises the query and one that does not.
- A value carries over to another version while its row is unchanged. If the row changed, the cell stays open until someone confirms it.
- Blank a value to reopen it. The log keeps every entry.

Open values do not block the reviewed download. The workbook states how many are left.

## Automatic checks
The draft is checked every time it is built. Each rule is marked *Fix*, *Look at* or *Pass*, with examples: repeated IDs, missing codelists, forms with no visit, checks with no form or one-sided test cases, endpoints with no form, trial arms with undefined elements, text over SDTM limits, and vendor visits or codes that do not match. The *Automatic_Checks* sheet holds the full list. They do not block the reviewed download.

These are this project's own rules. To run the published CDISC CORE rules, download the trial design datasets (Dataset-JSON 1.1) from the same panel. Then clone the [engine](https://github.com/cdisc-org/cdisc-rules-engine), install it in its own Python 3.12 environment, and run:

```sh
python -m protocol2proof.core_check trial-design.zip --engine /path/to/cdisc-rules-engine --python /path/to/engine-env/bin/python
```

The summary separates findings, objections to the `TSVAL1` and `TSVAL2` columns that hold summary text over 200 characters, rules that need subject data or Define-XML, and rules that could not run. A rule that could not run is not a pass.

## Try a change
A what-if version applies a change that is not in the protocol, then drafts the whole study again. You can change a visit's day or window, move an endpoint to another visit, add or remove an activity at a visit, or change the planned number of participants. Changes can be combined by starting from another what-if.

The new version is named after its base, such as `1.0-W1`, and opens in every view: changes, teams, review, lineage and download. Its decisions never count for a real version, and its workbook says it is not a protocol version. Moving an endpoint also moves the activities that measure it, and rewrites its old timepoint where the text names it. What-if versions stay in memory, six at most.

## Lineage
Any protocol element or output can be the starting point. The map shows what it comes from and what follows from it, grouped by kind. The *Lineage_Records* sheet has one row for each artifact: protocol source, protocol section, library origin, and whether it is unchanged, added or modified since the version before.

## Compare two studies
Forms, edit checks, review items, reports, vendor transfers, vendor tests and SDTM datasets are listed as shared or in one study only. Shared means the same library item, not the same clinical use.

## What a change touches
**Changes since the previous version** classifies every protocol element as added, removed, modified or unchanged. It also lists the draft outputs that gain, lose or change rows, the team behind each output, and the decisions to look at again. Items are matched by what they say, then by ID, so a reordered or renumbered file shows no change. It reads visits, activities, eligibility, endpoints, objectives, study design, conditions and protocol text.

**What depends on…** takes one visit, endpoint or activity and lists the output rows that follow from it. For a visit these are the schedule, visit check, trial visit and vendor visit, not the fields of every form used there.

Both describe the draft, including suggestions nobody has approved. Team names are set in `draft_rules.json`.

**Amendments.** An approval depends on the activity, concepts, visits, conditions, eligibility criteria (for the eligibility form), suggestion and library form. If one changes in the next version, only that approval is marked *Review again*, with the reason. Study-level items name the part that changed, such as visits, tests or endpoints. Renumbered source IDs do not count as a change.

**Settings.** `protocol2proof/draft_rules.json` describes the forms the matcher needs by domain and name, and which data source wording belongs to which transfer template. Set `P2P_DRAFT_RULES` to use another file. If a description matches no form, or more than one, the draft is refused.

Decisions are stored in `P2P_REVIEW_DB`, or in memory when it is unset. The table refuses updates and deletes. Reviewer names are typed, not authenticated.

## Limits
- A change list shows where to look. It does not judge clinical importance.
- A small model on a laptop often gives no usable answer, and the passages are shown instead. A cited answer can still misread its source. Open the passage before relying on it.
- An approval is a draft review, not clinical, sponsor or regulatory approval.
- The strict compiler, its workbook and the authenticated shared workspace are unchanged and separate.
- "Reused with modification" is suggested for vendor tests, not for forms.
- Proposed variables follow wording rules. A data standards specialist should confirm them.
- DMP items are chosen by domain and form, so the list is broad.
- Supplied values are checked for format, not for clinical or vendor correctness.
- Test cases are a specification. They have not been run in an EDC system.
- KRI and QTL limits are the library's defaults, not study-specific limits.
- CORE covers the five trial design datasets only. It does not show that a study is ready to submit.
