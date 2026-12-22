# How the prototype answers the problem statement

The challenge asks for reviewable drafts of study specifications from a Digital Protocol and a Global Library, with full traceability. Everything below runs on one device from `python -m protocol2proof start --kit KIT.zip`.

```mermaid
flowchart LR
  P[Digital Protocol: USDM JSON] --> M[Match activities to library forms]
  L[Global Library] --> M
  M --> R{Person reviews}
  R --> O[eCRF, Collation, checks, DMP, reports, DTA, CDASH, SDTM]
  O --> G[Lineage: protocol to output and back]
  P2[Amendment or what-if] --> C[Affected outputs, teams and decisions]
  C --> R
```

## The questions in the guide

| Question | Answer |
|---|---|
| Interpret the protocol reliably and completely | Reads USDM v4 and refuses broken links. Compares the Word protocol with it and reports what differs or was not evaluated |
| Match to the library and find gaps | Compares the fields of each protocol concept with each library form, then names and citations. Each activity is **Reused**, **Reused with modification**, **New**, or left open, with a score, reason and source |
| Create new content in line with CDISC | A new form gets its fields and codelists from the protocol concept, proposed CDASH and SDTM variables, test codes, edit checks with test cases, SDTM metadata, a rationale and whether it is a library candidate |
| Trace each artifact and show impact | A two-way map and one lineage record for each artifact. Changes between versions and what-if changes list the affected outputs, teams and decisions |
| Present it for quick review | One queue of decisions, group approval of exact matches, one-click proposals, an Excel worksheet for single values, and one download with every deliverable |

## The deliverables

**Download all deliverables** gives one ZIP. Columns follow the matching library file.

| File | Contents |
|---|---|
| `eCRF_Specification` | Forms, fields, codelists, and the rationale for each new form |
| `Collation_List` | README, Visits and Form_by_Visit, in the layout of the supplied samples |
| `Edit_Check_Specification` | Visit windows, checks for new forms, library checks, test cases |
| `Data_Management_Plan` | Review items, KRI, QTL, critical data and medical alerts, with endpoint links |
| `Report_List` | Library reports, and a listing for each primary endpoint form |
| `Data_Transfer_Agreement` | A plain reviewer view first, then tests, visits, rules, variables, reconciliation and units |
| `CDASH_Metadata` | Library templates and the proposals for new forms |
| `SDTM_Metadata` | Datasets, variables with value-level rows, codelists, new variables, and TA, TE, TV, TI, TS |
| `Lineage_and_Open_Items` | One record for each artifact, open items and automatic checks |

## The scenarios

| Scenario | Where |
|---|---|
| Amendment: compare two versions | **Changes & impact** |
| Hypothetical change: visit window, endpoint timing | **Planning & lineage**, Preview a hypothetical change |
| Two studies compared | **Planning & lineage**, Compare identifiers |
| Five team views | **Work focus** |
| Questions in plain language | **Search** |

## Limits
Independent expert review has not been done. See [Limitations](LIMITATIONS.md).
