# Protocol2Proof

**NEST 3.0 · PS-03: AI-Powered Study Build from Digital Protocol to CRF and SDTM**

Protocol2Proof turns a digital clinical trial protocol into draft study specifications, and links every draft back to the protocol. It reuses the Global Library where it fits, creates new content where it does not, and leaves every decision to a person.

**Author:** Prashast ([@sidhantiitian17](https://github.com/sidhantiitian17))

![One screen traces a selected activity to its visits, endpoint, form and outputs](docs/images/trace.png)

*An invented practice study. Select anything to trace it both ways.*

**Contents:** [Approach and methodology](#approach-and-methodology) · [Model choice and setup](#model-choice-and-setup) · [Model training and evaluation](#model-training-and-evaluation) · [Results and visualisations](#results-and-visualisations) · [Challenges and next steps](#challenges-and-next-steps) · [Run it](#run-it) · [Documents](#documents)

## Approach and methodology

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

### How it answers the evaluation criteria

The guide (section 2.1) says a solution must address five questions.

| Question in the guide | What Protocol2Proof does | Evidence |
| --- | --- | --- |
| **1. Interpret the protocol** reliably and completely | Reads visits, windows, activities, conditions, endpoints and eligibility from USDM JSON. Refuses files with broken links. Compares the ICH M11 Word document with it | All seven versions load and build |
| **2. Match to the Global Library** and find gaps | Classes each match as Reused, Reused with modification or New, with a score and a reason. A need with no suitable form becomes a new form | 291 of 295 sample cells with AI on |
| **3. Create new content** in line with CDISC | Rules and AI propose CDASH variables, SDTM targets, codelists, edit checks and test cases. The app checks each AI suggestion and labels it, and refuses ones that fail | 516 of 516 new fields have an SDTM target |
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

### What you get

**More options → Download study package** gives one zip:

| Group | Workbook | Contents |
| --- | --- | --- |
| Build | eCRF Specification | Forms, fields and codelists, reused and new |
| Build | Collation List | Visits, windows and forms by visit, in the format of the sample lists. Conditional cells say so, and an `Occurrences` sheet keeps the exact source IDs |
| Build | Data Transfer Agreement | A plain-language reader view, then the full detail |
| Verify | Edit Check Specification | Library checks and study checks, with test cases for each outcome |
| Verify | Data Management Plan | Review items, risk indicators, limits and critical data |
| Verify | Report List | Data review reports |
| Standardise | CDASH Metadata | CDASH variable and SDTM target for each field, and proposals for new ones |
| Standardise | SDTM Metadata | Datasets, variables, codelists and trial design (TA, TE, TV, TI, TS) |
| Connect | Lineage | Source, protocol section, endpoints, library origin and change status of every component, and a map from short IDs to source IDs |
| Connect | Open Items | What still needs a person, automatic checks and recorded decisions |

The Collation List never fills in a missing window: if the protocol gives none, the cell is blank and `Window Source` says why. The two sample lists write 0 there, so those cells differ on purpose.

## Model choice and setup

**Use Claude Opus 5.6.** It scored highest of the six cloud models we tested, though its lead over Gemini Helium is small enough to be chance. Claude Sonnet 5.6 costs half as much per token and scored 94.8%. Matching to the library needs no AI at all.

| Add to the start command | Default model | Where excerpts go |
| --- | --- | --- |
| `--ai claude` | Claude Sonnet 5.6 | Anthropic |
| `--ai codex` | GPT-6.3 Astra | OpenAI |
| `--ai antigravity` | Gemini Hydrogen | Google |
| `--ai local` | MedGemma 2 4B | Nowhere: a model server on this computer |

Every model gets the same [instructions](protocol2proof/ai/INSTRUCTIONS.md) and fixed answer formats, and none can use tools. [More on the AI core](docs/AI-CORE.md).

### What the app refuses from a model

| Refused | Example | Caught in our test |
| --- | --- | --- |
| A changed unit or time point | "Day 8" where the source says "Week 8" | 185 of 185 |
| The opposite meaning | "are eligible" where the source says "are not eligible" | 224 of 228 |
| A short eligibility text that drops a condition | Leaving out "unless due to bone metastases" | Both cases in our last release |
| A CDASH variable that cannot collect the SDTM target | `AETERM` for `VS.VSORRES` | All 7,264 shuffled pairs |

We made these errors by altering answers the models had given. The same checks wrongly refused 3 of 271 correct sentences. A refused value stays open for a person. Answers are also refused when they contain a made-up name, such as a hospital its sources never mention.

## Model training and evaluation

**We did not train or fine-tune any model.** All of them are used as released. What we developed is the rules, the instructions and the checks around the model.

- **Development data:** the two sample Collation Lists, and library fields used while writing the instructions. Agreement with the sample lists is therefore not an independent score.
- **Test data:** 162 hidden SDTM targets not used while writing the instructions, 24 questions, 20 log-form decisions, and visit schedules, endpoints and changes from the kit. The test items were fixed before any model was scored.
- **Scoring:** five criteria from section 2.1 of the guide, weighted equally because the guide gives no weights.
- **Answers are graded on meaning.** An answer must state the right fact about the right thing, in the right unit, without denying it. Our first grader only looked for expected numbers and words, so we replaced it and scored every model again.
- **Runs:** six cloud models, four of them twice. The two GPT models have one full run each, because the Codex plan reached its usage limit.

[Full method, every measure and caveats](docs/BENCHMARK.md)

## Results and visualisations

### AI models

![Overall scores by model](docs/images/benchmark-overall.png)

| Criterion | Claude Opus 5.6 | Gemini Helium | GPT-6.3 Astra | Claude Sonnet 5.6 | Gemini Hydrogen | GPT-6.2 Sol |
| --- | --- | --- | --- | --- | --- | --- |
| **Overall** | **96.4%** | **96.0%** | **94.9%** | **94.8%** | **94.4%** | **93.9%** |
| Interpret the protocol | 94.4% | 96.1% | 94.2% | 95.7% | 95.5% | 93.6% |
| Match and find gaps | 97.1% | 95.5% | 91.9% | 90.3% | 94.4% | 88.9% |
| Create new content | 90.4% | 88.3% | 88.5% | 87.7% | 81.9% | 87.2% |
| Trace and impact | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Answer questions | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

- **The top two are too close to separate.** Repeat runs of the same model differed by at most 0.4 points.
- **Naming the SDTM variable:** 98.5% for the best model on 162 hidden targets, against 37.0% for copying the most similar library field.
- **Weakest for every model:** deciding whether a new form is a log form, at most 15 of 20.

<details>
<summary>Bar charts for each criterion</summary>

![Scores on each criterion](docs/images/benchmark-criteria.png)

</details>

### A small offline model

![MedGemma against the cloud models on four measures](docs/images/benchmark-local.png)

MedGemma 2 4B ran on a laptop with nothing sent out. Over two runs it answered 20 of 24 questions correctly, named 105 and 104 of 162 SDTM targets and 6 and 4 of 66 CDASH variables, and decided 7 and 9 of 20 log forms. The problem statement does not ask for a local model. **If nothing may leave the computer, this is the one to use**, for SDTM suggestions and questions only, with every suggestion checked.

### The study drafts

Measured on the participant kit: six studies, seven protocol versions, with Claude Opus 5.6 filling the gaps.

| Result | Value |
| --- | --- |
| Study packages | 7 of 7, 10 Excel workbooks each. All 70 reopen |
| Reviewed downloads blocked until a person approves | 7 of 7 |
| Form-by-visit cells that match the two sample Collation Lists | 291 of 295 with AI, 283 with rules only. None extra |
| Activity occurrences with their source IDs | 1,154 of 1,154 |
| New fields with an SDTM target | 516 of 516 |
| New fields with a CDASH variable | 420 of 516. The rest stay `PENDING` |
| Edit checks with test cases for both outcomes, or the calculated value | 1,717 of 1,717 |
| Eligibility texts over 200 characters given a short form that passes the checks | 16 of 16 |
| Automatic checks that ask for a fix | 0 |

"Given" does not mean "correct": a person still reviews each one.

### CDISC CORE

We ran the CORE rule engine on each study's draft trial design. The reports are complete and consistent, and **no study passes yet**: 10 or 11 of the 146 rules that applied have findings. Most need data a protocol cannot give, such as subject records and a Define-XML file. An invented control with a planted error is measured separately, and the engine finds that error. This is not full study conformance. [Every finding and its cause](docs/CORE.md).

## Challenges and next steps

| Challenge | What we did | Next step |
| --- | --- | --- |
| **No independent expert review** | Every output is a labelled draft | A clinical data manager and a CDISC expert review one study |
| Exports lost detail | An unstated window was written as 0, conditional visits as a plain X, source IDs were left out, and AI wording could look like an amendment change. All fixed and tested | Agree with a sponsor how a blank window should look |
| Fluent but wrong AI text | Added the checks above | Collect real reviewer corrections as test cases |
| Log forms | The best models get 15 of 20 right, so each one waits for a person | Ask for a log-form rule in the library |
| CORE findings | Fixed a blank inclusion or exclusion category and uneven code lengths that CORE revealed | Add Define-XML and the remaining trial summary values |
| Word and PDF protocols | A Word file is compared with its USDM JSON | Build a study from the document alone |

**Counts between v0.24 and now.** An audit reported 138 fewer fields and 1 fewer occurrence. We could not reproduce this. Drafting all seven versions with both releases, without AI, gives the same 1,480 fields and 1,154 occurrences for each. The study package did leave out the occurrence table, so anyone counting from the package would have found fewer. It is now included.

Also keep in mind:

- Nothing here is for clinical or regulatory use.
- Reviewer names are typed in, not verified. Decisions last until the app stops unless `P2P_REVIEW_DB` names a file.
- Library review items are linked to primary endpoints only.
- Participant kit files are not in this repository and must not be committed.

[Full limitations](docs/LIMITATIONS.md)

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

AI is off by default. To turn it on, log in to one of the command-line tools above and add, for example, `--ai claude --ai-model claude-opus-5-6 --ai-cache ~/.cache/protocol2proof-ai`. The cache makes repeat builds fast.

### Test it

```bash
python -m unittest discover -s tests
node --test web/tests/*.test.mjs
```

1,022 Python tests and 90 JavaScript tests, plus browser, container and Define-XML schema checks on GitHub Actions.

### Where things are

| Part | File |
| --- | --- |
| Rules engine, decisions and API | `protocol2proof/study_drafts.py` |
| AI core, instructions and settings | `protocol2proof/ai_core.py`, `protocol2proof/ai/` |
| Rule-based proposals for new forms | `protocol2proof/draft_proposals.py` |
| Checks on AI text | `protocol2proof/ai_guard.py` |
| Study package | `protocol2proof/delivery.py` |
| CORE runs | `protocol2proof/core_study.py` |
| Proposed changes | `protocol2proof/draft_whatif.py` |
| Main screen | `web/home.html`, `web/home.js`, `web/graph-model.js` |
| Tests | `tests/`, `web/tests/` |

Built with Python 3.12, FastAPI, openpyxl and plain JavaScript. There is no front-end build step.

## Documents

| Read this | For |
| --- | --- |
| [Demo script](docs/DEMO.md) | A five-minute walkthrough |
| [Requirement map](docs/REQUIREMENTS.md) | Each part of the problem statement and its status |
| [AI core](docs/AI-CORE.md) | How the model is instructed, limited and checked |
| [Benchmark](docs/BENCHMARK.md) | Method, scores and caveats |
| [CDISC CORE checks](docs/CORE.md) | What the rule engine found, by study |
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
