# Public metadata: provenance and scope

The project owner confirmed that public CDISC Pilot and standards metadata are permitted for the competition. This describes the competition scope as reported by the owner, not a new license from a publisher. Permission to consult public metadata does not authorize using organizer-only materials, patient data, third-party terminology under different terms, or redistributing third-party datasets.

**CDISC COSMoS (matched reference metadata).** Credit: Clinical Data Interchange Standards Consortium (CDISC). Content based on [COSMoS](https://github.com/cdisc-org/COSMoS#license), used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The publisher distinguishes content from MIT-licensed code/scripts. The reference checks select and link metadata rows locally; their classifications are Protocol2Proof outputs, not CDISC labels. Both unmodified inputs are from [the archived release at commit 153668c](https://github.com/cdisc-org/COSMoS/tree/153668c560a9f85d9a2f1a2ec72584ebfa06c2b5/export/archive):

| December 16, 2026 archive input | SHA-256 of source bytes |
| --- | --- |
| `cdisc_biomedical_concepts_20261216.csv` | `666af053e01b9a6a8fa6b9bc8206f71bccc4963c6aca191e5dce4f0390b15e1e` |
| `cdisc_sdtm_dataset_specializations_20261216.csv` | `cf956d5f550697ae2b7bc6a6f14b64ac78289efa92eb89f71bfdeb3eab2308f6` |

**CDISC 360i Pilot Study LZZT (public metadata actually inspected).** Content based on [CDISC 360i](https://github.com/cdisc-org/360i/blob/24bd98bdcea3db3046436e6a749bbbc92196fe12/README.md#license), used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The exact inputs below were read without altering the originals; local inspection produced structural counts, not patient-level observations or adjudicated mappings. All links pin the same upstream commit. The blank annotated CRF contains no filled patient forms.

| Pinned input | SHA-256 of source bytes | Metadata inspection |
| --- | --- | --- |
| [USDM v4.0 protocol, study version 2](https://github.com/cdisc-org/360i/blob/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/protocol/LZZT/usdm/CDISC_Pilot_Study_v4.json) | `24240d06da8470959be6ba09bf94b2b6ed8d48ac3205dd2c0932816a9cee3d2e` | Counted activities, encounters and explicit scheduled links. |
| [SDTM Define-XML](https://github.com/cdisc-org/360i/blob/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/source/LZZT/sdtm/define.xml) | `fbb065b8bb72d609e1a12670940e0d2ef11e6757cbbcd56bf9d0ba55ce1fc76b` | Inspected legacy Define 1.0.0 / ODM 1.2 item metadata. |
| [Blank annotated CRF](https://github.com/cdisc-org/360i/blob/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/source/LZZT/sdtm/blankcrf.pdf) | `f05d54711735bbadfb2e61bcdd0e9364c8c9c1328f61b891bb09cf94fd8b787d` | Identified the blank form document and page count, not independently verified cell-to-field mappings. |

**pharmaverse sdtm.oak (specification reference).** The worksheet uses the published field dictionary in [Path to Automation](https://pharmaverse.github.io/sdtm.oak/articles/study_sdtm_spec.html) (sdtm.oak documentation, 0.2.0). The [package site](https://pharmaverse.github.io/sdtm.oak/) credits its authors and lists Apache License (≥2). A documented draft is not a certification or an executable exchange contract. The worksheet contains locally authored metadata, not copied trial examples or R package code.

**HL7 and CDISC (design reference).** [Laboratory, FHIR to CDISC Joint Mapping IG 1.0.0 STU 1](https://hl7.org/fhir/uv/cdisc-mapping/STU1/lb.html), based on FHIR R4, distinguishes LB and LAB mappings. This distinction informed the draft transfer worksheet. No terminology inventory or mapping table is bundled; a visit schedule does not establish a lab delivery agreement.

**CDISC 360i and Data Definition Engine (prior art).** [360i](https://github.com/cdisc-org/360i#license) and the [Data Definition Engine](https://github.com/cdisc-org/data-definition-engine#license) describe MIT licensing for software and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) for content. DDE's generation of CRF/Define artifacts is an architectural reference. The repository license of software does not relicense external standards, controlled terminologies or third-party study materials.

None of these references implies endorsement, clinical review, sponsor approval, regulatory validation or rights to a publisher's trademarks.

### Reproduce the scoped USDM design-metadata check (local only)

Credit: CDISC 360i Pilot Study LZZT, [pinned USDM design JSON](https://github.com/cdisc-org/360i/blob/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/protocol/LZZT/usdm/CDISC_Pilot_Study_v4.json), CC BY 4.0 content (software separately MIT). Our normalizer derives direct schedule evidence; the source JSON is not redistributed. With a local, unmodified copy:

    python -m protocol2proof.study_metadata CDISC_Pilot_Study_v4.json --sha256 24240d06da8470959be6ba09bf94b2b6ed8d48ac3205dd2c0932816a9cee3d2e --identifier Organization_1 H2Q-MC-LZZT

The explicit identifier resolves against the exact source organization, without changing the document. Two issued identifiers exist and the document does not declare one canonical. Omitting the selector or supplying the other issuer with this text refuses. Version 2 yielded 184 normalized obligations and 118 unique directly cited activity/encounter pairs. Those are design facts, not 118 sponsor CRF mappings or clinical reviewer approvals. The raw-file SHA above and the canonical JSON digest are distinct.
