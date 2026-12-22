# Protocol2Proof

**NEST 3.0 · PS-03: AI-Powered Study Build from Digital Protocol to CRF and SDTM**

Protocol2Proof turns a digital clinical trial protocol into draft study specifications, and shows the link from every draft back to the protocol. It reuses the Global Library wherever it fits and creates new content where it does not. People make the final decisions.

## What it does

1. **Reads the protocol.** Visits, activities, endpoints, conditions and eligibility come from the USDM JSON.
2. **Matches it to the library.** Each match is Reused, Reused with modification or New, with a score and a reason. Gaps become new study forms.
3. **Fills the gaps.** Built-in rules propose variables for each new field. With AI on, a language model suggests CDASH variables, SDTM targets, log settings and test cases. The app checks every suggestion and labels it.
4. **Shows the whole chain.** One screen links protocol, activities, forms and outputs. Select anything to trace it both ways.
5. **Handles change.** Compare two protocol versions, try a change before it is made, or compare two studies.
6. **Delivers the files.** One download holds a workbook for each deliverable, in the library's own layout.

## Run it

You need Python 3.12 and the participant kit.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m protocol2proof start --kit /absolute/path/to/kit.zip
```

Open http://127.0.0.1:8000. The app works fully without AI: the rules engine builds every draft and leaves unknown values as `PENDING`.

To turn the AI on, add one of these. Each uses a command-line tool you have already logged in to.

| Add to the command | Model it uses by default |
| --- | --- |
| `--ai codex` | GPT-6.3 Astra |
| `--ai claude` | Claude Sonnet 5.6 |
| `--ai antigravity` | Gemini Hydrogen |

Claude Opus 5.6 scored highest in [our benchmark](docs/BENCHMARK.md), within the margin of chance: use `--ai claude --ai-model claude-opus-5-6`. Add `--ai-model NAME` to choose any other model, and `--ai-cache ~/.cache/protocol2proof-ai` to keep answers between runs. With AI on, protocol excerpts and questions go to that provider. More in [the AI core](docs/AI-CORE.md).

## What you can download

**More options → Download study package** gives one zip with ten workbooks:

| Workbook | Contents |
| --- | --- |
| Collation List | Visits, windows and the form-by-visit matrix, in the format of the sample lists |
| eCRF Specification | Forms, fields and codelists, reused and new |
| CDASH Metadata | CDASH variable and SDTM target for each field, and the rule-based proposals for new fields |
| Edit Check Specification | Library checks plus study checks, with test cases |
| Data Management Plan | Review items, risk indicators, limits and critical data |
| Report List | Data review reports |
| Data Transfer Agreement | A plain-language reader view, then the full detail |
| SDTM Metadata | Datasets, variables, codelists and the trial design domains |
| Lineage | Source, protocol section, library origin and change status of every component |
| Open Items | Everything that still needs a person, automatic checks and recorded decisions |

## Find your way around

- [Demo script](docs/DEMO.md): a five-minute walkthrough
- [Requirement map](docs/REQUIREMENTS.md): where each part of the problem statement is met, and what is not
- [Limitations](docs/LIMITATIONS.md): what has not been reviewed or proven
- [AI core](docs/AI-CORE.md): how the model is instructed, limited and checked
- [Model benchmark](docs/BENCHMARK.md): how five AI models scored on this app, with [bar charts](docs/benchmark.html)
- [Engine notes](docs/ENGINE-NOTES.md): background on the rules engine

```
protocol2proof/study_drafts.py   rules engine, decisions and API
protocol2proof/ai_core.py        AI core; instructions and settings are in protocol2proof/ai/
protocol2proof/delivery.py       study package
protocol2proof/draft_whatif.py   proposed changes
protocol2proof/draft_rules.json  study rules and thresholds
web/home.html                    the one-screen app
```

## Test it

```bash
python -m unittest discover -s tests
node --test web/tests/*.test.mjs
```

## Limits

- Every output is a draft for human review. Nothing here is for clinical or regulatory use.
- **Independent expert review has not been done.** Agreement with the kit's library is not clinical validation. See the [full limitations](docs/LIMITATIONS.md).
- Reviewer names are typed in, not verified. Decisions last until the app stops unless `P2P_REVIEW_DB` names a file.
- Participant kit files are not in this repository and must not be committed.

## Public standards and credits

| Source | What Protocol2Proof uses it for |
| --- | --- |
| [CDISC COSMoS](https://github.com/cdisc-org/COSMoS#license) | Public Biomedical Concept and SDTM Dataset Specialization metadata for standards-reference checks. Content based on COSMoS is used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); its software license is separate (MIT). |
| [CDISC 360i: Pilot Study LZZT](https://github.com/cdisc-org/360i/tree/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/protocol/LZZT) | CDISC study-design metadata (CC BY 4.0) exercises the scoped USDM loader: 118 direct activity/encounter pairs, not sponsor form mappings. A blank annotated CRF and legacy SDTM Define were inspected separately as metadata-only reference artifacts. No patient records were used or redistributed. |
| [pharmaverse sdtm.oak: Path to Automation](https://pharmaverse.github.io/sdtm.oak/articles/study_sdtm_spec.html) | The documented **draft** column definitions informed our study-mapping worksheet. We did not run the R transformation engine or copy its example datasets. |
| [HL7 / CDISC Joint Mapping Implementation Guide: Laboratory, STU 1](https://hl7.org/fhir/uv/cdisc-mapping/STU1/lb.html) | Design reference for distinguishing SDTM LB mappings from laboratory transfers; our draft worksheet is not a conformant LAB message. |
| [CDISC Data Definition Engine](https://github.com/cdisc-org/data-definition-engine) / [360i](https://github.com/cdisc-org/360i) | Architectural prior art for metadata-driven CRFs and Define-XML. This is not a claim that DDE executed or endorsed this prototype. |

[Source versions, changes and use limits](docs/public-metadata-sources.md). Public standards checks are not expert-reviewed evidence that a mapping applies to a given study. No patient records or raw third-party datasets are included.
