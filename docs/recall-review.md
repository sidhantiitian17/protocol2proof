# Source-based form and schedule recall experiment

This is an opt-in, offline review experiment, **not a sponsor export or clinical approval**.
Independent clinical expert review is still pending. The default strict compiler, review matrix
and export paths are unchanged. Never use the new proposals to write patient data.

## Run without reference labels

With a participant-permitted kit ZIP on the local machine:

    python -m protocol2proof.recall_dev "$KIT" --predict "$STUDY" --version "$VERSION"

Stdout in this mode contains **private** study rows and cited source coordinates; keep it local.
Only the named USDM protocol and the participant eCRF catalogue are opened. No sample,
organiser-only workbook, external service or sponsor crosswalk is required.
A missing, duplicated or differently scoped source is rejected, not substituted.

The existing source review selector is retained. The experimental route independently scores
eligible form titles, exact synonyms/aliases, keywords and compatible questions. Explicit
bundles can map one activity to multiple independently named forms; nothing builds a reusable
bundle from the target reference or guesses official identifiers. Whole catalogue matches,
domain/route compatibility and protocol witnesses matter; generic lexical collisions are not
evidence. Log capability creates a **review hypothesis**, never validated study applicability.
Where no supported catalogue link is found, the alternative may propose a study/version-local
New form linked to its source activity. A failed library lookup is **not proof** that a new form
is needed. Indeterminate New-form LOGS stays Pending. Event, condition, patient scope and
unresolved graph restrictions remain visible or abstain. Provenance is resolved against the
original study/design/timeline/instance/encounter. This describes a form's possible presence
in a visit folder, not a rule applicable to every participant at that visit.

## Reproduce the evaluation

Prerequisite: a local, explicitly authorised pair of participant Collation samples. This
repository does not distribute either workbook, reference rows, OIDs, suggested links,
private corpus names, denominators, or a trained clinical rulebook. Write a private
configuration specifying **two different studies** and the SHA-256 of each exact reference
workbook. Register its own hash and each reference denominator before inference:

    {
      "studies": [
        {"study":"SYN-101","version":"1.0","positive_cells":10,"reference_sha256":"<64 lowercase hex>"},
        {"study":"SYN-202","version":"1.0","positive_cells":12,"reference_sha256":"<64 lowercase hex>"}
      ],
      "oracle_log_only":[]
    }

These are fictitious examples. The optional values inside the required log-only list belong
solely to the oracle demonstration. They are never the test predictor's built-in policy.
Only the exact participant sample path for each approved study is opened; no workbook glob.

    python -m protocol2proof.recall_dev "$KIT" --cohort "$PRIVATE_CONFIG" --cohort-sha256 "$REGISTERED_SHA"

The output is aggregate per-study JSON. Each fold freezes and hashes the predictions before
opening that fold's target reference for scoring. Training can use the *other* study's links
for the same complete source activity name or its documented log-only pattern, never the
target's New identifiers, schedule marks or selection. A development plan already informed
by both samples makes even this leave-one-study-out evaluation **retrospective**, not a
prospective blind test. Source-only results use no training-study links. Clinical review
and a new unseen, independently labelled study remain necessary.

* **Schedule oracle:** assumes reference activity-to-form links and folder-to-encounter lookup.
  A perfect scheduled recall can still have spurious scheduled ticks. Report TP/FP/FN before
  and after applying the diagnostic log policy. This is not predictive recall or a general
  ceiling on clinical accuracy.
* **Exact OID:** all reference positives, with locally minted IDs unable to impersonate
  an official OID. **Strict-library** restricts both numerator scope and denominator to catalogue
  forms and is not the unchanged production compiler's strict recall.
* **Activity aligned:** library forms require exact OID. A New form requires a unique, compatible
  activity-set identity on both sides, within one study/version. Ambiguous ties cannot earn
  matches by comparing visit patterns. Wrong/unpaired emitted coordinates are FP. Empty output
  never earns credit. An activity alignment is a proxy for form identity, not proof of
  equivalence of the clinical design. The separate **domain-confirmed** companion requires a
  non-placeholder independently supplied domain on both New forms: a missing reference domain
  does not earn that extra claim. Report scheduled/LOGS and library/New breakdowns. Pending
  coordinates are never TP; positives not called remain FN.
* **Linkage:** correct activity–library-form edges, forms reached by at least one correct edge,
  exactly-correct single-choice activities and complete bundles have different denominators.
  A form-row coverage number is not top-1 accuracy; four guesses are not one correct top-1.
* **Decision:** do not replace the production selector unless each preregistered study
  clears both its precision and recall gates. There is no post-hoc relabeling of unmatched
  proposals or changes to the denominator. Public-sample agreement is not expert sign-off.

### Credits
The benchmark reconstruction design, the two diagnostic scripts and the S1–S7 improvement
plan were supplied by Prashast. The participant protocol, Collation examples and eCRF
catalogue are competition-provided NEST materials. They remain local and are not republished.
