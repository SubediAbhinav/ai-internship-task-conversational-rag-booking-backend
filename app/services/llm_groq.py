from __future__ import annotations

import json
import os
from typing import List, Optional, Literal, TypedDict, Any

from dotenv import load_dotenv
from groq import Groq

from app.services.memory import ChatMessage  # role/content structure for history

# Load environment variables from .env when this module is imported
load_dotenv()

# Configuration 

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL_DEFAULT = os.getenv("GROQ_MODEL", "llama3-8b-8192")

if not GROQ_API_KEY:
    # We raise when this module is actually used.
    raise RuntimeError(
        "GROQ_API_KEY is not set. Please set it in your environment or .env file."
    )

client = Groq(api_key=GROQ_API_KEY)


# Types 

IntentType = Literal["book_interview", "none"]


class BookingExtraction(TypedDict):
    intent: IntentType
    name: str
    email: str
    date: str
    time: str


# Helper: build messages for QA 

def _build_qa_messages(
    context: str,
    history: List[ChatMessage],
    question: str,
) -> List[dict[str, str]]:
    """
    Build the message list for Groq's chat API.
    - Includes a system prompt
    - Injects the retrieved context
    - Appends chat history
    - Adds the latest question as a user message
    """
    messages: List[dict[str, str]] = []

    # High-level behavior
    messages.append(
        {
            "role": "system",
            "content": (
                "You are a helpful AI assistant for answering questions based on provided documents.\n"
                "Use ONLY the given context to answer the user's question.\n"
                "If the answer cannot be found in the context, say you do not know. "
                "Do not fabricate or hallucinate details."
            ),
        }
    )

    if context.strip():
        messages.append(
            {
                "role": "system",
                "content": f"Context:\n{context}",
            }
        )

    # Chat history (previous turns)
    for msg in history:
        messages.append(
            {
                "role": msg["role"],
                "content": msg["content"],
            }
        )

    # Current question
    messages.append(
        {
            "role": "user",
            "content": question,
        }
    )

    return messages


# Public API: generate_answer 

def generate_answer(
    context: str,
    history: List[ChatMessage],
    question: str,
    *,
    model: Optional[str] = None,
    temperature: float = 0.1,
    max_tokens: int = 512,
) -> str:

    model_name = model or GROQ_MODEL_DEFAULT
    messages = _build_qa_messages(context=context, history=history, question=question)

    resp = client.chat.completions.create(
        model=model_name,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )

    choice = resp.choices[0]
    content = choice.message.content or ""
    return content.strip()


#  Public API: extract_booking_intent 

def extract_booking_intent(
    message: str,
    *,
    model: Optional[str] = None,
    temperature: float = 0.0,
    max_tokens: int = 256,
) -> BookingExtraction:
   
    model_name = model or GROQ_MODEL_DEFAULT

    system_prompt = (
        "You are an assistant that extracts interview booking information from user messages.\n"
        "You MUST respond with a single valid JSON object and nothing else.\n"
        "The JSON object must have exactly these keys:\n"
        '{\n'
        '  \"intent\": \"book_interview\" or \"none\",\n'
        '  \"name\": \"<full name or empty string>\",\n'
        '  \"email\": \"<email or empty string>\",\n'
        '  \"date\": \"<ISO date YYYY-MM-DD or empty string>\",\n'
        '  \"time\": \"<24h time HH:MM or empty string>\"\n'
        '}\n'
        "If the user is not asking to book an interview, set intent to \"none\" and all other fields to empty strings.\n"
        "Do not include any explanation outside of the JSON."
    )

    user_prompt = f"User message:\n{message}"

    resp = client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
        max_tokens=max_tokens,
    )

    raw = (resp.choices[0].message.content or "").strip()

    default: BookingExtraction = {
        "intent": "none",
        "name": "",
        "email": "",
        "date": "",
        "time": "",
    }

    try:
        parsed = json.loads(raw)
        intent = parsed.get("intent", "none")
        if intent not in ("book_interview", "none"):
            intent = "none"

        name = str(parsed.get("name", "") or "")
        email = str(parsed.get("email", "") or "")
        date = str(parsed.get("date", "") or "")
        time = str(parsed.get("time", "") or "")

        return BookingExtraction(
            intent=intent,  # type: ignore[arg-type]
            name=name,
            email=email,
            date=date,
            time=time,
        )
    except Exception:
        return default