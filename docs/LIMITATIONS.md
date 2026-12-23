# Limitations

## Independent expert review has not been done

**No qualified clinical, data management or data standards expert has reviewed any output of this prototype.** This is its main limitation. Everything it makes is a draft.

| Not yet reviewed | Who needs to review it | What that means now |
|---|---|---|
| Form suggested for each protocol activity | Clinical data manager, clinical or medical expert | A suggestion can be plausible and still be wrong for the study |
| Proposed CDASH variables, SDTM variables and test codes for new forms | CDISC data standards expert | They come from wording rules or a language model. They are proposals, not mappings |
| Edit checks and test cases for new forms | Clinical data manager, test designer | They cover blank answers, future dates, limits printed in a question, protocol conditions and the age range. No other clinical limit is added |
| Critical data, KRI, QTL and medical alert items | Central monitor, statistician, medical expert | Library items are candidates. Study limits, roles and frequencies stay open |
| Vendor transfers | Vendor, data manager | Vendor name, visit codes and unregistered test codes stay open |
| SDTM trial design | Statistician, SDTM programmer | Wording is taken from the protocol and not confirmed against controlled terminology |
| Reading of a Word or PDF protocol | Study team | A preview only. A person must confirm the study, version and source before it opens |

A "locally reviewed" file means that someone typed a name and approved the items on this device. The name is not checked. It is not an electronic signature, clinical approval or sponsor approval.

**Not for clinical or regulatory use.** Human reviewers stay accountable for every decision.

## Accuracy

- The form-by-visit score is **283 of 295 cells** from the rules and **291 with AI on**, with none extra, on the two supplied sample lists. Those samples were used while building the tool, so this is development data. It does not show how the tool performs on a new study.
- The missed cells are log settings of new forms: 12 with rules only, 4 with AI. The protocol does not say whether a new form is a log.
- Where the protocol states no visit window, the Collation List is blank. The sample lists write 0 for these visits (Day 0 in MAL-203, Cycle 1 Day 1 in PROS-302).
- No independent score exists yet. It needs a list made by an expert who has not seen the draft. The [exact Collation inputs](exact-collation-input.md) describe how to score one.
- The match score shows how much of a protocol concept a library form covers. It is not a probability of being right.

## Standards

- CDISC conformance has not been established. The CORE rule engine has findings on the draft trial design of every study, and it saw no subject data or Define-XML. [What it found](CORE.md).
- Proposed test codes are sponsor-defined placeholders. An expert should look for a CDISC Controlled Terminology code first.
- A question with no standard variable is proposed as a supplemental qualifier. A person must design it.

## Input

- The USDM JSON file is the working input. Word and PDF support is limited: a document that also has its JSON is compared with it, and a document alone is usually an inventory that opens no study. [The run guide](RUN.md) gives the measured results.
- Scanned PDFs, free text and other layouts are not interpreted.

## Use of AI

- Matching, rule-based proposals and search give the same result each time and need no language model.
- AI is off by default. With `--ai claude`, `codex` or `antigravity`, protocol excerpts and questions go to OpenAI, Anthropic or Google through that provider's command-line tool. Use it only with material you may share.
- The model suggests CDASH and SDTM targets, log settings, fields and test cases for new content, and short forms of eligibility text over 200 characters. A short form that changes or drops a number, unit, limit, exception or list item is refused. This check works on wording, so still compare each one with the full text beside it. The app checks the format and the library, labels each value as AI-suggested and keeps it out of reviewed files until a person confirms it. A valid suggestion can still be wrong.
- In [our benchmark](BENCHMARK.md), the best model decided 15 of 20 log forms correctly. Check each one.
- Written answers use source, number, unit, time-point and relation checks; they are not semantic entailment or clinical approval. In the historical v0.31 test the checks missed 3 of 228 reversed sentences and 9 of 4,928 swapped facts, and refused 38 of 271 correct sentences. Additional synthetic source-binding regressions were found after that replay. These historical rates were not recomputed after the repair; review the source and context.
- Eligibility text that states alternatives with "or" is not shortened. In the participant kit 12 of 16 long texts stay over the 200-character limit until a person shortens them.
- With `--ai local`, a model on this device does the same tasks and nothing is sent out. In our benchmark MedGemma 2 4B got about two thirds of the SDTM targets, well below the cloud models, and was poor at CDASH variables and log forms. The older MedGemma 1.5 4B got about one in nine, so do not use it.
- No model approves anything.

## Security and scale

- The Studio is for one person on one device. Its reviewer names are typed, not authenticated. The separate shared service is a small synthetic demonstration.
- It is not a validated system and has not been tested with real trial data. Do not load any.
