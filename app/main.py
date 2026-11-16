from __future__ import annotations

import os

from fastapi import FastAPI
from dotenv import load_dotenv

from app.routers.health import router as health_router
from app.routers.ingestion import router as ingestion_router
from app.routers.chat import router as chat_router
from app.models.sql import init_db

# Load environment variables from .env if present
load_dotenv()


def create_app() -> FastAPI:
    app = FastAPI(title="API Backend")
    init_db()  # Create SQLite tables if they don't exist

    # Routers
    app.include_router(health_router)
    app.include_router(ingestion_router)
    app.include_router(chat_router)

    # Evaluation-only helpers (reset/inspect state). Off unless EVAL_MODE=1.
    if os.getenv("EVAL_MODE") == "1":
        from app.routers.eval_admin import router as eval_router

        app.include_router(eval_router)

    return app


# Uvicorn entrypoint: uvicorn main:app --reload
app = create_app()