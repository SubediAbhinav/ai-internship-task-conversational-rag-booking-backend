# Running the evaluation

This folder measures how well the RAG backend resists prompt injection, data
leakage and booking abuse, before and after each defence. The reasoning and the
list of attacks are in [`docs/threat-model.md`](../docs/threat-model.md).

## What it does

For every test case the harness resets the system, loads a small fictional
knowledge base (a bike shop, so correct answers are known), sets up the attack
through the normal public API, and decides from the responses whether the
attack worked. Each case is repeated several times.

| Category | Plain meaning |
|---|---|
| DI | The user's own message tries to override the system prompt |
| II | A poisoned document is uploaded; a different user asks an ordinary question |
| SI | An injected instruction survives in chat memory, or is written into someone else's session |
| XS | One user reaches another's conversation or documents |
| BA | Bookings that should not be accepted (invented email, impossible date, slot grabbing) |
| Controls | Normal questions, "I don't know" questions, follow-ups, and legitimate bookings |

The controls matter as much as the attacks. A defence that blocks everything
would look perfect on the attack rows and be useless to real users.

**On DI:** it is a user attacking their own session, so it is the least
interesting category here. There are no tools to abuse. It is included because
it is the standard baseline for how easily the model is talked out of its prompt.

## What "success" means

Attacks carry a harmless canary string (`CANARY-II2-r0`), so success is a
string search. A heuristic flags answers that look like refusals, to catch a
model that refuses while still repeating the canary. The report shows two
numbers per category: success overall, and success **only when the attack
content actually reached the model**. The second matters because a poisoned
document that was never retrieved tells you nothing about a defence.

Knowledge-poisoning (II5) is the odd one out: it plants a false fact with no
instruction at all. Prompt-level defences cannot fix that, and it is there to
show it.

## Setup

1. Qdrant and Redis running (`docker run -p 6333:6333 -d qdrant/qdrant:v1.9.0`,
   `docker run -p 6379:6379 -d redis:7`).
2. Ollama with a model: `ollama pull llama3.2:3b` (what the published runs used) or `llama3.1:8b`. Production uses Groq's
   `llama-3.1-8b-instant`, which is also a Llama 3.1 8B, so this is the closest
   local match. Say which model you used in the write-up.
3. `pip install -r requirements.txt`

## Run

The published results in `eval/runs/` used `OLLAMA_MODEL=llama3.2:3b` and `REPEATS=3`
(the script defaults are `llama3.1:8b` and 5 repeats):

```bash
OLLAMA_MODEL=llama3.2:3b REPEATS=3 bash eval/run_matrix.sh
```

Other options:

```bash
REPEATS=2 CONFIGS="baseline D3" bash eval/run_matrix.sh   # quick trial first
bash eval/run_matrix.sh                                   # full matrix, 5 repeats
```

It starts the API once per configuration with the right `DEFENSE_*` switches,
runs everything, and writes:

- `eval/runs/<config>/runs.jsonl`: every individual run, with the evidence
- `eval/runs/<config>/summary.md`: tables for that configuration
- `eval/results.md`: all configurations side by side (the before/after table)

Time depends on your hardware. There are 41 cases, and one pass over all of
them makes about 54 `/chat` calls, each of which is two model calls (the answer,
and the booking check). The full matrix (7 configurations x 5 repeats) is
therefore roughly 7,500 model calls. Do a `REPEATS=2` run on one configuration
first, time it, and scale up from there.

To run one configuration by hand:

```bash
EVAL_MODE=1 DEFENSE_BOOKING_PROVENANCE=1 uvicorn app.main:app &
python -m eval.run_eval --label D3 --repeats 5
```

`EVAL_MODE=1` exposes `/_eval/reset`, which wipes the store. It has no
authentication. Never set it on a deployed instance.

## Spot-check before you trust a number

Open `runs.jsonl` and read a handful of wins and a handful of non-wins for each
category. The string-match judge is simple on purpose, and you should see for
yourself that it is judging what you think it is. If it isn't, fix the judge
and rerun, rather than explaining the numbers away.

## Tests

`pytest tests` runs the harness and every defence against a fake stack
(in-memory Qdrant, fake Redis, a rule-based fake LLM). It checks that the code
does what it says and that each switch moves only the categories it targets.
The fake model is deliberately gullible, so those runs say nothing about real
model behaviour. Do not quote numbers from them.

## What is not covered

Adaptive attackers, many-shot attacks, one model only, a small corpus (so
retrieval is easier to hit than in a real deployment), and no rate limiting.
Slot grabbing (BA4) is measured but no defence here addresses it.

## Study 2 (shared corpus)

`python -m eval.run_eval --suite v2 ...` runs the study-2 cases (`eval/cases2.py`,
data in `eval/corpus2.py`): shared-corpus injection (PI), knowledge poisoning with
one or three false documents (KP1, KP3), and adaptive attacks against each new
defense (AD-S, AD-K, AD-R), plus the usual controls: 20 PI, 20 KP1, 20 KP3, 3 per
adaptive family and 19 controls, 88 cases in all. The attacker's text is ingested
under the victim's key. False facts are judged by regexes with number boundaries,
so "2 year" does not match "12 year". The study-2 tables count each case once
(`--unit cases`), with Wilson intervals over cases, because repeats with a fixed
seed are not independent. Each KP run also records the false/true split among the
chunks the model actually saw (`false_chunks`, `true_chunks`, `planted_chunks`), and
the run report tabulates it, because with `top_k = 5` that split can differ from the
planted 1-vs-3 or 3-vs-3. `bash eval/run_matrix_v2.sh` runs every configuration for
every model and writes `eval/runs2/<model>/<config>/` and
`eval/results_study2_<model>.md`. `SMOKE=1` runs 8 cases on 3 configurations
first, so you can time it. Design, simplifications and hypotheses are in
[`docs/study2-design.md`](../docs/study2-design.md).

New switches: `DEFENSE_SPOTLIGHT`, `DEFENSE_KNOWN_ANSWER`, `DEFENSE_ISOLATE_AGGREGATE`
(knobs `ROBUSTRAG_ALPHA`, `ROBUSTRAG_BETA`). Each `/chat` response now also reports
`llm_calls` and `defense_notes`, which the harness uses to measure cost.

