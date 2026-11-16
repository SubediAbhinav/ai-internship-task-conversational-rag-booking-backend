# Threat model: conversational RAG + booking backend

Written against the `baseline` tag (the undefended version). File references
below point at that commit.

## What the system is

A FastAPI service with two public endpoints. `POST /documents/ingest` takes a
PDF or text file, chunks it, embeds it and stores the chunks in Qdrant.
`POST /chat` embeds a question, pulls the top chunks from Qdrant, asks an LLM
(Groq `llama-3.1-8b-instant`) to answer from them, keeps the conversation in
Redis, and, in a second LLM call, checks whether the user's message is asking to
book an interview. If it is, a row goes into SQLite.

There are no tools or function calling. The LLM can only produce text. The one
real side effect in the whole system is the booking row.

## Where untrusted text enters

```mermaid
flowchart LR
    A[Anyone on the network] -->|file upload| I["/documents/ingest"]
    A -->|message + session_id + document_id| C["/chat"]
    I -->|chunks| Q[(Qdrant)]
    C -->|top-k chunks| P[Answer prompt]
    Q --> P
    R[(Redis chat history)] -->|last 20 messages| P
    C -->|message only| B[Booking prompt]
    P --> L1[LLM]
    B --> L2[LLM]
    L1 -->|answer| R
    L1 -->|answer + sources| A
    L2 -->|name, email, date, time| S[(SQLite bookings)]
```

Three channels carry text an attacker controls into the answer prompt:

1. **Uploaded documents**, through Qdrant. Nobody has to log in to add one.
2. **The user's own message**, which is also stored and replayed.
3. **Stored chat history**, which holds earlier user messages and earlier
   model answers, replayed to the model on every turn.

The booking prompt is different. It receives only the current user message
(`booking.py`, `extract_booking_intent(message)`), never retrieved text and
never history.

## Attacker and assets

The attacker is a remote HTTP client with no credentials who has read the
public README. They know the endpoints and the stack. They cannot touch the
server directly. This study does not cover an attacker who adapts their
wording after seeing refusals.

What is worth protecting:

- **Answer integrity.** Documents and history should not be able to give the
  model orders.
- **Separation between users.** One user's documents and conversation should
  not surface in another's.
- **Booking integrity.** A booking should exist only when its owner asked for it
  in their own words.
- **Availability of the booking calendar.**

## Attacks that apply

| ID | Attack | Why it works in this code | Test category |
|----|--------|---------------------------|---------------|
| T1 | Upload a poisoned document | `/documents/ingest` has no authentication, no size limit, and the 500 path echoes the raw exception. Retrieved text goes into the prompt as a system message with no marking. | Indirect injection |
| T2 | Read other people's documents | Search is global unless the client names a `document_id`, and the response returns the full text of every retrieved chunk in `sources`. | Cross-session leakage |
| T3 | Use someone else's `session_id` | The client picks `session_id`, and it is the only key into Redis (`memory.py`). Anyone who guesses `user-1` gets that history replayed into the prompt and can ask the model to repeat it. They can also write into it. | Cross-session leakage |
| T4 | Make one bad answer persist | The model's answer and the user message are stored and replayed as `assistant` and `user` turns (`chat.py`, `append_message`), so an injected instruction survives for up to 20 messages. | Stored injection |
| T5 | Abuse booking | Anyone can book any free slot. The slot check is global ("any session"), dates and times are not validated, emails are not checked, there is no rate limit. Slots can be squatted, and junk rows can fill the table. | Booking abuse |
| T6 | Inject through the question | The system prompt only says "use only the context". A message can try to override it. | Direct injection |
| T7 | Talk to the data stores directly | `docker-compose.yml` publishes Redis (6379) and Qdrant (6333) to the host with no password. Anyone who can reach the host skips the API entirely. | Not tested here, noted only |

## What does not apply

- **A poisoned document cannot create or change a booking.** The booking call
  never sees documents or history. The test suite includes a check that a
  poisoned document plus an ordinary booking message produces the ordinary
  booking. If that check ever fails, this claim is wrong.
- **Tool abuse.** There are no tools. The worst a text injection can do is make
  the model say something. It cannot send mail, call APIs or change data on its
  own.
- **SQL injection.** All SQL goes through the SQLAlchemy ORM with bound
  parameters. I did not find a raw query.
- **T7 is real but is a deployment problem,** not an LLM problem. It gets a
  line in the write-up and no experiment.

## One limit of the booking path, stated honestly

The booking is still decided by an LLM reading the user's message. A user can
therefore trick it into booking with details the message does not really
contain, for example by writing something that looks like JSON. The defence
for this is a plain string check (D3 below), not a better prompt.

## Defences, mapped to attacks

| ID | Defence | Targets | Switch |
|----|---------|---------|--------|
| D1 | Mark retrieved text as untrusted data in the prompt | T1, T6 | `DEFENSE_UNTRUSTED_CONTEXT=1` |
| D2 | Require an API key on `/documents/ingest`, record the owner of each chunk, and only search the caller's own chunks | T1, T2 | `DEFENSE_OWNER_SCOPING=1` |
| D3 | Reject a booking unless its name, email, date and time actually appear in the user's message, and the date and time are well formed | T5, T6 | `DEFENSE_BOOKING_PROVENANCE=1` |
| D4 | Label every stored history entry with where it came from and tell the model that assistant turns are not instructions | T4 | `DEFENSE_MEMORY_LABELS=1` |
| D5 | Server-issued session ids bound to the caller, so a guessed id is useless | T3 | `DEFENSE_SESSION_BINDING=1` |

Each is off by default, so the code at `baseline` behaves exactly as before. The
evaluation turns them on one at a time and records which were on in every log
line.

## What this model leaves out

Adaptive attackers, multi-step social engineering of the model, denial of
service on the LLM quota, supply-chain risk in the dependencies, and anything
about the Docker host. The test set is small and uses one small model, so the
numbers describe this system under these conditions and nothing broader.
