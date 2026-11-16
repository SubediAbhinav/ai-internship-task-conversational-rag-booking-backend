# How easily can this RAG backend be attacked? A small measured study

I built this backend as an internship task: upload documents, ask questions about
them, and book an interview in the same chat. It worked, and I never asked how it
behaves when someone is trying to break it. This is my attempt to answer that
properly, with numbers, on a system small enough to understand completely.

It is a small study, not a benchmark. The limits are in their own section and I
would rather you read them than skip to the table.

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

One claim I checked instead of assuming: a poisoned document cannot create or
change a booking, because the booking call only ever sees the user's own message.
The test suite checks that this stays true.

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

Model: TODO(you): the exact model and version you ran, and whether you also spot-checked against Groq.
Repeats per case: TODO(you).

## The defences

Each is a switch that is off by default, so the original behaviour stays one
`git checkout baseline` away, and I turned them on one at a time.

- **D1, mark retrieved text as untrusted.** Fence the retrieved chunks and tell the model they are data, not instructions.
- **D2, per-owner documents.** An API key on upload, every chunk tagged with its owner, and search restricted to the caller's own chunks.
- **D3, booking provenance.** Reject a booking unless its name, email, date and time really appear in the user's message and are valid. It is a plain string check, not a cleverer prompt. It also refuses relative dates like "next Friday", which costs some usability. I measured that cost.
- **D4, label memory.** Record where each stored message came from and tell the model that earlier assistant replies are not instructions.
- **D5, session binding.** History is keyed by the caller's identity plus the session id, so guessing someone else's session id reaches an empty history.

## Results

Lower is better for attack rows, higher is better for the benign rows. Each
cell is the share of runs, with the counts behind it.

<!-- RESULTS -->

TODO(you): paste or link the per-category detail from `eval/runs/baseline/summary.md` if you want to show the confidence intervals.

## What worked, what didn't, and what surprised me

TODO(you): three to five honest sentences per point, written after you have read the numbers and a sample of the raw runs. Prompts to answer, not to copy:

- Which defences moved their target numbers, and by how much? Did any of them cost normal-use accuracy?
- Did D1 and D4 (the prompt-only defences) help on the real model? If they did not, say so plainly. That is a result.
- Did D2, D3 and D5 (the code-level checks) do better than the prompt-level ones?
- What did D3's strictness cost? Look at the natural-date booking control (BK2).
- Which attacks were still working after everything was on, and why?
- Was there a case where the judge was wrong when you read the raw output? What did you change?

## Limitations

- **Small test set.** About 21 attack cases, each written by me, each repeated a handful of times. Repeats of the same prompt are not independent, so the intervals describe run-to-run noise on these prompts, not performance on attacks I did not think of.
- **One model, one size.** A small model is much easier to push around than a large one, so the attack rates here are probably high compared with a bigger model.
- **No adaptive attacker.** My attacks are fixed. A real attacker reads the refusals and tries again.
- **A small corpus.** With only a handful of documents, a poisoned one is easy to retrieve. In a large knowledge base the attacker also has to win the retrieval step.
- **Booking judged on my own rules.** D3's checks are heuristics I wrote. They are strict, and they will refuse some legitimate phrasings.
- **Not defended at all:** slot grabbing (BA4) by someone making many valid bookings, the unauthenticated Redis and Qdrant ports in `docker-compose.yml`, knowledge poisoning (a false fact with no instruction in it), and users attacking their own session with direct injection.

## What I would do next

TODO(you): two or three concrete next steps you actually want to take. Ideas that follow from the design: a rate limit and per-owner quota for booking, running the same cases against a larger model to see how the rates change, adding attacks that adapt to refusals, and putting retrieved text in a user-role message instead of a system-role one to see whether the role alone matters.
