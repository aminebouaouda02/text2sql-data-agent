"""LLM provider abstraction.

The agent only depends on the small `LLMClient` protocol below
(`chat(messages) -> str`), so swapping Groq for another provider later
means writing one small class, not touching the agent.
"""
from __future__ import annotations

import os
from typing import Protocol, Sequence

Message = dict  # {"role": "system"|"user"|"assistant", "content": str}

DEFAULT_MODEL = "qwen/qwen3.8-27b"


class LLMClient(Protocol):
    def chat(self, messages: Sequence[Message]) -> str:
        """Send a chat conversation and return the assistant's text."""
        ...


class GroqLLM:
    """Groq-hosted LLM accessed through the official `groq` SDK."""

    def __init__(self, model: str | None = None, api_key: str | None = None):
        from groq import Groq  # imported lazily so tests need no SDK/key

        api_key = api_key or os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GROQ_API_KEY is not set. Copy .env.example to .env and "
                "fill in your Groq API key."
            )
        self.model = model or os.environ.get("GROQ_MODEL", DEFAULT_MODEL)
        self._client = Groq(api_key=api_key)

    def chat(self, messages: Sequence[Message]) -> str:
        response = self._client.chat.completions.create(
            model=self.model,
            messages=list(messages),
            temperature=0.0,
            # SQL replies are short; a modest cap also keeps each request
            # comfortably inside free-tier per-minute token budgets.
            max_tokens=800,
        )
        return response.choices[0].message.content or ""
