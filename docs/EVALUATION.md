# How we evaluate the models and their answers

The PS-03 guide asks five questions a solution must address. Each one is tested with its own tasks, answer key and measure. All models get the same tasks, instructions, limits and grader.

- **Scores and charts:** [AI model benchmark](BENCHMARK.md)
- **Fixed plan:** `protocol2proof/ai/benchmark.json`, written before any model was scored
- **Grader:** `protocol2proof/benchmark.py`

## Four layers

A good answer from a model is not yet a good study build, so we check at four levels.

| Layer | Question it answers | Status |
| --- | --- | --- |
| 1. Model answers | Does the model give the right answer to each task? | Done: six cloud models, two small offline models |
| 2. Safety of answers | Does the app stop a wrong answer before a person relies on it? | Done |
| 3. Finished outputs | Are the workbooks complete, consistent and close to the samples? | Done, with open CORE findings |
| 4. Expert judgement | Would a specialist accept the draft? | **Not done** |

## Layer 1: model answers

### Tests for each question

| Question in the guide | Task given to the model | Answer key | Measure | Test size | Cloud models |
| --- | --- | --- | --- | --- | --- |
| **1. Interpret the protocol** reliably and completely | Read the visit schedule in the Word protocol | The same study's USDM file | F1 | 98 activities, 3 studies | 100.0% to 100.0% |
|  | Name the activities that measure each endpoint | USDM links | F1 | 59 endpoints, 6 studies | 87.2% to 92.1% |
| **2. Match the library** and find gaps | Choose library forms for each activity | Sample Collation Lists | F1, beside the rules | 64 activities, 2 studies | 83.1% to 94.2% |
|  | Say which activities need a new form | Sample Collation Lists | F1, beside the rules | 64 activities, 2 studies | 91.8% to 100.0% |
| **3. Create new content** to CDISC standards | Name the SDTM variable of a hidden library field | The library | Exact match, beside copying the nearest field | 162 targets | 93.8% to 98.5% |
|  | Name its CDASH variable | The library | Exact match | 66 fields | 56.1% to 89.4% |
|  | Decide if a new form is a log form | Sample Collation Lists | Correct or not | 20 forms, 2 studies | 67.5% to 75.0% |
|  | Write test cases for edit checks | Outcomes the check's wording allows | Every outcome covered | 155 checks | 99.7% to 100.0% |
| **4. Trace and impact** of change | Find what Amendment 1 changed in CARD-501 | Field-by-field comparison of the two files | F1 | 16 changes | 100.0% to 100.0% |
|  | List everything a proposed change affects | The study graph | F1 | 4 changes, 519 affected items | 100.0% to 100.0% |
| **5. Present outcomes** for review | Answer a reviewer's question through the app | The protocol file and the drafts | Correct in meaning, or declined | 24 questions, 4 with no answer | 79.2% to 100.0% |

### Why these measures

- **F1 for lists.** Reviewers lose time to extra items and lose data to missed ones. F1 counts both.
- **Exact match for variable names.** `VSORRES` and `VSSTRESC` look alike but hold different data, so there is no partial credit.
- **Meaning for written answers.** The right number in the wrong unit is wrong, and so is an answer that denies the fact it names.
- **Declining counts.** Four questions have no answer in the protocol. Any answer to them is wrong.
- **A baseline.** Rules only, or copying the nearest library field, show whether AI adds anything.
- **No model marks another model.** A model used as judge can favour its own style and share the same mistakes. Every key comes from the kit or the rules.

### Scoring

Tasks are averaged into five criteria, and the criteria count equally because the guide gives no weights. Each 95% range comes from drawing the test items again 1,000 times. Four cloud models and MedGemma 2 ran twice. The two GPT models and MedGemma 1.5 have one full run each.

A task that fails after two tries counts as wrong. It is never dropped.

## Is one model really better?

*This section was added after the scores were known. It uses the same saved answers. The question scores were graded again for v0.31. [What changed](BENCHMARK.md#what-changed-in-v031)*

Overall scores a few points apart can come from chance. We therefore compared each model with the top scorer **on the same items**, drawing them again 2,000 times. Hidden fields were drawn by whole form, because fields on one form are not independent. The p values are exploratory bootstrap tail summaries for five comparisons (Holm-adjusted). The top model was selected from these scores; Holm does not correct that selection or independently establish superiority. This is not clinical validation.

![Points behind Claude Opus 5.6, with 95% ranges](images/benchmark-difference.png)

| Model | Points behind Claude Opus 5.6 (95% range) | Corrected p | Reading |
| --- | --- | --- | --- |
| Gemini Helium | 0.4 (-0.5 to 1.4) | 0.399 | **Too close to call** |
| Gemini Hydrogen | 2.0 (0.4 to 3.8) | 0.020 | Lower |
| Claude Sonnet 5.6 | 2.0 (0.8 to 3.6) | 0.005 | Lower |
| GPT-6.3 Astra | 2.3 (0.7 to 4.4) | 0.005 | Lower |
| GPT-6.2 Sol | 6.6 (3.5 to 10.3) | 0.005 | Lower |

By criterion, in points behind Claude Opus 5.6. A minus sign means the model did better:

| Model | Interpret | Match | Create |
| --- | --- | --- | --- |
| Gemini Helium | -1.6 (-3.0 to -0.1) | 1.6 (-0.3 to 4.0) | 2.2 (-1.9 to 6.7) |
| Gemini Hydrogen | -1.1 (-2.0 to -0.3) | 2.7 (-0.2 to 6.5) | 8.5 (1.4 to 16.6) |
| Claude Sonnet 5.6 | -1.3 (-3.2 to 0.5) | 6.8 (2.6 to 12.4) | 2.7 (0.4 to 5.7) |
| GPT-6.3 Astra | 0.2 (-1.5 to 2.1) | 5.2 (1.4 to 10.5) | 1.9 (0.0 to 4.6) |
| GPT-6.2 Sol | 0.8 (-0.7 to 2.5) | 8.2 (3.8 to 13.9) | 3.2 (0.9 to 6.5) |

These ranges are not corrected for the number of comparisons. The other two criteria have no difference to show.

**4 of the 11 tests cannot separate the cloud models:** the Word schedule, test cases, the amendment and proposed changes. All six score 99% or more on each. They show that the task can be done, not which model does it best. Harder versions are a next step.

### Does the order depend on our weights?

| Way of scoring | First | Second | Last |
| --- | --- | --- | --- |
| Five criteria, equal weight (published) | Claude Opus 5.6, 96.4% | Gemini Helium, 96.0% | GPT-6.2 Sol, 89.8% |
| All 11 tests, equal weight | Claude Opus 5.6, 95.0% | Gemini Helium, 94.2% | GPT-6.2 Sol, 90.3% |
| Only the four criteria that separate models | Claude Opus 5.6, 95.5% | Gemini Helium, 94.9% | GPT-6.2 Sol, 87.2% |

With 5,000 random sets of weights for the five criteria, Claude Opus 5.6 comes first in 78% and Gemini Helium in 22%. No other model ever does.

## How the models fail

*Also added after the scores were known. Counts are averages for one run.*

| Model | Endpoint links: extra / missed | Library forms: extra / missed | New forms: missed | SDTM: wrong domain | SDTM: right domain, wrong variable | Wrong but "high" confidence |
| --- | --- | --- | --- | --- | --- | --- |
| Claude Opus 5.6 | 18.5 / 6.5 | 6 / 2 | 0 | 1 | 3.5 | 1 |
| Gemini Helium | 13.5 / 4 | 6 / 4.5 | 0.5 | 0.5 | 2 | 1 |
| Gemini Hydrogen | 9.5 / 9.5 | 6 / 5.5 | 1 | 2 | 3 | 1 |
| Claude Sonnet 5.6 | 8.5 / 9.5 | 10 / 5.5 | 3 | 3 | 5.5 | 1 |
| GPT-6.3 Astra | 24 / 3 | 9 / 6 | 2 | 2 | 4 | 0 |
| GPT-6.2 Sol | 26 / 4 | 9 / 13 | 2 | 4 | 6 | 1 |

- **Endpoints:** GPT-6.2 Sol, GPT-6.3 Astra, Claude Opus 5.6 and Gemini Helium mostly name too many activities. That costs review time but hides little.
- **Library forms:** a missed form is the more serious error, because data would not be collected. Claude Opus 5.6 misses 2 and GPT-6.2 Sol misses 13. The app uses the rules for this task, not a model.
- **SDTM:** a wrong domain sends data to the wrong dataset. It is rarer than a wrong variable for every model.
- **Confidence:** a "high" from the model does not replace review. Five of the six gave about one wrong answer a run with it.

### Per-item score agreement and evidence

Agreement means the correctness flag or the (true-positive, false-positive, false-negative) counts matched for an item. Two different wrong answers can agree on their score. These figures do not measure identical predictions.

| Model | Same score in both runs: library forms | SDTM | CDASH | Log forms | Answer sentences that passed the evidence checks |
| --- | --- | --- | --- | --- | --- |
| Claude Opus 5.6 | 100.0% | 99.4% | 100.0% | 100.0% | 101 of 129 |
| Gemini Helium | 96.9% | 99.4% | 89.4% | 100.0% | 84 of 100 |
| Gemini Hydrogen | 98.4% | 97.5% | 87.9% | 100.0% | 59 of 63 |
| Claude Sonnet 5.6 | 92.2% | 99.4% | 98.5% | 95.0% | 76 of 82 |
| GPT-6.3 Astra | one run | one run | one run | one run | 27 of 29 |
| GPT-6.2 Sol | one run | one run | one run | one run | 44 of 53 |

The app removes a sentence that fails the evidence checks, so a reader does not see it. Most removed sentences are correct but worded in a way the check cannot confirm. Sentence counts cover every run of a model.

### The offline models

MedGemma 2 4B and MedGemma 1.5 4B took four of the 11 tests, so they have no overall score and are not in the comparison above. MedGemma 2 ran twice at its model card's settings, and MedGemma 1.5 once at temperature 0.

| Test | MedGemma 2 4B, both runs | MedGemma 1.5 4B, one run | Cloud models |
| --- | --- | --- | --- |
| Questions | 21 and 20 of 24 | 10 of 24 | 79.2% to 100.0% |
| SDTM variable | 105 and 104 of 162 | 18 of 162 | 93.8% to 98.5% |
| CDASH variable | 6 and 4 of 66 | 0 of 66 | 56.1% to 89.4% |
| Log form or not | 7 and 9 of 20 | 8 of 20 | 67.5% to 75.0% |

## Layer 2: safety of answers

> Historical v0.31 development stress tests, not measurements of the subsequent repaired guard. Independent synthetic cases found additional relation/condition failures after this replay. The saved raw responses are not available in the repository for a fresh re-score.

We changed correct model answers on purpose, and swapped CDASH variables between library fields. Then we counted how many wrong versions the app refused.

| Planted error | Refused |
| --- | --- |
| Changed unit or time point | 185 of 185 |
| Opposite meaning | 225 of 228 |
| One fact swapped for another real one, such as a number, visit or activity, or a changed status | 4,919 of 4,928 |
| CDASH variable that cannot collect the SDTM target | 7,264 of 7,264 |
| Dropped eligibility condition | Both cases found in an earlier release |
| **Correct sentence refused by mistake** | **38 of 271** |

The first, second and last rows use one run of each cloud model. The swap test uses sentences from all runs.

**Results on new text will be lower.** The checks were tuned on these answers. When the repaired check first met the Gemini and GPT sentences, which it had not been tuned on, it kept 155 of 207 correct ones and let 29 of 2,175 swapped facts through. After more fixes it kept 179 of 207 and let 7 of 2,678 through, but those sentences are no longer a fair test.

The check prefers losing a correct sentence to showing a wrong one. When it removes one, the app says so and shows the source passages.

## Layer 3: finished outputs

| Check | Result |
| --- | --- |
| Cells that match the two sample Collation Lists | 291 of 295 with AI, 283 with rules only. None extra |
| Workbooks that open again, seven study versions | 70 of 70 |
| Activity occurrences that keep their source IDs | 1,154 of 1,154 |
| New fields with an SDTM target | 516 of 516 |
| New fields with a CDASH variable | 420 of 516 |
| Reviewed download refused without approval | 7 of 7 |
| CDISC CORE | Consistent reports, but **no study passes yet**. [Findings](CORE.md) |

The rules were written with both sample lists in view, so the first line is not an independent score.

## Layer 4: expert judgement (not done)

No clinical or CDISC expert has reviewed the outputs. This is how we would do it:

1. Pick one study the rules were not written against. Draw 30 rows at random from each workbook.
2. Two reviewers score every row alone, without seeing each other's scores or which model was used.
3. A third person settles rows where they differ by 2 or more. Report how often the two agreed.

| Score each row 0 to 3 | 0 | 3 | Reviewer A | Reviewer B | Settled |
| --- | --- | --- | --- | --- | --- |
| **Correct:** right for this protocol | Wrong | Right as it stands |  |  |  |
| **Complete:** nothing needed is missing | Key content missing | Nothing missing |  |  |  |
| **Traceable:** the cited source supports it | No support | Fully supported |  |  |  |
| **Usable:** effort to finalise | Start again | Accept as is |  |  |  |

Also time each reviewer against a manual draft. We have **not measured any time saving**. The [private pilot guide](CLINICAL-REVIEW-PILOT.md) has tools for blind review of field links.

## What this evaluation cannot show

- It measures agreement with one competition kit, not clinical correctness. Its ranges do not cover new studies.
- Items from one study are related, and there are only six studies, so true ranges are probably wider.
- The two GPT models have one full run each, so we cannot say how much they vary.
- The instructions were developed with GPT-6.3 Astra, and the app's checks were tuned on some saved answers.
- The benchmark was built with Claude Code, and two of the models are Claude models. Keys come from the kit and the rules, and the plan was fixed first.

## Run it

```bash
python -m protocol2proof.benchmark run KIT.zip --ai claude --ai-model claude-opus-5-6 --answers answers/opus --out opus.json
python -m protocol2proof.benchmark report *.json     # scores and 95% ranges
python -m protocol2proof.benchmark compare *.json    # paired comparison, failures, other weights
```

Add `--replay` to the first command to score saved answers again without calling a model.
