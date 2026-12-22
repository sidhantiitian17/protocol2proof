# Engine notes

Background on the rules engine and earlier review tools. The [README](../README.md) is the place to start.

## Prototype readiness and limitations

**Independent clinical expert review is still pending.** All included examples are synthetic, and local participant materials remain excluded from the repository. This is a reviewable study-development prototype, **not for clinical or regulatory use**. Clinical applicability, sponsor-specific crosswalks and final standards acceptance require independently sourced evidence and qualified human review. A successful test or schema check is not clinical approval.

See the [PS-03 acceptance matrix](PS03-ACCEPTANCE.md) for observable checks and scope limits, the [local workbench](RUN.md), the [authenticated synthetic review service](SHARED-SYNTHETIC.md), and the [sponsor/Define delivery walkthrough](SPONSOR-DELIVERY.md). The hosted-style service is a bounded synthetic demonstration, not a production multi-tenant clinical deployment.

### Reviewable study drafts
With a local participant kit, the one-screen view at `/` opens on a [suggested study build](study-drafts.md): review a form for each activity, then the vendor transfers, visit checks, trial design and endpoints, and the linked outputs fill in. You can also open your own USDM file, compare versions and see which outputs and teams a change touches. Suggestions are labelled and never count as approval.

### Experimental collation recall
The [source-only form proposal and paired-study evaluation guide](recall-review.md)
explains how to run the local predictor and compare exact IDs with activity-aligned proposals
without changing sponsor exports. Credit: Prashast's supplied recall plan and diagnostic scripts,
and the NEST competition's participant USDM, catalogue and sample Collation materials.
Independent clinical expert review is still pending.

The opt-in [second recall experiment](recall-review.md#second-recall-plan-three-separate-claims)
credits Prashast's source-only matcher and explicitly separates a reproduced development
benchmark, guarded software output and unreviewed research nominations. A private blind
activity-review packet generator is included; clinical expert validation remains pending.

For activities with no biomedical concept, [guarded nominations](no-bc-evidence-gate.md)
require scoped source evidence and never approve an assignment. The permissive
[development comparator](recall-review.md) keeps historical hypotheses separate;
[private blinded scoring](private-blind-activity-scoring.md) checks frozen independent
labels without interpreting missing votes as negatives. Independent expert review is still pending.

### Authenticated proposal review and regeneration

The local [review workflow](participant-review.md) takes a source proposal through individual reviewer selection, regenerates a reviewable CRF design and its source-scheduled candidates, and produces pinned JSON/XLSX downloads. Technical row acceptance is independent. **Expert clinical review is still pending.** The user-supplied TRACE review prototype informed this workflow; its implementation, private participant documents and clinical labels are not distributed here. Its reported test counts are not used as evidence for this implementation.
