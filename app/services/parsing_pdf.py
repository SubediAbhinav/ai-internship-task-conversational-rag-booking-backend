from __future__ import annotations
from io import BytesIO
from typing import Literal

def extract_text_from_pdf(content: bytes, mode: Literal["auto", "plumber", "pypdf2"] = "auto") -> str:

    if mode in ("auto", "plumber"):
        try:
            import pdfplumber
            text_parts = []
            with pdfplumber.open(BytesIO(content)) as pdf:
                for page in pdf.pages:
                    text_parts.append(page.extract_text() or "")
            text = "\n".join(text_parts).strip()
            if text:
                return text
        except Exception:
            if mode == "plumber":
                return ""

    if mode in ("auto", "pypdf2"):
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(BytesIO(content))
            return "\n".join([(p.extract_text() or "") for p in reader.pages]).strip()
        except Exception:
            return ""

    return ""