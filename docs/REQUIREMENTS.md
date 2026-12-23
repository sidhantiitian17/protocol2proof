# Requirement map

```mermaid
flowchart LR
  P[Digital Protocol: USDM JSON] --> M[Match activities to library forms]
  L[Global Library] --> M
  M --> N[Rules and AI fill new content]
  N --> R{Person reviews}
  R --> O[eCRF, Collation, checks, DMP, reports, DTA, CDASH, SDTM]
  O --> G[Lineage: protocol to output and back]
  C[Amendment or proposed change] --> M
```

Section numbers refer to the NEST 3.0 participant guide for PS-03.

| Guide | Asked for | Where it is | Status |
| --- | --- | --- | --- |
| 2.1 | Interpret the protocol reliably and completely | Protocol column; trace of any visit or endpoint | Met |
| 2.1, 9.1 | Match the library, with class, score and reason | Decision panel; eCRF Specification. Classes are Reused, Reused with modification and New | Met |
| 2.1, 9.2 | Create new content in line with CDISC | **Build with AI**, or the rule-based proposals without AI; rows marked New | Met as drafts. CDASH and SDTM names need review |
| 2.1, A.5 | Trace each artifact and determine impact | Graph; Lineage workbook, with endpoints and what each item is affected by; **Try a change** | Met. Library review items are linked to primary endpoints only |
| 2.1, 11 | Present results simply, with few clicks | One-screen home page; role view | Met |
| 2.2 | eCRF, Collation List, DTA | Study package | Met |
| 2.2 | Edit checks, DMP, reports | Study package | Met. The app marks some DMP limits `PENDING` |
| 2.2 | CDASH and SDTM metadata, trial design | Study package | Met |
| 2.3 a | Plain-language DTA view | Vendor tests panel; `Reader_View` sheet | Met |
| 2.3 b | Lineage in both directions | Select any row in the graph; the map under **Planning & lineage** in the detailed workspace | Met |
| 5.3 | Collation List per study and per CARD-501 version, in the sample format | `Collation_List` workbook | Met. Unstated windows stay blank, conditional cells say so, and an `Occurrences` sheet keeps the source IDs. New forms still need a log-form decision |
| 9.1 | Record each acceptance, rejection or change | Decision panel; `Decisions` sheet | Met. Reviewer names are not verified |
| 9.2 | New forms carry checks, test cases and SDTM metadata | Edit Check and SDTM workbooks | Met |
| 9.2 | Say whether a new form is a library candidate | `Library Candidate` column | Met as a suggestion: Yes, Consider or No, with the reason |
| 10 | Compare CARD-501 1.0 and 2.0 | **Changes since 1.0**; `Change status` in Lineage | Met |
| 10 | Assess a hypothetical change and regenerate drafts | **Try a change** and its download | Met for visit days and windows, endpoint timing, activities and participant numbers |
| 10 | Compare studies | **Compare studies** | Met. Vendor tests are listed for checking by hand |
| 12 | Settings in configuration | `draft_rules.json`, `ai/config.json`, `ai/INSTRUCTIONS.md` | Met |
| 12 | People stay accountable for AI output | Every AI value is labelled and awaits review | Met |

How the models and outputs are tested against these questions: [Evaluation strategy](EVALUATION.md).

**Not done:** clinical expert review, real sponsor data and verified reviewer sign-in on this screen. See [Limitations](LIMITATIONS.md).
