# Protocol2Proof

An evidence-locked clinical study compiler prototype. Converts structured, synthetic protocol obligations into reviewable clinical specification drafts, with artifact-level evidence, discrepancy checks and amendment review.

Development uses isolated branches and test-first changes. Only original source code and independently generated synthetic fixtures belong in this repository; do not commit supplied study materials, organizer-only files, clinical records, credentials or generated outputs. Not for clinical or regulatory use.

## Try the local Study Studio

With the [Python dependencies installed](docs/RUN.md), run `python -m protocol2proof start` and open **http://127.0.0.1:8000/**. The launcher creates two invented practice studies, including an amendment, with no kit, API key or account required. Select a perspective to focus the queue; it does **not** grant authority. Review a suggested item, compare the amendment, or download the visibly labelled draft workbook. The original evidence desk is at `/evidence`.

To use your own participant kit, restart with `python -m protocol2proof start --kit /absolute/path/to/participant-kit.zip`. These loopback rehearsals start in fresh local sessions. A typed name is not authentication, a session decision is not clinical approval, and study search quotes local evidence rather than contacting an AI provider. A language model that runs on the same device is optional and off by default ([setup](docs/study-drafts.md#optional-a-language-model-on-this-device)). For authenticated roles use the [separate shared service](docs/SHARED-SYNTHETIC.md).

## Public standards and credits

| Source | What Protocol2Proof uses it for |
| --- | --- |
| [CDISC COSMoS](https://github.com/cdisc-org/COSMoS#license) | Public Biomedical Concept and SDTM Dataset Specialization metadata for standards-reference checks. Content based on COSMoS is used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); its software license is separate (MIT). |
| [CDISC 360i: Pilot Study LZZT](https://github.com/cdisc-org/360i/tree/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/protocol/LZZT) | CDISC study-design metadata (CC BY 4.0) exercises the scoped USDM loader: 118 direct activity/encounter pairs, not sponsor form mappings. A blank annotated CRF and legacy SDTM Define were inspected separately as metadata-only reference artifacts. No patient records were used or redistributed. |
| [pharmaverse sdtm.oak: Path to Automation](https://pharmaverse.github.io/sdtm.oak/articles/study_sdtm_spec.html) | The documented **draft** column definitions informed our study-mapping worksheet. We did not run the R transformation engine or copy its example datasets. |
| [HL7 / CDISC Joint Mapping Implementation Guide: Laboratory, STU 1](https://hl7.org/fhir/uv/cdisc-mapping/STU1/lb.html) | Design reference for distinguishing SDTM LB mappings from laboratory transfers; our draft worksheet is not a conformant LAB message. |
| [CDISC Data Definition Engine](https://github.com/cdisc-org/data-definition-engine) / [360i](https://github.com/cdisc-org/360i) | Architectural prior art for metadata-driven CRFs and Define-XML. This is not a claim that DDE executed or endorsed this prototype. |

[Source versions, changes and use limits](docs/public-metadata-sources.md). Public standards checks are not expert-reviewed evidence that a mapping applies to a given study. No patient records or raw third-party datasets are included.

## Prototype readiness and limitations

> **Main limitation: independent expert review has not been done.** No qualified clinical, data management or data standards expert has reviewed any output. Every output is a draft. Read the [full limitations](docs/LIMITATIONS.md) before you use or judge a result.

[How the prototype answers the problem statement](docs/SOLUTION.md) lists each requirement and where to see it.

**Independent clinical expert review is still pending.** All included examples are synthetic, and local participant materials remain excluded from the repository. This is a reviewable study-development prototype, **not for clinical or regulatory use**. Clinical applicability, sponsor-specific crosswalks and final standards acceptance require independently sourced evidence and qualified human review. A successful test or schema check is not clinical approval.

See the [PS-03 acceptance matrix](docs/PS03-ACCEPTANCE.md) for observable checks and scope limits, the [local workbench](docs/RUN.md), the [authenticated synthetic review service](docs/SHARED-SYNTHETIC.md), and the [sponsor/Define delivery walkthrough](docs/SPONSOR-DELIVERY.md). The hosted-style service is a bounded synthetic demonstration, not a production multi-tenant clinical deployment.

### Reviewable study drafts
With a local participant kit, the workbench opens on a [suggested study build](docs/study-drafts.md): review a form for each activity, then the vendor transfers, visit checks, trial design and endpoints, and the linked outputs fill in. You can also open your own USDM file, download every deliverable as its own Excel file, compare versions and see which outputs and teams a change touches. Suggestions are labelled and never count as approval.

### Experimental collation recall
The [source-only form proposal and paired-study evaluation guide](docs/recall-review.md)
explains how to run the local predictor and compare exact IDs with activity-aligned proposals
without changing sponsor exports. Credit: Prashast's supplied recall plan and diagnostic scripts,
and the NEST competition's participant USDM, catalogue and sample Collation materials.
Independent clinical expert review is still pending.

The opt-in [second recall experiment](docs/recall-review.md#second-recall-plan-three-separate-claims)
credits Prashast's source-only matcher and explicitly separates a reproduced development
benchmark, guarded software output and unreviewed research nominations. A private blind
activity-review packet generator is included; clinical expert validation remains pending.

For activities with no biomedical concept, [guarded nominations](docs/no-bc-evidence-gate.md)
require scoped source evidence and never approve an assignment. The permissive
[development comparator](docs/recall-review.md) keeps historical hypotheses separate;
[private blinded scoring](docs/private-blind-activity-scoring.md) checks frozen independent
labels without interpreting missing votes as negatives. Independent expert review is still pending.

### Authenticated proposal review and regeneration

The local [review workflow](docs/participant-review.md) takes a source proposal through individual reviewer selection, regenerates a reviewable CRF design and its source-scheduled candidates, and produces pinned JSON/XLSX downloads. Technical row acceptance is independent. **Expert clinical review is still pending.** The user-supplied TRACE review prototype informed this workflow; its implementation, private participant documents and clinical labels are not distributed here. Its reported test counts are not used as evidence for this implementation.
