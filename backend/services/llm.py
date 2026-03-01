from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Protocol


class LLMClient(Protocol):
    async def extract_json(self, *, prompt: str) -> dict[str, Any]:
        ...


@dataclass
class MockLLMClient:
    """Offline-safe mock that returns deterministic placeholders."""

    async def extract_json(self, *, prompt: str) -> dict[str, Any]:
        # Intentionally minimal: the MVP uses heuristic extraction by default.
        # This adapter exists so a real LLM can be swapped in later.
        return {"mode": "mock", "note": "Heuristic extraction is active; no external LLM call was made."}


def get_llm_client() -> LLMClient:
    mode = os.getenv("SIGNALSANCTUM_LLM_MODE", "mock").lower().strip()
    # Future: wire real provider if mode == "openai"/etc, but keep mock default.
    return MockLLMClient()

