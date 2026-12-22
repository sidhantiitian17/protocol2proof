# Blind catalogue-edge applicability evaluation (offline, v1)

**What is measured:** given one parsed protocol obligation and a catalogue, does the
compiler propose an appropriate existing field, vendor registration, SDTM variable
row (including its where clause), DMP item, or report? This is not a check of
all original protocol requirements, missing library content, executable DMP
thresholds, SDTM derivation correctness, patient outcomes, or clinical readiness.

1. A custodian freezes the raw protocol JSON and normalized source-only library,
   without predictions, crosswalk decisions, model-generated labels, or restricted
   material. Run `python -m protocol2proof.clinical_edge_eval pack --protocol P --library L`.
   Redirect stdout locally; stderr supplies the canonical digest, not the pretty-printed file digest.
2. Send `ballot --pack PACK --pack-pin DIGEST --reviewer ALIAS` separately to two
   qualified reviewers, with the same frozen sources. They must not see the build,
   each other's answers, organizer-only files, or prior reference outputs. The
   target dictionary is shared in the pack, not copied into every ballot cell.
   Every family is assessed for every parsed obligation; no model shortlist.
3. Each row has a unique (obligation,family). Choose classified, none_applicable
   (all in-catalogue targets inappropriate), or unknown. Classified choices map a
   target key to {"state":"required|optional|excluded|unknown","evidence":["target source pointer"]}.
   Separately cite the protocol obligation's evidence and state why. Unmentioned
   targets in a classified row remain unassessed. Record missing catalogue entries
   in the rationale, not as confirmed mappings. Obtain an external digest seal
   on each ballot before opening either. Credentials, assignment, independence,
   evidence quality, completeness and timing require actual external verification;
   neither SHA nor different aliases authenticate a human.
4. `settle --pack PACK --pack-pin PIN --first A --first-pin AP --second B --second-pin BP
   --adjudicator OTHER --decisions RESOLUTIONS` requires exactly one fully evidenced
   row for every disagreement in labels/disposition. Agreements need no replacement.
   Store the canonical digest of this reference before scoring.
5. `score --protocol P --library L --pack-pin PIN --reference REF --reference-pin RP`
   compiles that supplied source/library anew. Report **each family**, with required
   recall (matched required / required), selective precision (required + optional
   matched / all predictions explicitly adjudged appropriate or excluded), and
   emitted judgment coverage (judged / emitted). Null means no denominator, not
   zero or perfect. Unknown and abstained predictions do not create true positives;
   abstaining on a required edge counts as a miss. Predicted catalogue identities
   without unique accompanying source evidence are unjudged, never inferred correct.
   Report disagreement, unknown-task and unjudged-prediction counts alongside metrics.
   Scores evaluate a draft's output, not a sponsor-validated crosswalk.

Seven private participant protocol versions across six studies yielded 2,141 parsed
obligations and 10,705 source-only task slots (5 families). Shared source library
contains 896 field, 101 vendor, 705 SDTM, 578 DMP and 491 report choices. These
are available review tasks, not independent labels, accurate links, or reviewed
decisions. No private pack, ballots, or source bytes are committed.

**Progress denominator:** for this workstream, track *externally verified,
independently assessed and adjudicated task slots / all preregistered slots*.
Keep unknown/disagreement counts and per-family coverage visible. Report expert
completion and mapping precision/recall separately from tooling completeness.
Without independently submitted labels both clinical accuracy and the 95%/90%
pilot gates are unmeasured. Do not equate pack generation with 60% clinical completion.

Version 2 packs expose source-level visit/study scope, TESTCD and timing/condition
qualifiers alongside source pointers; they require freshly prepared ballots/references
rather than reinterpreting v1 hashes. Under a reviewer-confirmed none_applicable
disposition any claimed catalogue reuse is a false positive, even when the compiler
cannot identify its claimed target. Reference scoring refuses absent or malformed
ballot fingerprints, reviewer/adjudicator identity fields, or a claimed clinical
sign-off. A well-formed reference alone still cannot authenticate the reviewers,
prove they worked independently, or prove the ballots exist; retain them under
independent custody and reproduce settlement to verify the particular decisions.
