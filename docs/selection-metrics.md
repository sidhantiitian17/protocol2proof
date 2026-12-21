# Study-level selective comparison (private/offline)

Register the scoring universe and threshold list before examining results. Each ID stands for one predeclared exact cell (including its value if the comparison requires it); the caller is responsible for complete, consistently encoded IDs. Do not construct the universe by inspecting which proposals succeed. The supplied references may be incomplete. Matching a reference is not expert sign-off; an emitted cell absent from this reference is not automatically clinically incorrect.

Run `python -m protocol2proof.selection_metrics ledger.json --sha256 PIN`. PIN is the SHA-256 of sorted-key, compact, UTF-8 JSON (no ASCII escaping), obtained separately using `manifest_digest`. A hash supplied by the same analyst is a consistency check, not proof of preregistration. Freeze before the comparison. Use separate records per study and version; do not open or retune the historical one-shot holdout. This command does not ingest clinical files, retrieve sponsor evidence, alter any matching rule, or submit reviews.

Synthetic ledger:
```json
{"thresholds":[0.5,0.9],"studies":[{"study":"fiction","version":"1","universe":["a","b","c","d"],"reference":["a","b","c"],"emitted":{"a":0.9,"d":0.4},"citationIndex":["doc#7"],"pending":{"b":{"citation":"doc#7","reason":"eligibility condition is unspecified"}}}]}
```
- Reference precision: matched emitted / all emitted (1/2); strict reference recall: matched emitted / all reference positives (1/3); coverage: all emitted / all registered eligible cells (2/4). Numeric scores rank proposals; they are not validated probabilities.
- Reference misses split into cited pending (b) and silent omission (c); both remain recall misses. Indexed citation and stated reason establish a traceable abstention, not a justified clinical decision. A visible citation is not proof the cited content supports the stated reason.
- Threshold curves use the same universe and all reference positives at every threshold. Missing ratios/intervals are null, never zero or perfect.
- Descriptive nominal 95% Wilson bounds are cell-level summaries only: repeated cells and visits are correlated, references are purposive, and study generalisation or clinical accuracy cannot be inferred. Do not pool studies or choose thresholds based on held-out outcomes.
- The reference scorer consumes **no clinician ballots** and explicitly reports all cells as unadjudicated. Separate independent reviewer results may distinguish incorrect, acceptable alternative, correct or not determinable. Do not promote a no-output case to clinically justified, or an unmatched proposal to clinically wrong, based on these counts.
