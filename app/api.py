"""FastAPI front-end for the Text-to-SQL agent.

Endpoints:
  GET  /health    -> {"status": "ok"}
  POST /api/ask   -> {"question": "..."} returns the agent's answer object
                     (SQL, columns, rows, Plotly chart JSON, attempts,
                     self-correction history).

Run: uvicorn app.api:app --port 8000
"""
from __future__ import annotations

from functools import lru_cache

from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from .agent import Text2SQLAgent
from .llm import GroqLLM

load_dotenv()

app = FastAPI(
    title="Text-to-SQL Data Agent",
    description="Natural-language analyst agent over a sales database: "
                "generates SQL, executes it read-only, corrects itself.",
    version="1.0.0",
)


@lru_cache
def get_agent() -> Text2SQLAgent:
    """Agent factory, exposed as a FastAPI dependency so tests can swap in
    an agent backed by a fake LLM."""
    return Text2SQLAgent(llm=GroqLLM())


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, examples=["Quel est le chiffre d'affaires par ville ?"])


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/ask")
def ask(payload: AskRequest, agent: Text2SQLAgent = Depends(get_agent)) -> dict:
    return agent.ask(payload.question)
