# Protocol2Proof

**Evidence-linked clinical study build and review workspace**

NEST 3.0 · PS-03 — AI-Powered Study Build from Digital Protocol to CRF and SDTM

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Frontend](https://img.shields.io/badge/Frontend-Vanilla%20JavaScript-F7DF1E?logo=javascript&logoColor=black)
![Status](https://img.shields.io/badge/Status-Draft--only%20prototype-orange)

Protocol2Proof converts a structured clinical study protocol into evidence-linked draft electronic case report forms (eCRFs), study specifications and CDISC metadata. It prioritizes deterministic reuse of an existing Global Library, proposes new content for gaps, and exposes every material decision for human review.

**Author:** Prashast ([@sidhantiitian17](https://github.com/sidhantiitian17))

> [!IMPORTANT]
> This is an engineering prototype for synthetic or explicitly authorized illustrative data, not a validated clinical, regulatory, or production system. No independent clinical/CDISC expert review has been completed; no tested study passes CDISC CORE. Human review remains mandatory.

![Evidence-linked study workspace using a synthetic protocol](docs/images/trace.png)

## Contents

- [Overview and capabilities](#overview-and-capabilities)
- [Quick start](#quick-start)
- [System architecture](#system-architecture)
- [Study build workflow](#study-build-workflow)
- [Engineering design and API](#engineering-design-and-api)
- [Judging criteria and deliverables](#how-it-meets-the-judging-criteria)
- [AI configuration and safeguards](#model-choice-and-setup)
- [Evaluation and results](#model-training-and-evaluation)
- [Limitations and readiness](#challenges-and-next-steps)
- [Development and documentation](#development-and-documentation)

## Overview and capabilities

Clinical study teams repeatedly reconstruct eCRFs, validation checks, data transfer specifications and standards metadata from protocols. Amendments compound that effort by requiring reviewers to identify affected artifacts and decisions. Protocol2Proof makes this a reproducible, traceable draft-build process.

| Capability | Implementation |
|---|---|
| Protocol ingestion | USDM JSON normalization and source integrity checks; optional ICH M11 Word reconciliation |
| Library-first matching | Reused, Reused with modification, and New candidates with their evidence and reasoning |
| Controlled AI augmentation | Optional structured suggestions for unresolved fields and checks; validation and abstention |
| Human review | Version-specific decisions, explicit exceptions, and reviewed-export gates |
| Bidirectional lineage | Protocol sources, activities, visits, endpoints, forms and downstream artifacts |
| Amendment analysis | Semantic comparison, impacted output rows, review invalidation and hypothetical changes |
| Delivery | Ten Excel workbooks in a study-package ZIP; unresolved values remain visible |

### Reported evidence at a glance

| Metric | Recorded result |
|---|---:|
| Library-reused draft fields across seven protocol versions | 1,002 / 1,518 |
| New fields with proposed SDTM targets | 516 / 516 |
| Sample collation agreement (rules developed with samples in view) | 291 / 295 cells |
| Recommended model on hidden SDTM targets (historical evaluation) | 97.2% of 162 |
| Nearest-library-field baseline | 37.0% |
| Study packages reopened | 70 / 70 workbooks |

These are historical development results, not independent clinical validation. The v0.31 answer-guard benchmark has not been replayed against the repaired v0.32 guard. See [evaluation](docs/EVALUATION.md) and [repair evidence](docs/ANSWER-GUARD-REPAIR.md).

## Quick start

**Prerequisites:** Git, Python 3.12, and network access for initial dependency installation. Node.js is needed only for JavaScript tests. No frontend build or database service is required.

### Windows (PowerShell)

If Python 3.12 is not installed, install it first and reopen the terminal:

```powershell
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
```

```powershell
git clone https://github.com/sidhantiitian17/protocol2proof.git
cd protocol2proof
py -3.12 judge_setup.py
py -3.12 judge_setup.py start --offline
```

### macOS / Linux

```bash
git clone https://github.com/sidhantiitian17/protocol2proof.git
cd protocol2proof
python3.12 judge_setup.py
python3.12 judge_setup.py start --offline
```

Open **http://127.0.0.1:8000/**. The setup script creates a local virtual environment, installs pinned dependencies and creates `.env` without overwriting it. Offline mode uses fictional data and does not require an API key. Stop the server with Ctrl+C.

If port 8000 is occupied, append `--port 8001` to the start command and use that port in the browser.

### Authorized sample data and optional AI

To enable AI, omit `--offline` when starting, and edit `.env` in your text editor:

| Setting | What to enter |
| --- | --- |
| `P2P_PROVIDER` | `openai`, `anthropic`, or `google` |
| `P2P_MODEL` | An exact structured-output-capable model ID enabled for your API account: [OpenAI models](https://developers.openai.com/api/docs/models), [Anthropic models](https://platform.claude.com/docs/en/about-claude/models/overview), or [Gemini models](https://ai.google.dev/gemini-api/docs/models). |
| `P2P_API_KEY` | Your own key for that provider. Never enter it in the browser, terminal command, or submission. |
| `P2P_SEND_EXCERPTS` | `yes` to allow the selected provider to receive questions and study excerpts during AI actions. |

**Try it:** open a demo study, expand **Ask**, and ask which forms are collected at a listed visit. Check the provider name and cited sources. Unsupported answers fall back to source excerpts. **Build with AI** sends multiple calls and may cost more. Starting the app does not contact the provider. For a free key, use `google` and `gemini-3.5-flash-lite` with a key from [Google AI Studio](https://aistudio.google.com/apikey). To test your key first, run `python judge_setup.py check`. It sends one question about an invented study and names the cause if the call fails. If the first AI action fails, check API billing, key permissions, model spelling and structured-output support. Stop with Ctrl+C and restart after editing `.env`.

For an **authorized illustrative kit only**, use `python judge_setup.py start --kit "path/to/sample.zip" --allow-model-egress`. This permits questions, protocol/library excerpts and task inputs from the selected kit to go to the selected provider; its retention policies apply. Never send patient or sponsor-confidential information. For private data use `python judge_setup.py start --kit "path/to/kit.zip" --offline`. Direct API is not enabled for newly uploaded studies. Existing logged-in CLI and local-model modes are described [below](#model-choice-and-setup). **Live API test, 23 December 2026:** with a free Gemini key and `gemini-3.5-flash-lite`, the app gave correct cited answers to two questions about the invented study, declined one the protocol does not answer, and finished **Build with AI**. The free tier is sometimes busy, so the app tries again twice. On the same day `gemini-3.8-flash` did not respond. OpenAI and Anthropic direct calls are tested only with simulated replies. The direct API is not part of the model benchmark. Suggestions are not clinical approval.

## System architecture

```mermaid
flowchart LR
    U["Reviewer"] --> UI["Browser UI · HTML / JS"]
    UI --> API["FastAPI · local loopback"]
    subgraph Engine["Python study engine"]
        CAT["StudyCatalog"]
        STRICT["Strict compiler"]
        DESK["DraftDesk"]
        RULE["Library-first matching"]
        CORE["Optional AI Core"]
        GATE["Validation and review"]
        TRACE["Lineage and amendments"]
        EXPORT["Workbook delivery"]
        CAT --> STRICT
        CAT --> DESK
        DESK --> RULE --> GATE
        RULE --> CORE --> GATE
        GATE --> TRACE
        GATE --> EXPORT
    end
    API --> CAT
    API --> DESK
    DATA["USDM JSON / M11 / library"] --> CAT
    DB[("SQLite review events")] <--> DESK
    CORE -.->|"only if enabled and permitted"| MODEL["Configured model provider"]
    EXPORT --> ZIP["Draft / reviewed ZIP"]
```

The local application is a modular monolith; it serves the browser UI and API in one process and uses in-process state and SQLite. The stricter compiler and the reviewable draft desk are distinct paths. The optional authenticated shared synthetic app is a separate HTTPS service, not a public exposure of this local API.

For module boundaries, request sequences, exact storage entities, review state transitions and security controls, see the **[Engineering architecture and detailed low-level design](docs/ARCHITECTURE.md)**.

## Study build workflow

```mermaid
flowchart TD
    P["Digital protocol · USDM JSON"] --> M["Library matching and rule-based draft"]
    L["Global Library"] --> M
    M --> G{"Unresolved gaps?"}
    G -- Yes --> AI["Optional structured AI proposals"]
    G -- No --> C["Draft tables and evidence checks"]
    AI --> C
    C --> D["Draft package and traceability"]
    C --> R["Human review and decisions"]
    R --> E{"Blocking review items resolved?"}
    E -- No --> R
    E -- Yes --> O["Locally reviewed workbook package"]
    A["Amendment or hypothetical change"] --> M
```

- **Rules first:** deterministic matching works without an AI provider.
- **AI fills gaps:** structured suggestions are validated and never approve mappings.
- **Unknown stays unknown:** unsupported values remain `PENDING` and visible in Open Items.
- **Review is explicit:** draft downloads remain available; reviewed downloads are gated by blocking decisions.

## Engineering design and API

| Layer | Primary implementation |
|---|---|
| Bootstrap and runtime | `judge_setup.py`, `protocol2proof/__main__.py` |
| HTTP and static assets | `protocol2proof/api.py`, `web/home.html`, `web/home.js` |
| Source catalog and strict compilation | `service.py`, `ingest.py`, `library.py`, `collection.py`, `downstream.py`, `review.py` |
| Reviewable study drafts | `study_drafts.py`, `draft_rules.json`, `draft_proposals.py`, `draft_values.py` |
| AI and source checks | `ai_core.py`, `ai_guard.py`, `judge_providers.py`, `draft_ask.py` |
| Lineage and change planning | `draft_lineage_map.py`, `draft_changes.py`, `draft_whatif.py`, `study_graph.py` |
| Artifact generation | `delivery.py`, `export.py`, `core_study.py` |
| Shared synthetic review | `shared_workbench.py`, `shared_web/`, `deploy/shared/` |

Selected local endpoints (all study-specific draft routes also require `study` and `version`):

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/api/studies` | List available studies and versions |
| GET | `/api/study-draft` | Draft preview, decisions and open items |
| POST | `/api/study-draft/decisions` | Append validated human review decisions |
| POST | `/api/study-draft/ai` | Start optional AI build |
| POST | `/api/study-draft/ask` | Evidence-linked answer or source search |
| GET | `/api/study-draft/map` | Bidirectional source-to-output lineage |
| POST | `/api/study-draft/what-if` | Preview hypothetical protocol change |
| GET | `/api/study-draft/package.zip` | Draft or gated reviewed package |

See [Architecture and LLD](docs/ARCHITECTURE.md) for the HTTP contracts, data model, persistence boundaries, failure handling and production-readiness gaps.

## How it meets the judging criteria

| Criterion | Our answer | See |
| --- | --- | --- |
| **Problem understanding and solution design** | All five questions in the guide, seven protocol versions and every requested deliverable are covered | [Five questions](#how-it-answers-the-evaluation-criteria), [requirement map](docs/REQUIREMENTS.md) |
| **Approach and methodology** | Rules before AI, fixed answer keys, and paired tests on the same items | [Approach](#study-build-workflow), [evaluation strategy](docs/EVALUATION.md) |
| **Feasibility and practical application** | Runs on a laptop with Python 3.12. Matching needs no AI or internet. Outputs are Excel workbooks | [Run it](#quick-start) |
| **Quality, clarity and depth of presentation** | One main screen, a plain-language DTA view and a five-minute demo | [Demo script](docs/DEMO.md) |
| **Originality** | The model never decides. It sees only the gaps the rules leave, and its answers are checked for changed units, reversed meanings and dropped conditions before anyone reads them | [What the app refuses](#historical-answer-guard-stress-test-v031) |
| **Problem-solution fit** | Each draft item names its protocol source or is marked study-wide. A changed protocol shows what is affected and regenerates the drafts for review | **Changes since 1.0** and **Try a change** in the app |
| **Impact potential** | Reuse and automatic impact checks could shorten study build and amendment work. **We have not measured time saved** | [Next steps](#challenges-and-next-steps) |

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
- Reviewer names are typed in, not verified. A separate [shared service](docs/SHARED-SYNTHETIC.md) adds sign-in and roles, but it is not 21 CFR Part 11 compliant. [What is still needed](docs/DEMO.md). Decisions are in memory by default. The separately configured local runtime can use `P2P_REVIEW_DB` for persistence; the isolated judge launcher does not inherit this setting.
- Library review items are linked to primary endpoints only.
- Participant kit files are not in this repository and must not be committed.

[Full limitations](docs/LIMITATIONS.md)

## Development and documentation

Run the suites against the exact checked-out revision:

```bash
python -m unittest discover -s tests -v
node --test web/tests/*.test.mjs tests/shared_reviewed_download.test.cjs tests/shared_amendment_ui.test.cjs
```

On Windows, after bootstrap, invoke `.venv\Scripts\python.exe` instead of `python` if necessary. The CI workflow also installs additional test-only dependencies and runs browser and integration checks; see [CI](docs/CI.md). The historical v0.31 counts (1,090 Python tests and 90 JavaScript tests) are not current-run results.

Use a dedicated feature branch, keep changes reviewable, run relevant suites, and open a pull request. Never commit `.env`, API keys, real patient records or the participant kit.

## Documents

| Read this | For |
| --- | --- |
| [Architecture and detailed LLD](docs/ARCHITECTURE.md) | Runtime boundaries, components, sequences, data model, API contracts and readiness gaps |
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
