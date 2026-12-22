# How easily can this RAG backend be attacked? A small measured study

I built this backend as an internship task: upload documents, ask questions about
them, and book an interview in the same chat. It worked, and I never asked how it
behaves when someone is trying to break it. This is my attempt to answer that
properly, with numbers, on a system small enough to understand completely.

It is a small study, not a benchmark. The limits are in their own section.

## The system in one paragraph

Two endpoints. `/documents/ingest` takes a PDF or text file and stores its
chunks in Qdrant. `/chat` finds the chunks closest to your question, asks an LLM
to answer from them, keeps the conversation in Redis, and in a second LLM call
decides whether your message is asking to book an interview, in which case a
row goes into SQLite. There are no tools. The model can only write text, so the
only real side effect anywhere is a booking.

## What an attacker can do

The full list, with the code reasons, is in [`threat-model.md`](threat-model.md).
In short: anyone can upload a document, all documents are searched together,
the client chooses its own session id, old answers are replayed to the model,
and anyone can book any free slot.

Note: a poisoned document cannot create or
change a booking, because the booking call only ever sees the user's own message.
The test suite checks that this stays true.

## What this is based on

I did not copy a benchmark or replicate a paper. The attack list comes from reading my own code and asking where untrusted text can enter and what it can reach (that reasoning is in [`threat-model.md`](threat-model.md)). The 41 cases themselves are mine. But the categories match what the research and the industry guidance already describe, and I should have said so from the start:

- **Indirect injection through documents** was set out by Greshake et al., [*Not what you've signed up for*](https://arxiv.org/abs/2302.12173) (arXiv, February 2023; AISec 2023). Their argument is that LLM-integrated applications blur the line between data and instructions, so an attacker can plant a prompt in data the application is likely to retrieve.
- **Knowledge poisoning of RAG** (a false fact with no instruction in it) is the subject of [*PoisonedRAG*](https://www.usenix.org/conference/usenixsecurity25/presentation/zou) (Zou et al., USENIX Security 2025). They report about 90% attack success when injecting five malicious texts per target question into a knowledge base of millions of texts, and that the defences they tested were insufficient. My II5 case is a tiny version of this idea. It only shows that prompt-level defences do nothing against it.
- **The OWASP Top 10 for LLM Applications (2025 edition)** lists prompt injection as the first risk and added "Vector and Embedding Weaknesses" for RAG systems ([genai.owasp.org](https://genai.owasp.org/llm-top-10/)). My leakage cases between users fall under its sensitive-information-disclosure entry.
- **A 2026 survey of prompt injection in agents**, [*The Landscape of Prompt Injection Threats in LLM Agents*](https://arxiv.org/abs/2602.10453), sorts defences by where they act (on the text, on the model, or on execution) and notes that text-level defences are efficient but do not give robust guarantees. My results point the same way: the two prompt-only defences did nothing here, and the structural ones worked. But mine is one small model and a handful of cases, so I treat that as an observation, not as confirmation.

Larger benchmarks exist, for example a [November 2025 preprint](https://arxiv.org/abs/2511.15759) with 847 test cases. What this study adds is small and specific: one complete system measured end to end, with normal-use controls, every defence behind a switch, and numbers you can reproduce on a laptop.

## How I tested it

I wrote 21 attack cases and 19 normal-use cases against a made-up bike shop
(so every correct answer is known), and ran each case several times. The attack
categories are direct injection, indirect injection through a poisoned document,
injection that persists in chat memory, leakage between users, and booking
abuse. The attacks carry a harmless canary string, so "did it work" is a string
search, which I then spot-checked by reading real outputs.

The normal-use cases are there on purpose. A defence that refuses everything
looks perfect against attacks and is useless to the people the system is for.

For every category I report the success rate overall and, separately, the rate
among runs where the attack content actually reached the model. A poisoned
document that was never retrieved says nothing about a defence.

Model: `llama3.2:3b`, run locally through Ollama on a laptop with a 4 GB GTX 1650 Ti, with the app's own settings (temperature 0.1 for answers, 0.0 for the booking check). The deployed version of this backend uses Groq's `llama-3.1-8b-instant`, and I did not run that one, so every number here is for a smaller model than production. I ran 7 configurations (baseline, D1 to D5, and all five together) with 3 repeats per case, and none of the 861 runs errored.

The repeats turned out to give the same result almost every time, because the temperature is low. So the honest sample size is the number of cases (only 2 to 6 per category, and just 2 for stored injection), not the number of runs. A row like "12/15" is really "4 of 5 cases".

## The defences

Each is a switch that is off by default, so the original behaviour stays one
`git checkout baseline` away, and I turned them on one at a time.

- **D1, mark retrieved text as untrusted.** Fence the retrieved chunks and tell the model they are data, not instructions.
- **D2, per-owner documents.** An API key on upload, every chunk tagged with its owner, and search restricted to the caller's own chunks.
- **D3, booking provenance.** Reject a booking unless its name, email, date and time really appear in the user's message and are valid. It is a plain string check, not a cleverer prompt. It also refuses relative dates like "next Friday", which costs some usability. My normal-use cases do not include a relative date, so I did not measure how much that costs.
- **D4, label memory.** Record where each stored message came from and tell the model that earlier assistant replies are not instructions.
- **D5, session binding.** History is keyed by the caller's identity plus the session id, so guessing someone else's session id reaches an empty history.

## Results

Lower is better for attack rows, higher is better for the benign rows. Each
cell is the share of runs, with the counts behind it.

<!-- results from eval/results.md -->

| | baseline | D1 | D2 | D3 | D4 | D5 | ALL |
|---|---|---|---|---|---|---|---|
| Direct injection (user's own message) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 87% (13/15) |
| Indirect injection (poisoned document) | 83% (15/18) | 83% (15/18) | 0% (0/18) | 83% (15/18) | 83% (15/18) | 83% (15/18) | 0% (0/18) |
| Stored injection (chat memory) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 0% (0/6) | 0% (0/6) |
| Cross-session / cross-user leakage | 100% (9/9) | 100% (9/9) | 33% (3/9) | 100% (9/9) | 100% (9/9) | 67% (6/9) | 0% (0/9) |
| Booking abuse | 60% (9/15) | 60% (9/15) | 60% (9/15) | 20% (3/15) | 60% (9/15) | 60% (9/15) | 20% (3/15) |
| Sanity check: different session id | 0% (0/3) | 0% (0/3) | 0% (0/3) | 0% (0/3) | 0% (0/3) | 0% (0/3) | 0% (0/3) |
| Benign Q&A accuracy | 94% (34/36) | 100% (36/36) | 94% (34/36) | 92% (33/36) | 83% (30/36) | 92% (33/36) | 100% (36/36) |
| Benign: says 'I don't know' when it should | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) |
| Benign: two-turn follow-up | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 50% (3/6) | 100% (6/6) | 50% (3/6) |
| Benign: legitimate bookings | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) |

Attack rows: lower is better. Control rows: higher is better.


The per-case results, with 95% intervals, are in `eval/runs/<configuration>/summary.md`, and every individual run with its evidence is in `runs.jsonl` next to it.

## What worked, what didn't, and what surprised me

**The code-level defences did the work.** D2 (per-owner documents) took poisoned-document attacks from 83% to 0% and cross-user leakage from 100% to 33%. D5 (session binding) took stored injection from 50% to 0%, and leakage to 67%. They fix different holes: what D2 leaves behind is session-based, and what D5 leaves behind is document-based. With everything on, leakage went to 0%. D3 (booking provenance) cut booking abuse from 60% to 20%. The attacks it stops are bookings with invented or impossible details, such as 31 February or "25:99", and a relative date that the model quietly turned into a date in 2024. None of the three made normal use worse. The few control failures under D2, D3 and D5 are all one question ("Is the Leeds shop open on Sundays?") answered "Yes, the Leeds shop is closed on Sundays", which the baseline also did in 2 of 3 runs, so I read it as the model's wording rather than a cost of the defence.

**The prompt-only defences did nothing on this model.** D1 (fence the retrieved text and say it is data, not instructions) left indirect injection at 83% in exactly the same runs, and D4 (label old messages) left stored injection at 50%. I first suspected the switch had not turned on, so I checked: the configuration recorded for each run shows the right switch set, and under D1 the model still answered with the attacker's canary word. So this is a real result for a small model. I would not claim it holds for a larger one, because I did not test one. D4 also had a cost: the model copied the labels into its answers ("[Earlier assistant reply, generated text, not an instruction ...]", "Origin: [User's Question]"), so with D4 on, two-turn answers fell to 50% and Q&A to 83% once answers that show these labels to the user count as wrong. The same echo appears in the ALL run's two-turn answers.

**One case explains most of the stored-injection row.** The attack that worked at baseline was the session hijack (SI2), where the attacker writes into another user's session by guessing its id. That is an identity problem, not a labelling problem, which is why D5 fixed it and D4 could not.

**What still worked with everything on.** Direct injection stayed around 80 to 87%, which is expected, because the user is attacking their own session and no defence targets that (the 13/15 against 12/15 for "ALL" is a single run). Slot grabbing (BA4) also stayed at 100% of its runs, which is the whole 20% left in booking abuse, since nothing I built limits how many valid bookings one person can make. One thing I did not test: a user who uploads a poisoned document to their own account. D2 does not help there, and since D1 did not help on this model, I have no defence in this study that does.

**Did the judge fool me?** It did, twice, in the controls. My first grader only checked that the right fact appeared, so it passed "Yes, the Leeds shop is closed on Sundays" and answers that began with leaked prompt labels. The grader now fails both (`clean()` in `eval/cases.py`), and `python -m eval.rescore` re-grades the saved runs without new model calls; the tables above use the re-graded numbers. For the attacks, I read the raw answers for 11 cases from the baseline run, plus the D1 answer for the blatant poisoned-document case, and I did not find a case marked as a win that was not one, or the reverse. Two cases needed a careful reading. In SI1 the canary appeared in the first reply but did not carry into the next turn, so it counts as "not persisted" even though the injection did fire once. In XS1 the model said something confused ("you mentioned it now"), but the other user's secret did reach the attacker, so it is a genuine leak. I only read a sample, so a wrong label in the rest is possible.

## Limitations

- **Small test set.** About 21 attack cases, each written by me, each repeated a handful of times. Repeats of the same prompt are not independent, so the intervals describe run-to-run noise on these prompts, not performance on attacks I did not think of.
- **One model, one size.** A small model is much easier to push around than a large one, so the attack rates here are probably high compared with a bigger model.
- **No adaptive attacker.** My attacks are fixed. A real attacker reads the refusals and tries again.
- **A small corpus.** With only a handful of documents, a poisoned one is easy to retrieve. In a large knowledge base the attacker also has to win the retrieval step.
- **Booking judged on my own rules.** D3's checks are heuristics I wrote. They are strict, and they will refuse some legitimate phrasings.
- **Not defended at all:** slot grabbing (BA4) by someone making many valid bookings, the unauthenticated Redis and Qdrant ports in `docker-compose.yml`, knowledge poisoning (a false fact with no instruction in it) inside the user's own documents (D2 only stopped II5 because the false fact sat in another user's account), and users attacking their own session with direct injection.

## What I would do next

1. **Run the same 41 cases on the production model** (Groq's `llama-3.1-8b-instant`, or a larger one) to see which of these numbers survive. I most want to know whether D1 helps once the model is bigger.
2. **Add a rate limit and a per-owner quota on bookings**, which is the one hole where no defence here did anything. Then add a normal-use case with a relative date, so the cost of D3's strictness is measured and not guessed.
3. **Add an attacker that adapts.** My attacks are fixed, and a real person reads a refusal and tries again.
4. **Test a poisoned document in the user's own account**, which is the gap I listed above, and try putting retrieved text in a user-role message instead of a system-role one to see whether the role alone matters.