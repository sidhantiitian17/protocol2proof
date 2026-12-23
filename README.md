# Protocol2Proof

**NEST 3.0 · PS-03: AI-Powered Study Build from Digital Protocol to CRF and SDTM**

Protocol2Proof turns a digital clinical trial protocol into draft study specifications, and links every draft back to the protocol. It reuses the Global Library where it fits, creates new content where it does not, and leaves every decision to a person.

**Author:** Prashast ([@sidhantiitian17](https://github.com/sidhantiitian17))

![One screen traces a selected activity to its visits, endpoint, form and outputs](docs/images/trace.png)

*An invented practice study. Select anything to trace it both ways. For more detail, choose **••• → Full workspace → Planning & lineage**.*

## At a glance

- **Problem:** teams rebuild eCRFs, checks and CDISC metadata by hand for each study, then hunt for what to change when the protocol is amended.
- **Solution:** rules match the protocol to the Global Library first. AI fills only the gaps, every suggestion is checked, and a person decides.
- **Reuse:** across seven protocol versions, 1,002 of the 1,518 drafted fields come straight from the library. The other 516 are new, and each has a proposed SDTM target.
- **Agreement with the samples:** 291 of 295 cells in the two sample Collation Lists match, with none extra. The rules were developed with these lists in view.
- **AI accuracy:** the recommended model named 97.2% of 162 hidden SDTM targets correctly. Copying the nearest library field gets 37.0%.
- **Main limit:** no clinical or CDISC expert has reviewed the drafts yet, and no study passes CDISC CORE.

## Judge quick start: two commands after cloning

Use Python 3.12 and run these commands from the repository folder (Windows: `py -3.12` may replace `python`). The first command creates an isolated virtual environment, installs the pinned dependencies and creates **.env** without overwriting an existing file.

```sh
python judge_setup.py
python judge_setup.py start
```

If port 8000 is busy, use `python judge_setup.py start --port 8001` and open <http://127.0.0.1:8001/>. The server stays on your own computer.

**For free offline review**, leave the generated file unchanged. Open **http://127.0.0.1:8000/** to explore two invented demo studies and export draft workbooks. **For AI**, pause between the two commands and edit `.env` in your text editor:

| Setting | What to enter |
| --- | --- |
| `P2P_PROVIDER` | `openai`, `anthropic`, or `google` |
| `P2P_MODEL` | An exact structured-output-capable model ID enabled for your API account: [OpenAI models](https://developers.openai.com/api/docs/models), [Anthropic models](https://platform.claude.com/docs/en/about-claude/models/overview), or [Gemini models](https://ai.google.dev/gemini-api/docs/models). |
| `P2P_API_KEY` | Your own key for that provider. Never enter it in the browser, terminal command, or submission. |
| `P2P_SEND_EXCERPTS` | `yes` to allow the selected provider to receive questions and study excerpts during AI actions. |

**Try it:** open a demo study, expand **Ask**, and ask which forms are collected at a listed visit. Check the provider name and cited sources. Unsupported answers fall back to source excerpts. **Build with AI** sends multiple calls and may cost more. Starting the app does not contact the provider. For a free key, use `google` and `gemini-3.5-flash-lite` with a key from [Google AI Studio](https://aistudio.google.com/apikey). To test your key first, run `python judge_setup.py check`. It sends one question about an invented study and names the cause if the call fails. If the first AI action fails, check API billing, key permissions, model spelling and structured-output support. Stop with Ctrl+C and restart after editing `.env`.

For an **authorized illustrative kit only**, use `python judge_setup.py start --kit "path/to/sample.zip" --allow-model-egress`. This permits questions, protocol/library excerpts and task inputs from the selected kit to go to the selected provider; its retention policies apply. Never send patient or sponsor-confidential information. For private data use `python judge_setup.py start --kit "path/to/kit.zip" --offline`. Direct API is not enabled for newly uploaded studies. Existing logged-in CLI and local-model modes are described [below](#model-choice-and-setup). **Live API test, 23 December 2026:** with a free Gemini key and `gemini-3.5-flash-lite`, the app gave correct cited answers to two questions about the invented study, declined one the protocol does not answer, and finished **Build with AI**. The free tier is sometimes busy, so the app tries again twice. On the same day `gemini-3.8-flash` did not respond. OpenAI and Anthropic direct calls are tested only with simulated replies. The direct API is not part of the model benchmark. Suggestions are not clinical approval.

**Contents:** [Judging criteria](#how-it-meets-the-judging-criteria) · [Approach and methodology](#approach-and-methodology) · [Model choice and setup](#model-choice-and-setup) · [Model training and evaluation](#model-training-and-evaluation) · [Results and visualisations](#results-and-visualisations) · [Challenges and next steps](#challenges-and-next-steps) · [Run it](#run-it) · [Documents](#documents)

## How it meets the judging criteria

| Criterion | Our answer | See |
| --- | --- | --- |
| **Problem understanding and solution design** | All five questions in the guide, seven protocol versions and every requested deliverable are covered | [Five questions](#how-it-answers-the-evaluation-criteria), [requirement map](docs/REQUIREMENTS.md) |
| **Approach and methodology** | Rules before AI, fixed answer keys, and paired tests on the same items | [Approach](#approach-and-methodology), [evaluation strategy](docs/EVALUATION.md) |
| **Feasibility and practical application** | Runs on a laptop with Python 3.12. Matching needs no AI or internet. Outputs are Excel workbooks | [Run it](#run-it) |
| **Quality, clarity and depth of presentation** | One main screen, a plain-language DTA view and a five-minute demo | [Demo script](docs/DEMO.md) |
| **Originality** | The model never decides. It sees only the gaps the rules leave, and its answers are checked for changed units, reversed meanings and dropped conditions before anyone reads them | [What the app refuses](#what-the-app-refuses-from-a-model) |
| **Problem-solution fit** | Each draft item names its protocol source or is marked study-wide. A changed protocol shows what is affected and regenerates the drafts for review | **Changes since 1.0** and **Try a change** in the app |
| **Impact potential** | Reuse and automatic impact checks could shorten study build and amendment work. **We have not measured time saved** | [Next steps](#challenges-and-next-steps) |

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

**Historical model comparison (v0.31 replay): Claude Opus 5.6 had the highest recorded composite.** It led four of the five other cloud models on the same test items. The comparison selected the leader after seeing the scores, so it is exploratory. The fifth, Gemini Helium, is too close to separate and is a sound alternative. Claude Sonnet 5.6 costs half as much per token and scored 94.3%. Matching to the library needs no AI at all.

| Add to the start command | Default model | Where excerpts go |
| --- | --- | --- |
| `--ai claude` | Claude Sonnet 5.6 | Anthropic |
| `--ai codex` | GPT-6.3 Astra | OpenAI |
| `--ai antigravity` | Gemini Hydrogen | Google |
| `--ai local` | MedGemma 2 4B | Nowhere: a model server on this computer |

Every model gets the same [instructions](protocol2proof/ai/INSTRUCTIONS.md) and fixed answer formats, and none can use tools. [More on the AI core](docs/AI-CORE.md). [Subsequent answer-guard repair and synthetic evidence](docs/ANSWER-GUARD-REPAIR.md).

### Historical answer-guard stress test (v0.31)

These recorded results predate the subsequent source-binding repair. The saved raw responses are not in the repository, so the repaired guard has **not** been rescored on them. The table is historical evidence, not a current-release safety rate.

| Refused | Example | Caught in our test |
| --- | --- | --- |
| A changed unit or time point | "Day 8" where the source says "Week 8" | 185 of 185 |
| The opposite meaning | "are eligible" where the source says "are not eligible" | 225 of 228 |
| One fact swapped for another real one | The dose, visit or number of a different item | 4,919 of 4,928 |
| A short eligibility text that drops a condition | Leaving out "unless due to bone metastases" | Both cases in an earlier release |
| A CDASH variable that cannot collect the SDTM target | `AETERM` for `VS.VSORRES` | All 7,264 shuffled pairs |

We made these errors by altering answers the models had given. The same checks also refused 38 of 271 correct sentences, because we prefer losing a true sentence to showing a false one. They were tuned on these answers, so [expect lower results on new text](docs/EVALUATION.md#layer-2-safety-of-answers). A refused value stays open for a person. Answers are also refused when they contain a made-up name, such as a hospital its sources never mention.

## Model training and evaluation

**We did not train or fine-tune any model.** All of them are used as released. What we developed is the rules, the instructions and the checks around the model.

Each question in the guide has its own test, with an answer key taken from the kit or the rules:

| Question | How we test the models | Measure |
| --- | --- | --- |
| **1. Interpret** the protocol | Read the Word visit schedule. Link endpoints to activities | F1: penalises extra and missed items |
| **2. Match** the library, find gaps | Choose library forms. Spot activities that need a new one | F1, beside the rules |
| **3. Create** CDISC content | Name the SDTM and CDASH variables of hidden library fields. Decide log forms. Write test cases | Exact match or every outcome covered |
| **4. Trace** and impact | Find what the CARD-501 amendment changed. List what a proposed change affects | F1 |
| **5. Present** for review | Answer 24 reviewer questions, 4 of which have no answer | Right in meaning, or declined |

- **Fair:** every model gets the same tasks, instructions and limits, all fixed before scoring. The five questions count equally, because the guide gives no weights.
- **No model marks another model.** Keys and grading rules are fixed, so no model can favour its own style.
- **Meaning, not keywords:** the right number in the wrong unit fails, and so does an answer that denies the fact. This replaced an earlier keyword grader, and every model was scored again.
- **Same items:** models are compared item by item, with a correction for making several comparisons.
- **Beyond the model:** we also test the app's safety checks and the finished workbooks. Expert review is designed, with a scoring sheet, but **not done**.
- **Development data:** the two sample Collation Lists and some library fields were used while building. The 162 hidden targets were not.
- **Historical v0.31 replay, not the current repaired guard.** On 23 December 2026 the saved answers were graded with the v0.31 rules, without calling a model. No corresponding replay has been performed after the subsequent source-binding repair. We changed the answer check and the question grader after seeing these answers, so treat the question scores as development results. [Old and new scores](docs/BENCHMARK.md#what-changed-in-v031)
- **Runs:** six cloud models, four of them twice. The two GPT models have one full run each, because the Codex plan reached its usage limit.

[Evaluation strategy and failure analysis](docs/EVALUATION.md) · [All scores and caveats](docs/BENCHMARK.md)

## Results and visualisations

### AI models (historical v0.31 replay)

These numbers describe the frozen development benchmark and are not scores for the repaired guard. No new model inference was run.

![Overall scores by model](docs/images/benchmark-overall.png)

| Criterion | Claude Opus 5.6 | Gemini Helium | Gemini Hydrogen | Claude Sonnet 5.6 | GPT-6.3 Astra | GPT-6.2 Sol |
| --- | --- | --- | --- | --- | --- | --- |
| **Overall** | **96.4%** | **96.0%** | **94.4%** | **94.3%** | **94.1%** | **89.8%** |
| Interpret the protocol | 94.4% | 96.1% | 95.5% | 95.7% | 94.2% | 93.6% |
| Match and find gaps | 97.1% | 95.5% | 94.4% | 90.3% | 91.9% | 88.9% |
| Create new content | 90.4% | 88.3% | 81.9% | 87.7% | 88.5% | 87.2% |
| Trace and impact | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Answer questions | 100.0% | 100.0% | 100.0% | 97.9% | 95.8% | 79.2% |

![Points behind the top model, with 95% ranges](docs/images/benchmark-difference.png)

- **Opus and Helium were not distinguished in this sample.** Opus is ahead of the other four by 2.0 to 6.6 points on the same items.
- **The order does not hang on our weights.** Under 5,000 random weightings, Opus comes first in 78% and Helium in 22%. No other model does.
- **Four of the 11 tests are too easy to separate models.** All six cloud models score 99% or more on them, including both change tests.
- **Naming the SDTM variable:** 98.5% for the best model on 162 hidden targets, against 37.0% for copying the most similar library field.
- **Weakest for every model:** deciding whether a new form is a log form, at most 15 of 20.
- **Answer questions:** in the reported v0.31 saved-answer replay, missed questions were correct answers the evidence check withheld. Independent synthetic tests later found unsupported statements could pass; this is not a general guarantee. That costs GPT-6.2 Sol most.

<details>
<summary>Bar charts for each criterion</summary>

![Scores on each criterion](docs/images/benchmark-criteria.png)

</details>

### Two small offline models

![MedGemma 2 and MedGemma 1.5 against the cloud models on four measures](docs/images/benchmark-local.png)

Both models ran on a laptop with nothing sent out, on four of the 11 tests.

- **MedGemma 2 4B, two runs:** it answered 21 and 20 of 24 questions correctly, named 105 and 104 of 162 SDTM targets and 6 and 4 of 66 CDASH variables, and decided 7 and 9 of 20 log forms.
- **MedGemma 1.5 4B, one run:** it answered 10 of 24 questions correctly, named 18 of 162 SDTM targets and 0 of 66 CDASH variables, and decided 8 of 20 log forms.

The problem statement does not ask for a local model. **If nothing may leave the computer, use MedGemma 2**, for SDTM suggestions and questions only, with every suggestion checked.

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
| Eligibility texts over 200 characters given a short form that passes the checks | 4 of 16. The other 12 state alternatives ("or"), which the app no longer shortens. They stay open for a person |
| Automatic checks that ask for a fix | 5, all for those 12 long texts |

"Given" does not mean "correct": a person still reviews each one.

### CDISC CORE

We ran the CORE rule engine on each study's draft trial design. The reports are consistent, but **no study passes yet**: 10 or 11 of the 146 rules that applied have findings. Most need data a protocol cannot give, such as subject records. The engine does find a planted error in a separate control. This is not full study conformance. [Every finding and its cause](docs/CORE.md).

## Challenges and next steps

| Challenge | What we did | Next step |
| --- | --- | --- |
| **No independent expert review** | Every output is a labelled draft | Two reviewers score one study with the [prepared sheet](docs/EVALUATION.md#layer-4-expert-judgement-not-done) |
| Exports lost detail | An unstated window was written as 0, conditional visits as a plain X, source IDs were left out, and AI wording could look like an amendment change. All fixed and tested | Agree with a sponsor how a blank window should look |
| Four tests are too easy to separate the cloud models | Reported this, and compared models on the other seven | Write harder change and question tests, and run every model again |
| Impact is not measured | Nothing claimed | Time a reviewer with a draft and without one |
| Fluent but wrong AI text | Added the checks above. They also hold back some correct answers | Collect real reviewer corrections as test cases |
| Log forms | The best models get 15 of 20 right, so each one waits for a person | Ask for a log-form rule in the library |
| CORE findings | Fixed a blank inclusion or exclusion category and uneven code lengths that CORE revealed | Add Define-XML and the remaining trial summary values |
| Word and PDF protocols | A Word file is compared with its USDM JSON | Build a study from the document alone |

**Counts between v0.24 and now.** An audit reported 138 fewer fields and 1 fewer occurrence. We could not reproduce this: without AI, both releases give 1,480 fields and 1,154 occurrences. The study package did leave out the occurrence table, which is now included.

Also keep in mind:

- Nothing here is for clinical or regulatory use.
- Reviewer names are typed in, not verified. A separate [shared service](docs/SHARED-SYNTHETIC.md) adds sign-in and roles, but it is not 21 CFR Part 11 compliant. [What is still needed](docs/DEMO.md). Decisions last until the app stops unless `P2P_REVIEW_DB` names a file.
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

Run the full suites against the checked-out revision and inspect GitHub Actions for its exact commit. Historical v0.31 reported 1,090 Python tests and 90 JavaScript tests; local skips and new regression counts are reported separately.

<details>
<summary>Where things are in the code</summary>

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

</details>

Built with Python 3.12, FastAPI, openpyxl and plain JavaScript. There is no front-end build step.

## Documents

| Read this | For |
| --- | --- |
| [Demo script](docs/DEMO.md) | A five-minute walkthrough |
| [Requirement map](docs/REQUIREMENTS.md) | Each part of the problem statement and its status |
| [AI core](docs/AI-CORE.md) | How the model is instructed, limited and checked |
| [Evaluation strategy](docs/EVALUATION.md) | How models and answers are judged, and how they fail |
| [Benchmark](docs/BENCHMARK.md) | Method, scores and caveats |
| [CDISC CORE checks](docs/CORE.md) | What the rule engine found, by study |
| [Limitations](docs/LIMITATIONS.md) | What has not been reviewed or proven |
| [All documents](docs/README.md) | Engine, review and standards notes |

## Public standards and credits

- **[CDISC COSMoS](https://github.com/cdisc-org/COSMoS#license):** public concept and SDTM metadata for standards checks. Content used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); its software is MIT.
- **[CDISC 360i pilot study LZZT](https://github.com/cdisc-org/360i/tree/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/protocol/LZZT):** study-design metadata (CC BY 4.0) that tests the USDM loader.
- **Design references only:** [pharmaverse sdtm.oak](https://pharmaverse.github.io/sdtm.oak/articles/study_sdtm_spec.html), the [HL7 / CDISC laboratory mapping guide](https://hl7.org/fhir/uv/cdisc-mapping/STU1/lb.html) and the [CDISC Data Definition Engine](https://github.com/cdisc-org/data-definition-engine). None of them has endorsed this prototype.

No patient records or raw third-party datasets are included. [Versions, changes and use limits](docs/public-metadata-sources.md)
