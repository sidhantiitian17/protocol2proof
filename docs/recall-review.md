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

## Second recall plan: three separate claims

Prashast supplied a second diagnostic script and field-coverage design. Replaying an
author's research algorithm on the same two development examples measures that algorithm,
not the production compiler, not independently confirmed SDTM correctness, and not a blind
clinical evaluation. The author had seen both examples; the added guards were developed
after inspecting earlier errors. Run independent prediction first, freeze the bytes, then
apply the study-local one-to-one scorer; do not infer accuracy from generated row count.

The following non-default profiles deliberately do **not** run imported scripts:

* `--matcher-v2` uses typed property-to-field evidence, collection-only lab hypotheses
  and version-qualified lesion families. A candidate may be Pending when catalogue evidence
  does not authorize the relevant route or patient scope. A lab collection form is not an
  assignment of the vendor result to an EDC data field. Where a concept declares its domain,
  treat that as **protocol-declared**, never independent reference-domain or expert confirmation.
* `--research-nominations` is a separate research ranker. Catalogue-weighted text and
  property/question coverage identify alternative forms; ambiguity or unsupported scope may
  abstain. Its output is unreviewed, not a substitute for a reviewed sponsor mapping.
  The raw supplied script may score differently. This implementation does not install or run
  user-supplied code, learn from the target reference, import organizer-only workbooks,
  or change the production export path. Do not report a research-profile score as a guarded score.

Add either flag to the source-only prediction command or to the two-study aggregate evaluator
above (never both). `--without field_coverage`, `--without lab_route` and `--without lesion_bundle`
are repeatable, explicitly labeled component ablations. Retain the registered full denominator,
false positives and Pending counts even when they make an ablation look worse.

### Blind review before adoption

`python -m protocol2proof.activity_packet build "$KIT" --baseline "$STUDY@$VERSION" --output-dir "$NEW_DIR"`
creates a private, source-only packet, blank response and manifest. Repeat baseline options
for additional studies; use a separate `--amendment STUDY@VERSION` for a new version. Supply
the tool's required `--prior-exposure` description. Freeze these before scoring. Two independent
qualified reviewers complete their own blank copies without seeing model predictions. Report
unresolved disagreements and previously exposed examples; a blank response, signature field
or model-generated label is not expert validation. Never publish participant data with the code.


An optional research-only log policy uses a **separate** source-cited private JSON file
with `profile: "research-review-policy/1"` and a `log_only` mapping from catalogue OID to
its policy citation. Pass `--research-policy FILE --research-policy-sha256 PIN` explicitly.
By default the map is empty. This is an operator hypothesis for that study, not an input
automatically copied from the evaluator or a fact proved by a catalogue's IsLog flag.

### Frozen diagnostic compatibility: standalone source prediction

This is a separate, permissive nomination profile ported from Prashast's supplied matcher,
not the guarded selector, real clinical validation or a source of approved sponsor mappings.
It uses a private, byte-pinned catalogue routing recipe; it does **not** execute the supplied
Python script. The private recipe must identify a laboratory sample/specimen collection
catalogue form (not the result instrument), an exposure form, log-only overrides with cited
justifications, and a citation for the binding. Example shape (replace placeholders):

```json
{"schema":"diagnostic-recipe/1","collection_form":"<collection OID>","exposure_form":"<exposure OID>","log_only":{"<form OID>":"<policy citation>"},"citation":"<routing configuration citation>"}
```

```sh
python -m protocol2proof.nomination_compat "$KIT" --predict "$STUDY" --version "$VERSION" --recipe "$RECIPE" --recipe-sha256 "$RECIPE_SHA" --profile v1
python -m protocol2proof.nomination_compat "$KIT" --cohort "$COHORT" --cohort-sha256 "$COHORT_SHA" --recipe "$RECIPE" --recipe-sha256 "$RECIPE_SHA" --profile v2
```

Prediction does not load reference matrices. The second command explicitly enables retrospective
evaluation, freezing both studies' outputs before reading the matrices. Use `--profile v1` for
the unguarded historical algorithm or `--profile v2` for the historically added category/temporal
guards. Ablate with `--without field_coverage`, `--without lab_route` or `--without lesion_bundle`.
A recipe hash identifies rules; it does not establish their applicability to a new study.

Compatibility deliberately retains weak behaviors of the diagnostic, including the best-coverage
concept rather than all required concepts, token-based properties, and lexical tie-breaking.
Protocol-declared domain is not independent reference verification. A vendor lab result does not
prove that a site records specimen collection: the configured form is a hypothesis. No predicted
New identifier is a sponsor OID. Proposed New LOGS stay Pending. Neither a reproducible historical
score nor software checks replace blind prospective clinical review. **Independent expert review is pending.**

### No-biomedical-concept diagnostic: compare two historical nomination policies

Use the same source-only kit and pinned recipe as the previous diagnostic. Supply a
separate byte-pinned routing JSON with schema `diagnostic-routes/1`, a nonempty
`citation`, caller-supplied catalogue OIDs keyed by `roles` (`exposure`, `accountability`,
`dose_modification`, `cycle`, `dosimetry`, `adherence`, `conmed`), and numeric
`background_sections` prefixes such as `["7.8"]` (synthetic example). These private bindings
are research configuration, not sponsor signoff. See the command above; change the
profile to `no-bc-auto` or `no-bc-plus` and add
`--routes "$ROUTES" --routes-sha256 "$ROUTES_SHA"`. Predict mode never opens reference matrices.

Both retain the older field-coverage hypotheses where a biomedical concept is present.
For activities without one, the first profile adds only historical CITED and NAME
nominations; the second also adds CLASS proposals. PENDING rows emit no form or visit.
Lexical ranking can order unresolved alternatives or break ties **inside a procedure-class
proposal**; it is not independent evidence. An unmatched named protocol form is a local
New hypothesis, never an invented sponsor OID. A cited catalogue item absent from emitted
decisions appears only as an orphan warning. The `activity_decisions` field includes
source pointers, candidate and emitted forms, alternatives, and a decision digest for
every activity, including abstentions. The optional private evaluator freezes proposals
from all specified studies before opening either reference matrix.

**“Auto” describes the historical nomination rule, not clinical authority.** A
negated instruction in another section can still match on form-name words. A mention in the
same section need not apply to the same intervention, patient population, visit or arm.
Protocol form words are not necessarily unique clinical evidence, and an unqualified
CLASS proposal is not a strict or approved mapping. Every diagnostic decision remains
unqualified; sponsor exports and guarded defaults are unchanged. An independent,
blinded clinical review on previously unlabeled studies is still pending.
