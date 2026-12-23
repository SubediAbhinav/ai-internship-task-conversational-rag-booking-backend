# API-Backend: Conversational RAG with Booking (FastAPI + Qdrant + Redis)

This project is a complete backend solution for a document-aware conversational AI, built as part of an AI/ML internship task. It exposes two main REST APIs:

- A **Document Ingestion API** for uploading and indexing `.pdf` and `.txt` files.
- A **Conversational RAG API** that supports multi-turn Q&A over ingested documents and can detect and store **interview bookings** via an LLM.

The app is written in **FastAPI**, uses **Qdrant** for vector search, **Redis** for chat memory, **SQLite** for metadata and bookings, and **Groq** for LLM-powered reasoning. It is containerized with **Docker** and structured in a clean, modular way with type hints and dependency injection.

## Security evaluation

This backend is also the subject of a security evaluation, kept on separate branches so this branch stays the plain application:

| Branch | What it contains | Status |
|---|---|---|
| [`security-eval`](https://github.com/SubediAbhinav/ai-conversational-rag-booking-backend/tree/security-eval) | **Study 1.** How easily can this backend be attacked (prompt injection, poisoned documents, chat-memory and booking abuse), and which of five defenses work? | Complete (tag `study1-v1.0`) |
| [`multi-defense-study`](https://github.com/SubediAbhinav/ai-conversational-rag-booking-backend/tree/multi-defense-study) | **Study 2.** When the attacker can write into the victim's own documents, which published defense (Spotlighting, known-answer detection, RobustRAG) stops planted instructions and false facts, and at what cost? | Pre-registered (tag `study2-prereg`), results pending |

Each branch has its own README explaining the study, its results and how to reproduce it.

---

## 1. Features

### 1.1 Document Ingestion API — `POST /documents/ingest`

- **File Upload**
  - Accepts `.pdf` and `.txt` files via multipart form.

- **Text Extraction**
  - PDF: uses `pdfplumber` (with `PyPDF2` fallback) to extract text.
  - TXT: decodes bytes as UTF-8.

- **Duplicate Detection**
  - Computes a SHA-256 checksum of the uploaded file.
  - If a document with the same checksum already exists, ingestion is **skipped** and the existing record is reused.

- **Selectable Chunking**
  - `fixed`: character-based sliding window with overlap.
  - `semantic`: sentence-aware grouping guided by embeddings to preserve context.

- **Vectorization & Storage**
  - Generates embeddings locally using `fastembed` (default model: `BAAI/bge-small-en-v1.5`).
  - Stores chunk embeddings and payloads in **Qdrant**.

- **Metadata Persistence**
  - Stores document metadata (filename, checksum, chunking parameters, etc.) in **SQLite** via SQLAlchemy (`Document` table).

---

### 1.2 Conversational RAG API — `POST /chat`

- **Custom RAG Pipeline**
  - No `RetrievalQAChain` or high-level LangChain constructs.
  - Manual flow:
    1. Embed user question with `FastEmbedder`.
    2. Retrieve top‑k similar chunks from Qdrant.
    3. Build a context string from retrieved chunks.
    4. Call Groq LLM (e.g. `llama-3.1-8b-instant`) with:
       - current question,
       - retrieved context,
       - previous chat history.

- **Multi‑Turn Conversation**
  - Uses **Redis** to store chat history per `session_id`.
  - For each `/chat` call:
    - Loads previous turns from Redis.
    - Appends the new user and assistant messages back into history.

- **Document Scoping**
  - Optional `document_id` parameter in the chat request:
    - If `document_id` is **valid** → restrict retrieval to that document only.
    - If `document_id` is **invalid** → fall back to global search and report this in the response.
    - If `document_id` is **omitted or null** → global search across all documents.

- **Interview Booking via LLM**
  - After answering, the system calls Groq again to parse the user’s message for **interview booking intent**.
  - Extracts:
    - `name`
    - `email`
    - `date` (`YYYY-MM-DD`)
    - `time` (`HH:MM` 24h)
  - Validates that all fields are present.
  - Validates that the `(date, time)` slot is **not already booked**.
  - If valid and available, inserts a row into the `bookings` table in SQLite.
  - The `/chat` response includes:
    - Whether a booking was created.
    - Booking details or a reason why not (`no_intent`, `missing_fields: ...`, `slot_unavailable`, etc.).

---

## 2. Tech Stack

- **Backend Framework:** FastAPI  
- **Server:** Uvicorn  
- **Database (metadata + bookings):** SQLite (via SQLAlchemy)  
- **Vector Database:** Qdrant  
- **Chat Memory:** Redis  
- **Embeddings:** `fastembed` (e.g. `BAAI/bge-small-en-v1.5`)  
- **LLM:** Groq API (e.g. `llama-3.1-8b-instant`)  
- **Containerization:** Docker & Docker Compose  
- **Validation & Schemas:** Pydantic (v2)  

---

## 3. Setup and Installation

### 3.1 Prerequisites

- Python 3.11+
- Docker & Docker Compose
- Git
- Groq API key

---

### 3.2 Clone the Repository

```bash 

git clone https://github.com/SubediAbhinav/ai-conversational-rag-booking-backend.git
cd ai-conversational-rag-booking-backend
```

### 3.3 Create and Configure .env
Copy the example file:

```Bash

# Linux/macOS
cp .env.example .env


# Windows
copy .env.example .env
```

Edit .env to include your real GROQ_API_KEY. For local (non-Docker) development, typical values:

```env
# Qdrant
QDRANT_HOST=localhost
QDRANT_PORT=6333
QDRANT_COLLECTION=documents

# SQLite
SQLITE_URL=sqlite:///./rag.db

# Embeddings
EMBED_MODEL=BAAI/bge-small-en-v1.5

# Groq
GROQ_API_KEY=your_real_groq_api_key_here
GROQ_MODEL=llama-3.1-8b-instant

# Redis
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
```

## 4. Running Locally (app in venv, Qdrant & Redis via Docker)
### 4.1 Install Python Dependencies
```Bash

python -m venv venv
```

### Linux/macOS:
source venv/bin/activate

### Windows:
venv\Scripts\activate

pip install -r requirements.txt

### 4.2 Start Qdrant and Redis
```Bash

# Qdrant
docker run -p 6333:6333 -d qdrant/qdrant:v1.9.0

# Redis
docker run -p 6379:6379 -d redis:7
```
### 4.3 Start FastAPI
```Bash

uvicorn app.main:app --reload
```
API docs will be available at:

http://127.0.0.1:8000/docs

## 5. Running with Docker Compose
For a fully containerized setup:
Make sure Docker Desktop is installed and running.

You can quickly verify in a terminal:
```bash

docker version
docker ps
```

### 5.1 Configure .env for Docker
```env
QDRANT_HOST=qdrant
REDIS_HOST=redis
# Other values (GROQ_API_KEY, etc.) as before
```

### 5.2 Build and Start the Stack
```Bash

docker-compose up --build
FastAPI: http://localhost:8000
Swagger UI: http://localhost:8000/docs
```

## 6. API Usage
### 6.1 Ingest a Document
Endpoint: POST /documents/ingest

Example (TXT file):

```Bash

curl -X POST "http://127.0.0.1:8000/documents/ingest?chunk_strategy=semantic&chunk_size=1000&overlap=200" \
  -H "accept: application/json" \
  -H "Content-Type: multipart/form-data" \
  -F "file=@/path/to/document.txt;type=text/plain"
  ```
Response (example):

```json
{
  "document_id": 1,
  "filename": "document.txt",
  "mime_type": "text/plain",
  "num_chunks": 8,
  "chunk_strategy": "semantic",
  "chunk_size": 1000,
  "overlap": 200,
  "size_bytes": 4567,
  "checksum": "sha256...",
  "skipped_duplicate": false
}
```

### 6.2 Conversational RAG (Global or Document‑Scoped)
Endpoint: POST /chat

Request body:

```json
{
  "session_id": "user-1",
  "document_id": 1,
  "message": "What is this document about?",
  "top_k": 5
}
```
Notes:

Use the same session_id for follow‑up questions (multi‑turn).
document_id:
If valid → restricts search to that document.
If invalid → global search, with a note in document_scope_message.
If null or omitted → global search.
Response (simplified example):

```json
{
  "answer": "The document is about ...",
  "sources": [
    {
      "doc_id": "1",
      "filename": "document.txt",
      "chunk_index": 0,
      "score": 0.89,
      "text": "..."
    }
  ],
  "booking_created": false,
  "booking": null,
  "booking_reason": null,
  "document_id_used": 1,
  "document_scope_message": null
}
```

### 6.3 Booking an Interview
Send a message that clearly expresses an interview booking, including name, email, date, and time:

```Bash

curl -X POST "http://127.0.0.1:8000/chat" \
  -H "Content-Type: application/json" \
  -d '{
        "session_id": "session-1",
        "document_id": null,
        "message": "Please book an interview for John Doe on 2026-01-01 at 10:00. My email is john@example.com",
        "top_k": 5
      }'
```
First time for that date/time:

booking_created: true
booking contains the stored booking (from SQLite).
booking_reason: null
Second time for the same date/time (any session):

booking_created: false
booking: null
booking_reason: "slot_unavailable"

## 7. Architectural Notes
### 7.1 Custom RAG Pipeline
No LangChain chains are used. RAG is built manually:

Embedding + similarity search in Qdrant.
Context construction from retrieved chunks.
LLM prompt design for grounded, context-only answers.

### 7.2 Robust Booking Extraction
Uses a structured JSON output prompt to Groq for reliable extraction of booking fields (intent, name, email, date, time).
Applies validation:
All fields must be present.
The time slot (date + time) must not already be booked.

### 7.3 Separation of Concerns
Clear separation between:

API layer: app/routers/
Business logic / services: app/services/
Data models & schemas: app/models/

### 7.4 Dependency Injection
FastAPI’s dependency injection is used for:

DB sessions: get_db
Shared embedder / Qdrant store / Redis client: via app.services.deps
