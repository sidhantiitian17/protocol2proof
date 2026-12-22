# Reviewable study drafts

The first section of the local workbench turns a participant kit into a filled draft that a person reviews. It needs `P2P_LOCAL_KIT`; the bundled examples have no participant library, so the section says so and stays closed.

1. Every protocol activity gets a suggestion: **Reused**, **New**, or nothing when there is no decisive evidence. Each shows its evidence, source and score. A score states what it measures; matches on activity type alone have none.
2. A reviewer approves, changes or rejects it. Strong matches can be approved together. Type-only matches and New forms need their own decision. Changing or rejecting needs a reason.
3. Outputs are rebuilt from the library's declared links: forms, fields, codelists, Collation, CDASH, edit checks, DMP items, reports and SDTM metadata, in the library's column order.

| Download | Contains |
|---|---|
| Draft | Suggested and approved mappings, labelled in **Review State** |
| Reviewed | Approved mappings only. Refused while any mapping is open or stale, or a New form's log setting is undecided |

**New forms** take their fields from the protocol concept. CDASH and SDTM variables are marked `PENDING`; they are never guessed. The `N…` form name is provisional.

**Amendments.** An approval depends on the activity, concepts, visits, conditions, eligibility criteria (for the eligibility form), suggestion and library form. If one changes in the next version, only that approval is marked *Review again*, with the reason. Renumbered source IDs do not count as a change.

**Settings.** `protocol2proof/draft_rules.json` describes the forms the matcher needs by domain and name. Set `P2P_DRAFT_RULES` to use another file. If a description matches no form, or more than one, the draft is refused.

Decisions are stored in `P2P_REVIEW_DB`, or in memory when it is unset. The table refuses updates and deletes. Reviewer names are typed, not authenticated.

## Limits
- An approval is a draft review, not clinical, sponsor or regulatory approval.
- The strict compiler, its workbook and the authenticated shared workspace are unchanged and separate.
- "Reused with modification" is not suggested automatically.
- DMP items are chosen by domain and form, so the list is broad.
- Not covered here: DTA, SDTM trial design, study-specific edit checks with test cases, and KRI or QTL limits.
