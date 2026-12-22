# Persona task views

These five **perspectives**, not authorization roles, use the same current study/version and draft evidence. They do not replace authentication, change access, adjudicate a rule, create a label or issue an approval.

| Perspective | Question and evidence shown |
|---|---|
| Clinical Data Manager | Which form/field, scheduled/log occurrence and edit check need attention? Inspect eCRF, Collation and interval facts. |
| Clinical & Medical Experts | Which assessment is linked to this visit, condition and population? Read exact protocol-obligation evidence; an unspecified population is labelled unknown, not inferred. |
| Central Monitor | Which transfer, DMP item and report are linked, or missing evidence? No participant events or safety signals are inferred from planned metadata. |
| Statistician | Which collection column, target, where-condition, origin and method support this draft mapping? An absent qualifier remains null. |
| Trial Leads | Where are the unresolved rows or amendment changes across eight families? No comparison means change count is null, not zero. An impact card's first eight unique citations are exemplars; its citation count reports the full total. |

`persona_desk(catalog,study,version,persona,focus="all",encounter_id=None,comparison_version=None,offset=0,limit=30,expected_view_sha256=None)` returns a read-only page, max 100 rows. `focus="attention"` picks incomplete or ambiguous draft rows. In a medical view it also flags a conditional obligation or unspecified population **as a review prompt, not a proven defect**. The optional encounter filter selects rows touching the encounter by obligation ID; it does not narrow the meaning of a multi-visit aggregate. Trial Leads is study-wide and rejects per-encounter filtering.

The server computes a configuration digest over the allowlisted persona, families and filters. A separate view digest binds the chosen source/version, projected records and that configuration; subsequent pages can refuse a stale token. It is a consistency check, not an authorization token or signature. No arbitrary queries or remote document access. The caller must first enforce underlying study access. These are design-review views, not patient monitoring, statistical analyses or clinical advice.

No prior edition is opened by default. The trial-lead comparison is an explicit opt-in; a hosted caller must authorize both versions before passing a comparison version, never merely hide the earlier edition after loading it.
