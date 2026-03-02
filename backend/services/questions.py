from __future__ import annotations

import asyncio
from typing import Any, List

from services.llm import get_effective_api_key, get_llm_client


def _fallback_questions(extraction: dict[str, Any]) -> list[str]:
    """
    Original heuristic question generator, kept as a safe fallback when
    OpenAI is not configured or a model call fails.
    """
    qs: list[str] = []
    loc_candidates = extraction.get("location_candidates") or []
    best_conf = float(loc_candidates[0].get("confidence", 0.0)) if loc_candidates else 0.0
    if best_conf < 0.70:
        qs.append("What’s the nearest landmark / MRT exit / cross street?")

    suspects = extraction.get("suspects") or {}
    if not suspects.get("description"):
        qs.append("Can you describe the suspect (clothing, height) and their direction of travel?")

    if not bool(extraction.get("weapons_mentioned")):
        qs.append("Are any weapons involved?")

    victims = extraction.get("victims") or {}
    if not victims.get("injuries"):
        qs.append("Is anyone injured or unconscious? Any bleeding or trouble breathing?")

    # Always provide at least a few core safety/clarification questions.
    if not qs:
        qs.extend(
            [
                "Can you tell me exactly where you are right now?",
                "Is anyone injured or in immediate danger?",
                "Are there any weapons or hazards we should know about?",
            ]
        )

    # Keep it short; pick top 3.
    return qs[:3]


async def suggested_questions(extraction: dict[str, Any], transcript_full: str) -> list[str]:
    """
    Generate 2–4 “next best questions” for the dispatcher.

    - If an OpenAI API key is configured, use the LLM to propose questions based
      on the extraction and transcript.
    - If anything goes wrong, fall back to the deterministic heuristic version.
    """
    base = _fallback_questions(extraction)

    # If no key is configured, stay fully offline/heuristic.
    if not get_effective_api_key():
        return base

    client = get_llm_client()
    try:
        # Provide both extraction JSON and a trimmed transcript window.
        prompt = (
            "You assist emergency dispatchers during live calls.\n"
            "Given the current extracted incident state and recent transcript, "
            "propose the next best clarifying questions for the dispatcher to ask.\n\n"
            "Rules:\n"
            "- 2 to 4 questions max.\n"
            "- Short, plain language.\n"
            "- Focus on missing/uncertain information (e.g., exact location, injuries, weapons, suspect details).\n"
            "- Be operationally safe and neutral (no accusations, no medical advice beyond asking for facts).\n"
            "- Do NOT include any explanation, only JSON.\n\n"
            "You MUST return a single JSON object of the form:\n"
            "{\n"
            '  \"questions\": [\"...\", \"...\"],\n'
            '  \"rationale\": [\"short reason 1\", \"short reason 2\"]\n'
            "}\n\n"
            f"Extraction JSON:\n{extraction}\n\n"
            "Recent transcript (may be partial):\n"
            f"{transcript_full[-1200:]}\n"
        )

        resp = await asyncio.wait_for(client.extract_json(prompt=prompt), timeout=2.5)
        raw_qs = resp.get("questions", [])
        if not isinstance(raw_qs, list):
            return base

        cleaned: List[str] = []
        for q in raw_qs:
            s = str(q).strip()
            if s:
                cleaned.append(s)
        if not cleaned:
            return base

        # Keep at most 4 and avoid duplicates.
        seen: set[str] = set()
        out: list[str] = []
        for q in cleaned:
            if q not in seen:
                seen.add(q)
                out.append(q)
            if len(out) >= 4:
                break
        return out or base
    except Exception:
        # On any error, quietly fall back to heuristics.
        return base

