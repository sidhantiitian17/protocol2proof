# Protocol2Proof

An evidence-locked clinical study compiler prototype. Converts structured, synthetic protocol obligations into reviewable clinical specification drafts, with artifact-level evidence, discrepancy checks and amendment review.

Development uses isolated branches and test-first changes. Only original source code and independently generated synthetic fixtures belong in this repository; do not commit supplied study materials, organizer-only files, clinical records, credentials or generated outputs. Not for clinical or regulatory use.

## Public standards and credits

| Source | What Protocol2Proof uses it for |
| --- | --- |
| [CDISC COSMoS](https://github.com/cdisc-org/COSMoS#license) | Public Biomedical Concept and SDTM Dataset Specialization metadata for standards-reference checks. Content based on COSMoS is used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); its software license is separate (MIT). |
| [CDISC 360i: Pilot Study LZZT](https://github.com/cdisc-org/360i/tree/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/protocol/LZZT) | CDISC study-design metadata (CC BY 4.0) exercises the scoped USDM loader: 118 direct activity/encounter pairs, not sponsor form mappings. A blank annotated CRF and legacy SDTM Define were inspected separately as metadata-only reference artifacts. No patient records were used or redistributed. |
| [pharmaverse sdtm.oak: Path to Automation](https://pharmaverse.github.io/sdtm.oak/articles/study_sdtm_spec.html) | The documented **draft** column definitions informed our study-mapping worksheet. We did not run the R transformation engine or copy its example datasets. |
| [HL7 / CDISC Joint Mapping Implementation Guide: Laboratory, STU 1](https://hl7.org/fhir/uv/cdisc-mapping/STU1/lb.html) | Design reference for distinguishing SDTM LB mappings from laboratory transfers; our draft worksheet is not a conformant LAB message. |
| [CDISC Data Definition Engine](https://github.com/cdisc-org/data-definition-engine) / [360i](https://github.com/cdisc-org/360i) | Architectural prior art for metadata-driven CRFs and Define-XML. This is not a claim that DDE executed or endorsed this prototype. |

[Source versions, changes and use limits](docs/public-metadata-sources.md). Public standards checks are not expert-reviewed evidence that a mapping applies to a given study. No patient records or raw third-party datasets are included.
