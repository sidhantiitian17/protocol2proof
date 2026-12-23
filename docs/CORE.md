# CDISC CORE checks

We ran the CDISC CORE rule engine on every study's draft trial design, and separately on a small invented control. **Neither run shows full study conformance.** The input is five trial design datasets (TA, TE, TV, TI, TS), with no subject data and no Define-XML.

## Study results

Engine: Verisian CORE v1.0.0, SDTMIG 3.4, controlled terminology 2025-09-26, run offline. The drafts are rules only, so long eligibility text is cut to 200 characters for this run.

| Study version | Rules in the report | Rules applied | Rules with findings | Report consistent |
| --- | --- | --- | --- | --- |
| MAL-203 1.0 | 562 | 146 | 10 | Yes |
| PROS-302 1.0 | 562 | 146 | 10 | Yes |
| DIAB-401 1.0 | 562 | 146 | 11 | Yes |
| SMA-201 1.0 | 562 | 146 | 10 | Yes |
| BRCA-304 1.0 | 562 | 146 | 10 | Yes |
| CARD-501 1.0 | 562 | 146 | 11 | Yes |
| CARD-501 2.0 | 562 | 146 | 11 | Yes |

Every verdict is `FAIL` with `INCOMPLETE` coverage. The findings are the same in each study:

| Rules | What would settle them |
| --- | --- |
| CORE-000172, 000581, 000739 | Subject data: DM and EX |
| CORE-002084 | A Define-XML file |
| CORE-002056 | TD and TM, which apply only to some studies |
| CORE-000550, 000852, 001082 | A decision on `TSVAL1`. SDTM uses it for trial summary text past 200 characters, but this engine's variable list does not include it |
| CORE-000737 | Trial summary values the draft leaves out |
| CORE-002085 | A study start date |
| CORE-002061 (DIAB-401 and CARD-501 only) | Nothing in the study. Our conversion widens a column of short datasets so that no row is lost |

## What the run found in our drafts

- `IECAT` was blank for every eligibility criterion in all seven versions. The protocol files say "Inclusion Criteria", and the app expected the singular. It is fixed, and a new automatic check (TI-2) covers it.
- Arm codes had different lengths in TA and TV. They now match.

## The invented control

The control has one record in each of the five datasets. One copy is sound. The other has a planted error in TA.

- The sound copy has 15 findings, all because the control is so small: no DM, EX, TD, TM or Define-XML, and few trial summary values. We list them and do not count them as passes.
- The copy with the error has the same 15 and one more: CORE-000173 on TA, the rule chosen before the run. The engine does detect that error.

### Why the report was called inconsistent

Our reader reported `report_consistent=false`. For a skipped rule, the engine puts a second "skipped" note inside the result's `errors` list, with no finding in it. There were 70 of these, and our reader took each one for a finding on a rule that never ran. It now accepts exactly that note and still rejects anything else in its place.

## Run it

The engine is not part of this repository. With a copy of it and its own Python environment, which also needs pandas:

```bash
python -m protocol2proof.core_study trial-design.zip --engine /path/to/cdisc-rules-engine --python /path/to/engine/python
```

`trial-design.zip` is the app's trial design download. The engine reads XPORT files, which hold plain ASCII, so symbols such as ≥ are written as >=. The result lists every such change.

### Which rule inventory was checked?

The study command and bound synthetic comparator compare the raw IDs against the **independent** 562-rule SDTMIG 3.4 inventory in `protocol2proof/core_sdtmig_34_roster.py`. These are identifiers credited to CDISC / Verisian, not rule definitions or sponsor data. Source: [Verisian CORE v1.0.0 rule dictionary](https://github.com/verisianHQ/cdisc-rules-engine/blob/4a734105540a83f1df80d061df5049bd4b6bda4d/resources/cache/rules_dictionary.pkl), key `sdtmig/3-4`. Source blob SHA-256: `9ea952227d317419ec4f8076c5e957fb80eff5aee6d0ef219ebd6ad111569380`. Sorted UTF-8 identifiers, one per line, final LF: `bc478f1f7873f4e219492a7f09c656a2769a361ca599db27cdbb1b33b9ccd241`. The prerequisite engine/standard/CT combination is CORE 1.0.0, SDTMIG V3.4 and SDTM CT 2025-09-26.

A missing or unexpected ID makes coverage incomplete even if all observed datasets passed. Findings still yield FAIL even with incomplete coverage. Matching IDs do not prove clinical validity, runner identity, or full rule execution. Unknown/prerequisite skips, contradictions and execution errors still prevent a coverage PASS. The standalone unbound synthetic summariser remains observed-only. The change did not run the engine or upgrade any of the seven historical FAIL/incomplete study runs.
