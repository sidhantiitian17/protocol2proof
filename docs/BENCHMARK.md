# AI model benchmark

> **Historical v0.31 saved-answer replay.** The source-binding guard was subsequently repaired after independent synthetic tests found unsupported claims could pass. These scores have not been recomputed with the repaired guard; the raw model responses are not included in the repository. No new inference has been run.

**Claude Opus 5.6 scored highest at 96.4%, with Gemini Helium at 96.0%.** These two are too close to separate. Opus is ahead of the other four on the same test items. All six cloud models scored between 89.8% and 96.4%.

Open [benchmark.html](benchmark.html) for the bar charts. The scores are in [benchmark-results.json](benchmark-results.json).

## What changed in v0.31

**Scored again on 23 December 2026 with the v0.31 rules.** We graded the saved answers again and called no model. Only the question scores, and the totals they feed, changed.

| Model | Questions | Overall |
| --- | --- | --- |
| Claude Opus 5.6 | 100.0% | 96.4% |
| Gemini Helium | 100.0% | 96.0% |
| Gemini Hydrogen | 100.0% | 94.4% |
| Claude Sonnet 5.6 | 100.0% → **97.9%** | 94.8% → **94.3%** |
| GPT-6.3 Astra | 100.0% → **95.8%** | 94.9% → **94.1%** |
| GPT-6.2 Sol | 100.0% → **79.2%** | 93.9% → **89.8%** |

- **Why:** v0.29 made the app's answer check much stricter. It removed 454 of 456 saved answer sentences, correct answers included, and every cloud model would have scored 16.7% on questions.
- **What we changed:** a reworded sentence now passes if one cited passage backs every fact in it. The app keeps 391 of the 456. We also fixed the visit-window grader, which marked correct answers wrong.
- **What the lost points mean:** every question a cloud model now misses is a correct answer that the app withheld, in full or in part. No wrong answer was reported on those scored question items. Subsequent independent synthetic tests found unsupported answers could pass, so the observation does not establish general safety. The score measures the model and the v0.31 app check together.
- **Limit:** we changed both rules after seeing these answers, and tuned the check on Claude's sentences first. That may favour Claude's wording, and GPT-6.2 Sol loses most. Treat the question scores as development results.

## Which model to use

- Claude Opus 5.6 was the highest-scoring model on this historical replay. It scored highest overall and was best at choosing library forms and naming CDASH variables.
- Gemini Helium is a close second. It was best at naming SDTM variables, but gave the library's CDASH variable for 79.5% of fields, against 89.4% for Opus.
- For lower cost, use Claude Sonnet 5.6. Its list price per token is half that of Opus.
- Keep the rules in charge of matching forms to the library. No model beat them on the two sample studies.
- Check every log-form decision by hand. The best models got 15 of 20 right.

## Is the top model really better?

**Ahead of four models, level with one.** Compared on the same test items, Claude Opus 5.6 leads the other four cloud models by 2.0 to 6.6 points in this development benchmark. The leader was chosen after scoring, so the p values are exploratory and do not prove superiority. Its 0.4-point lead over Gemini Helium could be chance.

![Points behind the top model, with 95% ranges](images/benchmark-difference.png)

This was added after the scores were known and changes none of them. [Method, failure types and other weights](EVALUATION.md)

## Scores on the five criteria

| Criterion | Claude Opus 5.6 | Gemini Helium | Gemini Hydrogen | Claude Sonnet 5.6 | GPT-6.3 Astra | GPT-6.2 Sol |
| --- | --- | --- | --- | --- | --- | --- |
| **Overall** | **96.4%** | **96.0%** | **94.4%** | **94.3%** | **94.1%** | **89.8%** |
| 95% range | 95.5% to 97.3% | 95.0% to 96.8% | 93.4% to 95.4% | 92.9% to 95.7% | 91.8% to 96.0% | 85.7% to 93.2% |
| Each run | 96.4%, 96.4% | 95.9%, 96.1% | 94.6%, 94.2% | 93.8%, 94.9% | 94.1% | 89.8% |
| Interpret the protocol reliably and completely | 94.4% | 96.1% | 95.5% | 95.7% | 94.2% | 93.6% |
| Match to the library and find the gaps | 97.1% | 95.5% | 94.4% | 90.3% | 91.9% | 88.9% |
| Create new content to CDISC standards | 90.4% | 88.3% | 81.9% | 87.7% | 88.5% | 87.2% |
| Trace lineage and the impact of change | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Answer reviewers' questions with evidence | 100.0% | 100.0% | 100.0% | 97.9% | 95.8% | 79.2% |

Claude Opus 5.6, Claude Sonnet 5.6 and both Gemini models ran twice. Their two overall scores were at most 1.1 points apart. The GPT models ran once: a Codex usage limit stopped GPT-6.3 Astra's second run after most of its answers, and GPT-6.2 Sol's never started. Partial runs are not scored.

## Every measure

| Measure | Test size | Claude Opus 5.6 | Gemini Helium | Gemini Hydrogen | Claude Sonnet 5.6 | GPT-6.3 Astra | GPT-6.2 Sol | Rules only |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Read the Word visit schedule | 98 activities | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | – |
| Link endpoints to activities | 59 endpoints | 88.8% | 92.1% | 91.0% | 91.5% | 88.4% | 87.2% | – |
| Choose library forms | 64 activities | 94.2% | 92.3% | 91.4% | 88.8% | 89.1% | 83.1% | 100.0% |
| Spot missing forms | 64 activities | 100.0% | 98.7% | 97.4% | 91.8% | 94.7% | 94.7% | 100.0% |
| Name the SDTM variable | 162 targets, 160 fields | 97.2% | 98.5% | 96.9% | 94.8% | 96.3% | 93.8% | 37.0% |
| Name the CDASH variable | 66 fields | 89.4% | 79.5% | 56.1% | 88.6% | 87.9% | 84.8% | – |
| Log form or not | 20 forms | 75.0% | 75.0% | 75.0% | 67.5% | 70.0% | 70.0% | – |
| Write test cases | 155 checks | 100.0% | 100.0% | 99.7% | 100.0% | 100.0% | 100.0% | – |
| Find amendment changes | 16 changes | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | – |
| Find what a change affects | 4 changes | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | – |
| Answer questions | 24 questions | 100.0% | 100.0% | 100.0% | 97.9% | 95.8% | 79.2% | – |

## Small models on this computer

Neither PS-03 document asks for a small or local model. We tested two to see whether the app can work without sending protocol text to a provider.

- **MedGemma 2 4B** (`google/medgemma-2-E4B-it`, released December 2026): a 4-bit build by Unsloth (UD-Q4_K_XL, 5.1 GB). Two runs with different seeds, using the sampling settings from its model card (temperature 1.0, top-p 0.95, top-k 64), thinking off.
- **MedGemma 1.5 4B** (`google/medgemma-1.5-4b-it`): a 4-bit build (Q4_K_M). One run at temperature 0. Google publishes both models under the Health AI Developer Foundations terms.
- **Setup for both:** llama.cpp on a laptop graphics card, answers held to the same formats, at most 4,000 tokens for each answer.
- **Test:** the same 24 questions, 162 hidden SDTM targets, 66 CDASH fields and 20 log forms. They did not do the other tasks, so they have no overall score.

| Measure | Test size | MedGemma 2 4B, two runs | MedGemma 1.5 4B, one run | Best cloud model | Lowest cloud model |
| --- | --- | --- | --- | --- | --- |
| Answer questions | 24 questions | 85.4% | 41.7% | 100.0% | 79.2% |
| Name the SDTM variable | 162 targets | 64.5% | 11.1% | 98.5% | 93.8% |
| Name the CDASH variable | 66 fields | 7.6% | 0.0% | 89.4% | 56.1% |
| Log form or not | 20 forms | 40.0% | 40.0% | 75.0% | 67.5% |

**MedGemma 2 4B.** Across its two runs it got 21 and 20 of 24 questions, 105 and 104 of 162 SDTM targets, 6 and 4 of 66 CDASH variables and 7 and 9 of 20 log forms right. Every call gave a usable answer. A reply took 10 seconds at the median.

- **Useful for:** SDTM suggestions. Copying the most similar library field, with no AI, gets 37.0% of the same targets.
- **Not useful for:** CDASH variables, which it left blank for 57% of fields, and log-form decisions, where it missed most of the real log forms.
- **Risk:** it can answer a question the protocol does not answer. It declined 4 and 3 of 4 of those.

**We recommend MedGemma 2 only when nothing may leave the computer.** Use it for SDTM suggestions and questions, check each one, and leave form matching to the rules, which need no AI. Otherwise use a cloud model.

**MedGemma 1.5 4B: do not use it.** Its one run got 10 of 24 questions, 18 of 162 SDTM targets, 0 of 66 CDASH variables and 8 of 20 log forms right. 7 of its 40 calls gave no usable answer, and those count as wrong. A reply took 17 seconds at the median.

- **SDTM:** it did worse than copying the most similar library field.
- **Questions:** we first published 9 of 24. It had named a hospital the protocol never mentions. The app now refuses such names, so the reader sees a refusal, which is right for that question. The gain comes from the app, not the model.
- **Comparing the two:** they used different settings and numbers of runs, so read the gap as a guide. On SDTM it is far larger than the difference between MedGemma 2's own runs.

## How answers are graded

Our first grader looked for expected numbers and words. An answer could pass with the right number in the wrong unit, or while denying the fact. We replaced it before the scores above, and kept the questions, hidden targets and log forms the same.

- **Questions:** the answer must name exactly the right visits, the right day and window in days, the right number of participants or the right form. An answer that also denies or contradicts the fact fails. For the four questions the protocol cannot answer, only declining is right.
- **SDTM, CDASH and log forms:** compared with the library's own values.
- **Everything else:** compared with the kit's files or the rules engine, item by item.

We found two faults in the new grader after seeing scores. It read a list and the line after it as one sentence, and marked a correct GPT-6.2 Sol answer wrong. It also did not accept "days allowed before the visit are 5 days", and marked a correct MedGemma 1.5 answer wrong. We fixed both and scored every run again.

For v0.31 we rewrote how it reads visit windows. The planned day and the days allowed on each side must be right and must be about the visit asked for. The answer may spread them over several sentences.

## Speed and reliability

| Model | Runs | Median call | Average study build | Calls | Usable first time | Lost | Output tokens per run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Claude Opus 5.6 | 2 | 10 s | 98 s | 144 | 100.0% | 0 | 92,682 |
| Gemini Helium | 2 | 17 s | 95 s | 144 | 100.0% | 0 | 216,660 |
| Gemini Hydrogen | 2 | 17 s | 99 s | 144 | 100.0% | 0 | 233,757 |
| Claude Sonnet 5.6 | 2 | 9 s | 67 s | 144 | 100.0% | 0 | 107,284 |
| GPT-6.3 Astra | 1 | 15 s | 125 s | 72 | 100.0% | 0 | 46,905 |
| GPT-6.2 Sol | 1 | 18 s | 154 s | 72 | 100.0% | 0 | 62,949 |

Up to three providers ran at the same time on one computer, so compare times only roughly. Times and tokens include each command-line client's own overhead.

## How far to trust this

- This measures agreement with the kit and with rules-based answer keys. It is not clinical validation.
- The 95% ranges come from resampling the test items. They do not cover new studies.
- Two overall ranges can overlap while one model is still better on the same items. The paired comparison is the fairer test.
- The question score depends on the app's answer check as well as the model. With the check used before v0.29, all six cloud models scored 24 of 24.
- Some tests are small: 20 log forms, 24 questions and 4 proposed changes.
- The instructions were written while testing with GPT-6.3 Astra, which may favour it. The hidden fields scored here were not used while writing them.
- The rules were developed with both sample Collation Lists in view, so their 100% on forms is not an independent score.
- These are new runs. The raw answers of the first benchmark were lost in a restart, so they could not be graded again, and its scores are replaced.
- The models ran on the release before this one. Its drafts, not today's, set the tasks.
- The app's new checks on units, reversed meaning and CDASH variables were tuned on some of these saved answers and were on during scoring. They can remove a wrong statement before it is graded.
- The benchmark was built and run with Claude Code, and two of the models tested are Claude models. The answer keys come from the kit and the rules, not from a model.
- Shortening long eligibility text is not scored.

## Run it again

```bash
python -m protocol2proof.benchmark --help
```

Add `--answers FOLDER` to keep every raw answer, and `--replay` to grade saved answers again without calling a model. The plan, weights and test items are in `protocol2proof/ai/benchmark.json`.
