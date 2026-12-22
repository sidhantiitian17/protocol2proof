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

**Settings.** `protocol2proof/draft_rules.json` describes the forms the matcher needs by domain and name. Set `P2P_DRAFT_RULES` to use another file. If a description matches no form, or more than one, the draft is refused.

Decisions are stored in `P2P_REVIEW_DB`, or in memory when it is unset. The table refuses updates and deletes. Reviewer names are typed, not authenticated. An administrator name entered here conveys no authority. JSON decisions and exported workbooks identify this as a local rehearsal. Use a separately configured authenticated shared workspace for actor-attributed review; decisions and workbooks from this screen cannot be imported as shared approvals.

## Limits
- An approval is a draft review, not clinical, sponsor or regulatory approval.
- The strict compiler, its workbook and the authenticated shared workspace are unchanged and separate.
- "Reused with modification" is not suggested automatically.
- DMP and report rows are review candidates. All source-declared required domains and cross-forms must be represented; an eligible filter is not proof a study needs a rule. A missing, duplicate or undeclared field target stays pending and is named in Open_Items. Such an issue does not block downloading an explicitly local mapping rehearsal, and no dataset or SUPP variable is invented.
- Not covered here: DTA, SDTM trial design, study-specific edit checks with test cases, and KRI or QTL limits.
