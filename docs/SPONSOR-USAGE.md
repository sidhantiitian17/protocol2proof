# From released mapping to an occurrence-scoped draft
Use locally, with separately operator-pinned records and explicit permission to use the source. Never put sponsor documents in Git. The existing import contract uses P2P_CROSSWALK_PACKAGE and P2P_CROSSWALK_REGISTRY; never accept registry authority supplied by the person submitting a package. Integrity pins do not establish authorship.

1. GET /api/sponsor-usage-template?study=lantern&version=1 (replace study/version). For each intended mapping, match its exact obligation ID and copy its usage object into the **released mapping_spec record**, not a browser request. Fill scheduled and log with explicit booleans from the sponsor's usage specification. Both true means hybrid; log-only never asserts a scheduled collection. The encounter in anchor labels the underlying protocol evidence, not an inferred visit mark. Both false, unknown, and new restrictions are unsupported. Keep the full condition object and design/timeline/instance anchors. Do not infer these booleans from a reusable dictionary form, proposed synonym, or unanswered template.
2. Pin the source bytes, revision and authority separately using the operator's release process. Configure and reload the local catalogue. GET /api/crosswalk. Inspect the checked metadata, source references, obligation revision and standards pins before reviewing.
3. For each supported decision, POST /api/crosswalk-review with the exact build_id, review_key, reviewer, reason and attest:true. Require independent review outside the app for clinical claims. A local attestation is unauthenticated.
4. GET /api/sponsor-draft?study=lantern&version=1&build_id=… . This projection is intentionally separate from approved exports. An empty result can mean that no reviewed usages are available. Only evidence-checked, locally attested usages appear. Missing usage on older records is never guessed. A stale build request refuses; a replacement package requires fresh review. Table rows contain the source pointers, authority manifest, target, usage axes, and resolved channel-specific form/item or registered vendor assay. EDC and vendor are distinct; they are never inferred from each other.

Synthetic tests exercise both channels. These are not two validated sponsor mappings, independently authenticated decisions, independent clinical reference labels, or externally approved SDTM metadata.

Collection-only exception: an explicitly documented no-map EDC decision with valid occurrence usage may be locally attested. Its draft contains only the form/item, condition, usage and no-map rationale; target is null. It is not an SDTM mapping. A no-map decision without usage cannot be attested via this route.

## Source-bound, multi-link local reviewed drafts

A released mapping record must carry `protocol_canonical_sha256`, the SHA-256 of the
complete source protocol JSON encoded as UTF-8 with sorted keys, compact separators,
and unescaped Unicode. This is supplied by the independently pinned mapping-spec
document, not inferred as a release decision by the matcher. A changed protocol or
old record missing the pin needs re-review, even with unchanged normalized rows.

For multiple fields at one occurrence, each mapping source record repeats the same
`link_set` object: `id` and a complete `members` list of
`{mapping_id,component_id,acquisition_id,target}`. `acquisition_id` is the exact field
OID or registered vendor code; a documented no-map has a null target. An explicit
`mode:"mixed_channels"` permits paired EDC/vendor links only on a declared dual-route
obligation. Distinct links must agree on source occurrence and use axes within each
channel. Each member must separately pass source/release/standard/terminology checks;
alternatives are not treated as additive fields. No partially verified or partially
reviewed set is materialized. Additive sets stay out of the legacy single-target
artifact generator.

Optional `usage.occurrence_scope={source_sha256,equals:{...}}` checks the server's
source-derived occurrence graph. A source-named epoch needs an exact sponsor
predicate; an unresolved explicit restriction refuses the record. An evidenced
condition ID identifies a protocol predicate, not patient eligibility. A design
population, arm, or cohort existing elsewhere does not authorize assignment.

`GET /api/sponsor-draft.xlsx?study=…&version=…&build_id=…` exports actual eCRF,
CDASH, Collation, DTA and SDTM worksheets with source/review references, plus
status and source-manifest sheets. Collation groups multiple field reviews for
one form on one obligation; it does **not** assert whether all occurrences across
activities represent independent forms. Review here is an unauthenticated local
attestation only. A synthetic example is not sponsor approval, evidence of accuracy,
an independent expert label, or evidence for any participant study.
