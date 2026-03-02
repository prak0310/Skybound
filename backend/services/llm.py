from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Protocol

from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()


class LLMClient(Protocol):
    async def extract_json(self, *, prompt: str) -> dict[str, Any]:
        """
        Run a text-only extraction call that returns structured JSON.
        """
        ...


_RUNTIME_API_KEY: str | None = None


def set_runtime_api_key(api_key: str | None) -> None:
    """
    Override the OpenAI API key for the current process.

    This is used by POST /api/settings/key so that demos can paste a key at runtime.
    The key is never written to disk.
    """
    global _RUNTIME_API_KEY
    _RUNTIME_API_KEY = api_key


def get_effective_api_key() -> str | None:
    """
    Resolve the API key to use, preferring the in-memory override, then env.
    """
    if _RUNTIME_API_KEY:
        return _RUNTIME_API_KEY
    env_key = os.getenv("OPENAI_API_KEY", "").strip()
    return env_key or None


def get_text_model_name() -> str:
    """
    Resolve the text model name used for extraction / questions.

    OPENAI_TEXT_MODEL has precedence, then OPENAI_MODEL, then a sensible default.
    """
    explicit = os.getenv("OPENAI_TEXT_MODEL") or os.getenv("OPENAI_MODEL")
    if explicit:
        return explicit.strip()
    # Default: lightweight GPT‑4o family model suitable for reasoning + JSON tools.
    return "gpt-4o-mini"


@dataclass
class MockLLMClient:
    """Offline-safe mock that returns deterministic placeholders."""

    async def extract_json(self, *, prompt: str) -> dict[str, Any]:
        # Intentionally minimal: the MVP uses heuristic extraction by default.
        # This adapter exists so a real LLM can be swapped in later.
        return {
            "mode": "mock",
            "note": "Heuristic extraction is active; no external LLM call was made.",
        }


@dataclass
class OpenAILLMClient:
    """
    Thin async wrapper around the OpenAI text API for JSON-style extraction.
    """

    api_key: str
    model: str

    async def extract_json(self, *, prompt: str) -> dict[str, Any]:
        """
        Call the OpenAI chat/completions endpoint with a system prompt that
        enforces well‑formed JSON. If parsing fails, a minimal error dict is returned.
        """
        client = OpenAI(api_key=self.api_key)

        # We use the standard chat.completions API and ask for pure JSON.
        # This runs in a threadpool so we don't block the event loop.
        import asyncio
        import json

        loop = asyncio.get_running_loop()

        def _call() -> dict[str, Any]:
            resp = client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a structured extraction engine. "
                            "ALWAYS respond with a single JSON object and nothing else. "
                            "Do not include explanations or markdown, only JSON."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0,
                timeout=8,
            )
            content = resp.choices[0].message.content or ""
            try:
                return json.loads(content)
            except Exception:
                # Best‑effort fallback: wrap raw content so callers can inspect it.
                return {"_raw": content, "_error": "Failed to parse JSON from model response."}

        return await loop.run_in_executor(None, _call)


def get_llm_client() -> LLMClient:
    """
    Factory that returns either a real OpenAI‑backed client (when configured)
    or a mock client that never leaves the box.
    """
    api_key = get_effective_api_key()
    if not api_key:
        return MockLLMClient()
    model = get_text_model_name()
    return OpenAILLMClient(api_key=api_key, model=model)


