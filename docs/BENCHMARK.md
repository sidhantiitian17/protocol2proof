# AI model benchmark

Claude Opus 5.6 scored highest at 96.3%, but Claude Sonnet 5.6, Gemini Hydrogen, GPT-6.3 Astra and GPT-6.2 Sol are too close to separate in one run. Gemini Helium is not included yet: its run stopped at a usage limit with 51 of 69 answers saved.

Open [benchmark.html](benchmark.html) for the bar charts. The raw scores are in [benchmark-results.json](benchmark-results.json).

## Which model to use

- For the most accurate draft, use Claude Opus 5.6. It had the highest overall score and the best scores for choosing library forms and naming SDTM variables. Its lead is small enough to be chance.
- For lower cost, use Claude Sonnet 5.6. It scored within one point of Opus, and its list price per token is half as much.
- Keep the rules in charge of matching forms to the library. No model beat them on the two sample studies.
- Check every log form decision by hand, whichever model you use. The best model got 15 of 20 right.

## Scores on the five criteria

| Criterion | Claude Opus 5.6 | Claude Sonnet 5.6 | Gemini Hydrogen | GPT-6.3 Astra | GPT-6.2 Sol |
| --- | --- | --- | --- | --- | --- |
| **Overall** | **96.3%** | **95.6%** | **94.8%** | **93.6%** | **93.5%** |
| 95% range | 94.9% to 97.5% | 94.0% to 97.0% | 93.5% to 96.2% | 91.8% to 95.2% | 91.8% to 95.1% |
| Interpret the protocol reliably and completely | 95.7% | 96.5% | 96.0% | 93.3% | 93.2% |
| Match to the library and find the gaps | 96.8% | 93.0% | 96.3% | 87.2% | 88.0% |
| Create new content to CDISC standards | 89.0% | 88.5% | 81.8% | 87.4% | 88.0% |
| Trace lineage and the impact of change | 100.0% | 99.9% | 100.0% | 100.0% | 98.5% |
| Answer reviewers' questions with evidence | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

## Every measure

| Measure | Test size | Claude Opus 5.6 | Claude Sonnet 5.6 | Gemini Hydrogen | GPT-6.3 Astra | GPT-6.2 Sol | Rules only |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Read the Word visit schedule | 98 activities | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | – |
| Link endpoints to activities | 59 endpoints | 91.4% | 93.0% | 92.0% | 86.6% | 86.4% | – |
| Choose library forms | 64 activities | 93.5% | 91.3% | 92.5% | 82.4% | 81.2% | 100.0% |
| Spot missing forms | 64 activities | 100.0% | 94.7% | 100.0% | 91.9% | 94.7% | 100.0% |
| Name the SDTM variable | 162 targets, 160 fields | 98.1% | 94.4% | 96.3% | 96.9% | 95.7% | 37.0% |
| Name the CDASH variable | 66 fields | 87.9% | 89.4% | 56.1% | 87.9% | 86.4% | – |
| Log form or not | 20 forms | 70.0% | 70.0% | 75.0% | 65.0% | 70.0% | – |
| Write test cases | 143 checks | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | – |
| Find amendment changes | 16 changes | 100.0% | 100.0% | 100.0% | 100.0% | 97.0% | – |
| Find what a change affects | 4 changes | 100.0% | 99.9% | 100.0% | 100.0% | 100.0% | – |
| Answer questions | 24 questions | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | – |

## Speed and reliability

| Model | Median call | Average study build | Calls | Usable first time | Lost | Output tokens |
| --- | --- | --- | --- | --- | --- | --- |
| Claude Opus 5.6 | 10 s | 72 s | 69 | 100.0% | 0 | 89,291 |
| Claude Sonnet 5.6 | 12 s | 64 s | 69 | 100.0% | 0 | 103,527 |
| Gemini Hydrogen | 17 s | 96 s | 69 | 100.0% | 0 | 223,305 |
| GPT-6.3 Astra | 13 s | 114 s | 72 | 95.8% | 0 | 44,942 |
| GPT-6.2 Sol | 21 s | 130 s | 69 | 100.0% | 0 | 58,237 |

## Small or local models

Neither PS-03 document asks for one, so none was tested.

## How far to trust this

- This measures agreement with the kit and with rules-based answer keys. It is not clinical validation.
- Each model ran once, so small gaps between models may be chance. The ranges come from resampling the test items, not from repeat runs.
- The instructions were written while testing with GPT-6.3 Astra, which may favour it. The hidden fields scored here were not used while writing them.
- Some tests are small: 20 log forms, 24 questions and 4 proposed changes. The range shown for proposed changes is too narrow.
- The rules were developed with both sample Collation Lists in view, so their 100% on forms is not an independent score.
- The Gemini connection was corrected after its first results showed whole answers going missing. Those runs were discarded and repeated. The scoring did not change.
- GPT-6.3 Astra’s first run was cut off by a usage limit and was discarded. Some other runs paused at a limit and continued later with their saved answers.
- Part of the app’s model connection code was edited while the first runs were under way. The scoring, test items and model instructions did not change.
- GPT-6.3 Astra and GPT-6.2 Sol both left several laboratory activities without a form. We read Astra’s saved reply: the blanks were its own answer, so they count as misses.
- The benchmark was built and run with Claude Code, and two of the models tested are Claude models. The answer keys come from the kit and the rules, not from a model.
- Shortening long eligibility text became an AI task after the benchmark, so it is not scored here.
- The models ran on the app as it stood before the final release merge. That merge added rule-based proposals and changed some draft rows, so a new run may give slightly different scores.
- Times and tokens include each command-line client’s own overhead, so they compare the setups as you would use them, not the bare models.

## Run it again

```bash
python -m protocol2proof.benchmark --help
```

The plan, weights and test items were fixed in `protocol2proof/ai/benchmark.json` before any model was scored.
