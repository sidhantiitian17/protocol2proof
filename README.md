# Protocol2Proof

**NEST 3.0 · PS-03: AI-Powered Study Build from Digital Protocol to CRF and SDTM**

Protocol2Proof turns a digital clinical trial protocol into draft study specifications, and links every draft back to the protocol. It reuses the Global Library where it fits, creates new content where it does not, and leaves every decision to a person.

**Author:** Prashast ([@sidhantiitian17](https://github.com/sidhantiitian17))

![One screen traces a selected activity to its visits, endpoint, form and outputs](docs/images/trace.png)

*An invented practice study. Select anything to trace it both ways.*

**Contents:** [Results](#results-at-a-glance) · [Evaluation criteria](#how-it-answers-the-evaluation-criteria) · [Architecture](#how-it-works) · [Run it](#run-it) · [Deliverables](#deliverables) · [Benchmark](#ai-model-benchmark) · [Limits](#limits) · [Documents](#documents)

## Results at a glance

Measured on the participant kit: six studies, seven protocol versions.

| Result | Value |
| --- | --- |
| Drafts from one protocol | 10 workbooks, in about 2 to 12 seconds without AI |
| Form-by-visit cells that match the two sample Collation Lists, rules only | 283 of 295, with none extra |
| New fields given an SDTM target by AI | 516 of 516 |
| New fields given a CDASH variable by AI | 422 of 516; the rest stay `PENDING` |
| Edit checks whose test cases cover both outcomes, or give the calculated value, AI on | 1,717 of 1,717 |
| Eligibility texts over SDTM's 200 characters given a short form by AI, full text kept beside it | 16 of 16 |
| Automatic checks that ask for a fix, AI on | 0 in all seven versions |
| Hidden SDTM targets the best model named correctly | 98.1% of 162 |
| Time for a full AI build | 42 to 214 seconds for each version, with Claude Opus 5.6 |

"Given" does not mean "correct": a person still reviews each one. The rules were developed with both sample lists in view, so that match is not an independent score.

## How it answers the evaluation criteria

The guide (section 2.1) says a solution must address five questions.

| Question in the guide | What Protocol2Proof does | Evidence |
| --- | --- | --- |
| **1. Interpret the protocol** reliably and completely | Reads visits, windows, activities, conditions, endpoints and eligibility from USDM JSON. Refuses files with broken links. Compares the ICH M11 Word document with it | All seven versions load and build |
| **2. Match to the Global Library** and find gaps | Classes each match as Reused, Reused with modification or New, with a score and a reason. A need with no suitable form becomes a new form | 283 of 295 sample cells |
| **3. Create new content** in line with CDISC | Rules and AI propose CDASH variables, SDTM targets, codelists, edit checks and test cases. The app checks each AI suggestion and labels it | 516 of 516 new fields have an SDTM target |
| **4. Trace artifacts** and determine the impact of change | A clickable graph runs from protocol to output and back. Items that depend on a primary endpoint name it, and are flagged when it changes. Compares amendments and tries changes that are not in the protocol | About 900 to 1,300 lineage records for each version |
| **5. Present outcomes** for efficient review | One screen, one list of decisions, group approval of exact matches, team views and questions in plain language | Written answers cite their sources |

### Focus areas and scenarios

| Asked for | Where to see it |
| --- | --- |
| DTA that a person can review (2.3a) | Vendor tests panel, and the `Reader_View` sheet of the Data Transfer Agreement |
| Protocol-to-artifact lineage (2.3b) | Select any row on the main screen; the `Lineage` workbook |
| Minimal, modern interface (2.3c, 11) | The one-screen home page |
| CARD-501 amendment (10) | Open version 2.0 and tick **Changes since 1.0** |
| Hypothetical change (10) | **Try a change** shows affected outputs and teams, lists items to check again, then regenerates the drafts |
| Cross-study comparison (10) | **Compare studies** |
| Five team personas | **View as**: data manager, medical expert, central monitor, statistician, trial lead |
| People stay accountable (12) | Each acceptance, rejection or change is recorded; AI never approves anything |
| Settings in configuration (12) | `protocol2proof/draft_rules.json` and `protocol2proof/ai/` |

The [requirement map](docs/REQUIREMENTS.md) covers every section and says what is not done.

## How it works

```mermaid
flowchart LR
  P["Digital Protocol<br/>USDM JSON"] --> M["Rules match activities<br/>to library forms"]
  L["Global Library"] --> M
  M --> N["Rules and AI<br/>fill the gaps"]
  N --> C["Checks on every<br/>AI suggestion"]
  C --> R{"Person<br/>decides"}
  R --> O["Ten workbooks"]
  O --> G["Lineage, both ways"]
  A["Amendment or<br/>proposed change"] --> M
```

- **Rules first.** Matching gives the same result every time and needs no AI.
- **AI for the gaps.** When building drafts, the app asks the model only about gaps the rules leave. The model cannot use tools.
- **Everything checked.** Suggestions must fit a fixed format and pass checks against the library and CDISC naming. Values the library lacks are marked for checking.
- **Unknown stays unknown.** A value no one can support is `PENDING`, and listed in Open Items.

| Part | File |
| --- | --- |
| Rules engine, decisions and API | `protocol2proof/study_drafts.py` |
| AI core, instructions and settings | `protocol2proof/ai_core.py`, `protocol2proof/ai/` |
| Rule-based proposals for new forms | `protocol2proof/draft_proposals.py` |
| Study package | `protocol2proof/delivery.py` |
| Proposed changes | `protocol2proof/draft_whatif.py` |
| Main screen | `web/home.html`, `web/home.js`, `web/graph-model.js` |
| Tests | `tests/`, `web/tests/` |

Built with Python 3.12, FastAPI, openpyxl and plain JavaScript. There is no front-end build step.

## Run it

You need Python 3.12.

```bash
git clone https://github.com/sidhantiitian17/protocol2proof.git
cd protocol2proof
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m protocol2proof start --kit /absolute/path/to/kit.zip
```

Open http://127.0.0.1:8000. Leave out `--kit` to try it with invented practice studies.

### Turn on AI

AI is off by default. Add one of these to use a command-line tool you have already logged in to:

| Add to the command | Default model |
| --- | --- |
| `--ai claude` | Claude Sonnet 5.6 |
| `--ai codex` | GPT-6.3 Astra |
| `--ai antigravity` | Gemini Hydrogen |

Recommended: `--ai claude --ai-model claude-opus-5-6 --ai-cache ~/.cache/protocol2proof-ai`. The cache makes repeat builds fast.

With AI on, protocol excerpts and questions go to that provider. More in [the AI core](docs/AI-CORE.md).

### Test it

```bash
python -m unittest discover -s tests
node --test web/tests/*.test.mjs
```

987 Python tests and 90 JavaScript tests, plus browser, container and Define-XML schema checks on GitHub Actions.

## Deliverables

**More options → Download study package** gives one zip:

| Group | Workbook | Contents |
| --- | --- | --- |
| Build | eCRF Specification | Forms, fields and codelists, reused and new |
| Build | Collation List | Visits, windows and forms by visit, in the format of the sample lists |
| Build | Data Transfer Agreement | A plain-language reader view, then the full detail |
| Verify | Edit Check Specification | Library checks and study checks, with test cases for each outcome |
| Verify | Data Management Plan | Review items, risk indicators, limits and critical data |
| Verify | Report List | Data review reports |
| Standardise | CDASH Metadata | CDASH variable and SDTM target for each field, and proposals for new ones |
| Standardise | SDTM Metadata | Datasets, variables, codelists and trial design (TA, TE, TV, TI, TS) |
| Connect | Lineage | Source, protocol section, endpoints, library origin and change status of every component |
| Connect | Open Items | What still needs a person, automatic checks and recorded decisions |

## AI model benchmark

Five frontier models did the same tasks inside the app and were scored on the five questions above, weighted equally. The guide gives no weights.

![Overall scores of the five models](docs/images/benchmark-overall.png)

| Criterion | Claude Opus 5.6 | Claude Sonnet 5.6 | Gemini Hydrogen | GPT-6.3 Astra | GPT-6.2 Sol |
| --- | --- | --- | --- | --- | --- |
| **Overall** | **96.3%** | 95.6% | 94.8% | 93.6% | 93.5% |
| Interpret the protocol | 95.7% | 96.5% | 96.0% | 93.3% | 93.2% |
| Match and find gaps | 96.8% | 93.0% | 96.3% | 87.2% | 88.0% |
| Create new content | 89.0% | 88.5% | 81.8% | 87.4% | 88.0% |
| Trace and impact | 100.0% | 99.9% | 100.0% | 100.0% | 98.5% |
| Answer questions | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

- **Recommended:** Claude Opus 5.6. Its lead is small enough to be chance, because each model ran once.
- **Lower cost:** Claude Sonnet 5.6, within one point at half the list price per token.
- **Still to come:** Gemini Helium, whose run stopped at a usage limit.
- **Small or local models:** the problem statement does not ask for one, so none was tested.

<details>
<summary>Bar charts for each criterion</summary>

![Scores of the five models on each criterion](docs/images/benchmark-criteria.png)

</details>

[Full method, every measure and caveats](docs/BENCHMARK.md)

## Limits

- **Independent expert review has not been done.** Every output is a draft, and nothing here is for clinical or regulatory use.
- Agreement with the kit's library is not clinical validation.
- The best model decided 15 of 20 log forms correctly, so check each one.
- AI shortens eligibility text that is over SDTM's 200-character limit. The full text stays beside it, and a person must confirm the short form keeps its meaning. Without AI, the app flags these texts instead.
- Library review items are linked to primary endpoints only. The protocols do not say which secondary endpoints are key.
- A Word or PDF protocol alone usually cannot open a study. Use the USDM JSON.
- Reviewer names are typed in, not verified. Decisions last until the app stops unless `P2P_REVIEW_DB` names a file.
- Participant kit files are not in this repository and must not be committed.

[Full limitations](docs/LIMITATIONS.md)

## Documents

| Read this | For |
| --- | --- |
| [Demo script](docs/DEMO.md) | A five-minute walkthrough |
| [Requirement map](docs/REQUIREMENTS.md) | Each part of the problem statement and its status |
| [AI core](docs/AI-CORE.md) | How the model is instructed, limited and checked |
| [Benchmark](docs/BENCHMARK.md) | Method, scores and caveats |
| [Limitations](docs/LIMITATIONS.md) | What has not been reviewed or proven |
| [All documents](docs/README.md) | Engine, review and standards notes |

## Public standards and credits

| Source | What Protocol2Proof uses it for |
| --- | --- |
| [CDISC COSMoS](https://github.com/cdisc-org/COSMoS#license) | Public Biomedical Concept and SDTM Dataset Specialization metadata for standards-reference checks. Content based on COSMoS is used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); its software license is separate (MIT). |
| [CDISC 360i: Pilot Study LZZT](https://github.com/cdisc-org/360i/tree/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/protocol/LZZT) | CDISC study-design metadata (CC BY 4.0) exercises the scoped USDM loader: 118 direct activity/encounter pairs, not sponsor form mappings. A blank annotated CRF and legacy SDTM Define were inspected separately as metadata-only reference artifacts. No patient records were used or redistributed. |
| [pharmaverse sdtm.oak: Path to Automation](https://pharmaverse.github.io/sdtm.oak/articles/study_sdtm_spec.html) | The documented **draft** column definitions informed our study-mapping worksheet. We did not run the R transformation engine or copy its example datasets. |
| [HL7 / CDISC Joint Mapping Implementation Guide: Laboratory, STU 1](https://hl7.org/fhir/uv/cdisc-mapping/STU1/lb.html) | Design reference for distinguishing SDTM LB mappings from laboratory transfers; our draft worksheet is not a conformant LAB message. |
| [CDISC Data Definition Engine](https://github.com/cdisc-org/data-definition-engine) / [360i](https://github.com/cdisc-org/360i) | Architectural prior art for metadata-driven CRFs and Define-XML. This is not a claim that DDE executed or endorsed this prototype. |

[Source versions, changes and use limits](docs/public-metadata-sources.md). Public standards checks are not expert-reviewed evidence that a mapping applies to a given study. No patient records or raw third-party datasets are included.
