# Study-specific DMP pilot (private, draft only)

A participant workbook can prove that a DMP **item names a report**, not that a
study requires the item. A plain item with no explicit concept/applicability
remains pending. A normalized DMP item may supply `applicability_links`:

```json
{"id":"ITEM-7","report_id":"R-9","evidence":["fixture:item"],
 "applicability_links":[{"study_id":"ALDER","version":"3","obligation_id":"O1",
 "concept":"Form return","basis":"reviewed_crosswalk","source_ref":"fixture:visit",
 "item_ref":"fixture:item","reviewer":"synthetic reviewer","evidence":["fixture:decision:1"]}]}
```

The source must cite `source_ref`, and the original item must cite `item_ref`.
For `protocol_explicit` there must also be an exact `{item_id,pointer}` pair
in the normalized obligation's `dmp_item_refs`. The USDM reader does **not**
infer these from narrative. These records are operator-provided evidence, not
an authenticated decision engine; never designate a text similarity as reviewed.
Null ReportID means *unspecified*, unless the link explicitly says
`null_report_reason: not_required`. A missing/duplicate report reference is
unresolved. Group a shared report once and retain every confirmed support edge.
Typed links only emit a limit when the item's finite numeric threshold has a
matching unit and a cited `threshold_context` (operator, population, time_window,
basis, evidence). Manually review whether that context applies. Legacy normalized
catalogues with an explicit concept retain their prior behavior; neither flow
confers clinical approval.

## Reference protocol
1. Identify one fixed study/version and independently inventory all plausible
   obligation/item/report edges before seeing predictions. Null report denotes
   a specifically adjudicated no-report edge; lack of data is not a negative.
   Save `p2p-dmp-universe-1`: study_id, version, SHA-256 of the raw protocol
   bytes, and edges with obligation_id/item_id/report_id. Freeze its canonical
   digest in a separate timestamped record. Do **not** build the universe by
   enumerating only things the software emitted.
2. Two independent assessors blinded to outputs label every edge required,
   optional, not_applicable, or insufficient_evidence. A third person
   adjudicates disagreements with a recorded reason. For each label, preserve
   source pointers and a critical flag. Freeze labels with `p2p-blinded-dmp-1`,
   universe_sha256, same study/version/source_sha256, adjudicator, origin,
   and labels (see `tests/test_blind_validation.py`). Identity/blinding and
   universe completeness are organizational controls, not enforced by hashes.
   Set origin=synthetic_fixture for invented exercises; never attribute fixture
   votes to an actual clinician.
3. Keep patient data, labels, review records, and participant materials private.
   Run once against the named, pinned reference (hold amendments together):
```sh
python -m protocol2proof.blind_validation --protocol local/protocol.json --library local/normalized-library.json \
  --universe local/universe.json --labels local/adjudicated.json \
  --universe-sha256 "$UNIVERSE_PIN" --labels-sha256 "$LABELS_PIN"
```
   Hash pre-registration uses stable UTF-8 JSON (sorted keys, compact separators,
   no NaN); raw protocol uses exact file bytes. The CLI records the actual
   normalized library digest as well. Exit 0 = named engineering/pilot target met;
   1 = below target/stop/inconclusive, malformed inputs also exit nonzero.
4. Required recall = emitted required edges / all labelled required edges.
   Known precision = required TP / (required TP + emitted explicitly inapplicable
   edges); permission to emit an optional edge is reported separately. Unknown
   emissions and edges outside the labelled universe prevent a clean verdict.
   Any missed critical required edge stops the pilot. No positives = inconclusive.
   The default proposed bars (95% known precision, 90% required recall) apply
   only to this named label set. Report raw denominators and unscored unknowns.
   This evaluates *applicability edges*, not the accuracy of clinical thresholds,
   participant-level data, external CDISC validation, or reviewer authentication.
5. All supplied versions have already been inspected; existing kit tests are
   retrospective. A genuinely unseen authorized protocol and independent human
   labels are needed before making a prospective validation claim.


For a named pilot the frozen **universe** must include `library_sha256`, computed
with `blind_validation.digest` over the exact normalized catalogue passed to the
build. A source replay rejects a missing or different digest. Direct scoring
on a supplied prediction list can report an edge-set metric, never a named
source-replay success. This pins inputs, not the reviewers' qualifications or
the time at which their independent labels were written.

The separate DMP reading list retrieves a catalogue instruction only when its
primary domain equals the obligation domain and the complete multiword concept
occurs as a phrase in the instruction. Repeated visits are grouped for reading,
not jointly approved. A report ID in this list identifies a catalogue record,
not a study report. Do not build a blinded reference from the suggested list:
it systematically excludes misses and would contaminate the evaluation.
