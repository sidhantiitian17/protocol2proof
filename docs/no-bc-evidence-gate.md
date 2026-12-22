# Evidence gate for research-only activity form nominations

Unlike a weighted text rank, the gate nominates an existing catalogue form only when:

- The protocol activity has no biomedical concept and an independently evidenced EDC route, and the complete distinctive activity title equals exactly one catalogue form title; or
- A locally cited USDM description explicitly assigns the current activity to one named form; or
- An original M11 companion explicitly makes that assignment in one exact numbered section. Its cover must match the selected study/version, its appendix must bind the exact activity ID/name, and the paragraph must name the same subject. The witness records the verified DOCX hash and paragraph locator, not the full paragraph in results.

The channels are separately labeled; a neutral paragraph mention, generic word overlap, catalogue keywords, or a matched category alone cannot nominate. Contradictions, duplicate titles, mismatched population/time/role, missing route, and unrecognized conditional or indirect language abstain. The M11 pass checks heading ancestry and same-section context before accepting a positive paragraph. A bound negative statement, a preceding restricted scope or a same-form warning is retained as a conflicting witness; it cannot silently fall back to an exact title or another positive source. An untouched documented activity can leave an orphan Pending item with no form identifier. No sponsor OID is generated or guessed.

This is an offline research aid, not clinical adjudication or applicability. The standalone API never emits visit cells, strict mappings, sponsor-artifact edits, or clinical signoff. It has no reference-workbook inputs. New syntax should be introduced test-first with a scoped positive control and a counterexample, without looking at held-out labels.

`read_m11_paragraphs(docx_bytes, ledger)` returns provenance-bound in-memory witnesses, or an empty tuple for unverified companion identity. `nominate_no_bc(obligation, forms, study=..., version=..., paragraphs=witnesses)` accepts normalized catalogue and protocol data and returns at most one Pending item. External notes and arbitrary dictionaries are not verified witnesses.

## Preview a selected participant source

```sh
python -m protocol2proof.recall_no_bc_cli /path/to/authorized-participant-kit.zip --study STUDY-000 --version 1.0
```

Use the study identifier and version on the original protocol. The loader uses the selected amendment's exact JSON/companion pair and only the participant eCRF catalogue. No reference/gold workbook is an input. Output shows Pending existing-form candidates, unresolved Pending activities and counts (one group per no-BC activity). It leaves LOGS applicability explicitly unknown even when the catalogue marks a form log-capable. The CLI only reads the selected source archive and writes the report to stdout; it does not invoke or modify the existing strict selector, its snapshot, or any submission artifact.
