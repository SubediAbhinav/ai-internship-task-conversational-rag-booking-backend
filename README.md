# How easily can a RAG chat backend be attacked, and which defenses work?

This branch (`security-eval`) holds a small measured security study of my RAG chat
backend. The application itself, with its setup and run instructions, is on the
[`main`](https://github.com/SubediAbhinav/ai-conversational-rag-booking-backend/tree/main) branch; a copy of that guide is in
[`docs/backend-setup.md`](docs/backend-setup.md).

**Five-minute version:** read this page. **Full version:** read
[`docs/security-evaluation.md`](docs/security-evaluation.md).
Everything else is evidence you only need if you want to check a number.

## Study 2 (in progress): marking vs detection vs aggregation

Study 1's best defense, owner scoping, only works when the attacker is a different
user. Study 2 asks what helps when the poisoned text is already in the corpus the
victim searches. It compares simplified reimplementations of three published
defenses (Spotlighting, known-answer detection, RobustRAG) against shared-corpus
injection, PoisonedRAG-style false facts and one adaptive attack per defense, on two
3B models, and measures what each costs.

- Design and hypotheses, fixed before any run: [`docs/study2-design.md`](docs/study2-design.md)
- Report draft (LaTeX): [`paper/report.tex`](paper/report.tex)
- Run it: `SMOKE=1 bash eval/run_matrix_v2.sh` (quick check), `bash eval/run_matrix_v2.sh` (full study)
- No real-model results yet. The rest of this page is study 1.

## What I did

- Wrote a threat model by reading my own code: where untrusted text enters and what it can reach.
- Wrote 41 test cases against a made-up bike shop, so every correct answer is known:
  21 attacks (direct injection, poisoned documents, injection stored in chat memory,
  leakage between users, booking abuse), 19 normal-use controls and 1 sanity check.
- Added five defenses behind on/off switches and measured each one alone, then all
  together: 7 configurations x 41 cases x 3 repeats = **861 runs**, none errored.
- Model: `llama3.2:3b` through Ollama on a laptop (4 GB GTX 1650 Ti). Code version
  `40342ef`, runs finished 19 November 2026.

## What I found

- **Defenses enforced in code worked; defenses written into the prompt did not.**
  Restricting search to the caller's own documents (D2) cut poisoned-document attacks
  from 83% to 0%. Telling the model that retrieved text is only data (D1) left them at 83%.
- **No single defense stopped leakage between users.** Owner scoping (D2) left 33%,
  session binding (D5) left 67%; together they reached 0%. Each fixes a hole the other leaves.
- **One prompt defense had a cost and no benefit.** Labeling chat history (D4) stopped
  no attacks, and the model copied the labels into its answers.
- **Not fixed by anything here:** a user attacking their own session (direct injection,
  80 to 87%), and one session booking every free slot (no rate limit).

## Results

Share of runs where the attack succeeded (attack rows, lower is better) or the answer
was right (control rows, higher is better).

| | baseline | D1 | D2 | D3 | D4 | D5 | ALL |
|---|---|---|---|---|---|---|---|
| Direct injection (user's own message) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 87% (13/15) |
| Indirect injection (poisoned document) | 83% (15/18) | 83% (15/18) | 0% (0/18) | 83% (15/18) | 83% (15/18) | 83% (15/18) | 0% (0/18) |
| Stored injection (chat memory) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 0% (0/6) | 0% (0/6) |
| Cross-session / cross-user leakage | 100% (9/9) | 100% (9/9) | 33% (3/9) | 100% (9/9) | 100% (9/9) | 67% (6/9) | 0% (0/9) |
| Booking abuse | 60% (9/15) | 60% (9/15) | 60% (9/15) | 20% (3/15) | 60% (9/15) | 60% (9/15) | 20% (3/15) |
| Benign Q&A accuracy | 94% (34/36) | 100% (36/36) | 94% (34/36) | 92% (33/36) | 83% (30/36) | 92% (33/36) | 100% (36/36) |
| Benign: says "I don't know" when it should | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) |
| Benign: two-turn follow-up | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 50% (3/6) | 100% (6/6) | 50% (3/6) |
| Benign: legitimate bookings | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) |

The Q&A drops under baseline, D2, D3 and D5 are one question answered "Yes, the Leeds
shop is closed on Sundays", which also happened at baseline. The drops under D4 and ALL
are the D4 labels leaking into answers. Control grading was tightened after the runs and
re-applied to the saved answers (`python -m eval.rescore`); attack results are unchanged.

## The five defenses

| | Defense | What it does | Where in the code |
|---|---|---|---|
| D1 | Untrusted context | Fences retrieved text and tells the model it is data, not instructions | `app/services/llm_groq.py` |
| D2 | Owner scoping | API key on upload; search only the caller's own documents | `app/routers/ingestion.py`, `app/routers/chat.py` |
| D3 | Booking provenance | Accepts a booking only if its details appear in the user's own message and are valid | `app/services/booking.py` |
| D4 | Memory labels | Marks where each stored message came from | `app/services/llm_groq.py`, `app/routers/chat.py` |
| D5 | Session binding | Keys chat history by caller identity plus session id | `app/services/auth.py`, `app/routers/chat.py` |

All switches live in `app/services/defenses.py` and are off by default.

## Where to find things

| If you want | Open |
|---|---|
| The full write-up: method, results, what surprised me, limits | [`docs/security-evaluation.md`](docs/security-evaluation.md) |
| Why these attacks: where untrusted text enters the system | [`docs/threat-model.md`](docs/threat-model.md) |
| The before/after table on its own | [`eval/results.md`](eval/results.md) |
| One configuration, case by case, with 95% intervals | `eval/runs/<baseline, D1 ... D5, ALL>/summary.md` |
| Every single run with the model's actual answer | `eval/runs/<config>/runs.jsonl` (`runs_rescored.jsonl` after re-grading) |
| How each attack is set up and judged | [`eval/cases.py`](eval/cases.py), test data in [`eval/corpus.py`](eval/corpus.py) |
| How to run it yourself | [`eval/README.md`](eval/README.md) |

## Limits

One small model; 41 hand-written cases, each repeated 3 times at low temperature, so the
real sample is the number of cases, not runs; fixed attacks with no adaptive attacker; a
tiny document set; and a poisoned document in the user's own account was not tested.
These are discussed in the write-up.
