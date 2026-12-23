# AI core

The rules engine reads the protocol, matches activities to library forms and builds the outputs. The AI core fills what the rules leave open. It runs a model through a command-line client you have already logged in to: Codex, Claude Code or Antigravity. It can also use a model server on this computer.

## Run it

    python -m protocol2proof start --kit /absolute/path/to/kit.zip --ai codex --ai-cache ~/.cache/protocol2proof-ai

Open http://127.0.0.1:8000/, choose a study and press **Build with AI**. A first build takes about two minutes. `--ai-cache` keeps the model's answers, so repeating a build after a restart is immediate and uses no quota. Without `--ai` the app never calls a model.

| Option | Default model | Other models we ran |
|---|---|---|
| `--ai codex` | `gpt-6.3-astra` | `gpt-6.2-sol` |
| `--ai claude` | `claude-sonnet-5-6` | `claude-opus-5-6` |
| `--ai antigravity` | `gemini-4-hydrogen` | `gemini-helium` |
| `--ai local` | `medgemma-2-e4b-it` | – |

Name another with `--ai-model`. Every model gets the same instructions, effort settings and limits.

**Offline.** `--ai local` uses an OpenAI-style server on this computer, such as llama.cpp's `llama-server`. Set its address in `P2P_LOCAL_AI` if it is not `http://127.0.0.1:8080`. Addresses on other computers are refused. We tested MedGemma 2 4B this way:

```bash
llama-server -m medgemma-2-E4B-it-UD-Q4_K_XL.gguf --port 8080 -c 24576 -ngl 99 --jinja --reasoning off --reasoning-budget 0
python -m protocol2proof start --kit KIT.zip --ai local
```

The two `--reasoning` options matter: without them the model can spend its whole answer on thinking and return nothing.

**What leaves the computer.** With `--ai local`, nothing. With the others, protocol excerpts, library examples and your questions go to the provider you chose (OpenAI, Anthropic or Google), under your own account. Use it only with material you may share, such as the illustrative competition kit.

## What it does

| Task | Input | Result |
|---|---|---|
| Design forms | A new form for which the protocol lists no fields | 3 to 8 proposed fields |
| Map fields | New fields, nearby library examples, allowed SDTM targets | CDASH variable, SDTM domain and variable, test code, confidence, reason; log form or not |
| Test cases | Library checks whose wording fixes no outcome | 2 to 4 cases that cover each outcome |
| Shorten text | Eligibility text over 200 characters | A short form that keeps every condition |
| Ask | A question and up to 40 matching passages | Short answer with sources |

The instructions the model works under are in `protocol2proof/ai/INSTRUCTIONS.md`. Model, effort, batch sizes and limits are in `protocol2proof/ai/config.json`.

## Why its answers can be checked

- **No tools.** Each call runs in an empty folder with a read-only sandbox. Shell, web, browser, connected apps and plugins are switched off. If the event log shows any tool use, the answer is discarded.
- **Fixed shape.** Each task has a JSON schema.
- **Same gate as a person.** Values pass the validator used for typed entries. An SDTM target that is neither in the library nor of a valid shape is refused and counted on the page.
- **Named author.** Values are stored with the model's name, such as `AI core (gpt-6.3-astra)`, and marked "AI-suggested, not reviewed". A value a person entered is never replaced.
- **No approval.** The model cannot approve a mapping. The reviewed export stays closed until a person decides.
- **Answers need sources.** A sentence is removed if a source does not exist, if it has a number its sources lack, if a unit or time point changed, or if it says the opposite of its source. The guard attempts to bind a sentence to one cited source: each number with what it counts, each visit, activity, form and status, and words such as *only*, *before* or *if*. Rewording is allowed. Facts from two passages can be joined only when both are about the same item. The guard errs toward refusal; unsupported/ambiguous phrasing may be withheld, and the app then says that statements were left out. Independent synthetic tests exposed source-binding errors in v0.31; the historical benchmark has not been replayed on the subsequent repair. This is not semantic entailment: an excerpt can be irrelevant or lack study context, so read the source in context.
- **Short texts keep their conditions.** A short form that loses a number, unit, limit, exception or list item is sent back once with the reason. Shortening an explicit OR is refused unless the normalized alternative is preserved; the original remains available. If a shortening still fails, the item stays open.
- **CDASH must fit SDTM.** A CDASH variable that cannot collect the chosen SDTM target is dropped.

## Direct API

`judge_setup.py` can call OpenAI, Anthropic or Google directly with a key in `.env`.

| Provider | Tested |
|---|---|
| Google | Live on 23 December 2026 with a free key and `gemini-3.5-flash-lite`: `check`, **Ask** and **Build with AI**, on the invented study `DEMO-901` only |
| OpenAI, Anthropic | Simulated replies only |

- **Test your key:** `python judge_setup.py check` sends one question about the invented study. It never prints the key or the provider's error text.
- **Busy server:** a server error is tried again after 2 and 5 seconds. A refused key, a usage limit or an unusable reply is not. In our test the free tier was busy several times, and `gemini-3.8-flash` did not respond.
- **Privacy:** Google may use free-tier content to improve its products. Use it only with the invented studies.

## Measure it

    python -m protocol2proof.ai_eval /path/to/kit.zip --fields 120 --seed 1

This hides the known SDTM target of library fields, asks the model, and compares. The form's own rows are left out of the examples. The model is told the form's main domain, and the list of allowed targets is the whole library's, as in a real build. The comparison "without a model" copies the target of the most similar field on another form.

Agreement with the library is not clinical validation. Independent expert review is still pending.
