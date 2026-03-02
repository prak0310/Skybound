from __future__ import annotations

from typing import Any, List, Dict

from services.llm import get_effective_api_key, get_llm_client


JsonDict = Dict[str, Any]


def _heuristic_questions(incident_state: JsonDict) -> list[str]:
    """
    Lightweight heuristic fallback based on missing / low-confidence fields.
    """
    qs: list[str] = []

    loc = incident_state.get("location") or {}
    loc_text = (loc.get("text") or "").strip() if isinstance(loc, dict) else ""
    loc_conf = float(loc.get("confidence", 0.0)) if isinstance(loc, dict) else 0.0
    if not loc_text or loc_conf < 0.7:
        qs.append("Can you confirm the exact building name or street address?")

    weapons = incident_state.get("weapons_involved") or {}
    if not bool(weapons.get("mentioned")):
        qs.append("Are there any weapons involved that you can see?")

    suspects = incident_state.get("suspects") or {}
    if not suspects.get("description"):
        qs.append("Can you describe what the suspect is wearing and how they look?")
    if not suspects.get("direction_of_travel"):
        qs.append("Can you tell me where the suspect is now or which way they went?")

    victims = incident_state.get("victims") or {}
    if not victims.get("condition"):
        qs.append("Is anyone injured or in immediate danger right now?")

    # Deduplicate while preserving order; keep it short.
    seen: set[str] = set()
    out: list[str] = []
    for q in qs:
        if q not in seen:
            seen.add(q)
            out.append(q)
        if len(out) >= 4:
            break
    return out or [
        "Can you tell me exactly where you are right now?",
        "Is anyone injured or in immediate danger?",
        "Are there any weapons or hazards we should know about?",
    ]


async def generate_dispatcher_questions(incident_state: JsonDict) -> list[str]:
    """
    Generate 2–4 short, operationally safe questions the dispatcher
    should ask next, prioritizing missing or low-confidence information.
    """
    base = _heuristic_questions(incident_state or {})

    if not get_effective_api_key():
        return base

    client = get_llm_client()
    try:
        prompt = (
            "You assist emergency dispatchers during live calls.\n"
            "Given the current incident state, propose the next best short questions "
            "for the dispatcher to ask.\n\n"
            "Rules:\n"
            "- 2 to 4 questions max.\n"
            "- Each question must be short, clear, and in plain language.\n"
            "- Focus on missing/uncertain information: exact location, weapons, suspect description and direction, "
            "victim condition, and any immediate danger.\n"
            "- Questions must be safe and neutral (no accusations, no advice, no speculation).\n"
            "- You MUST return only JSON in the form: {\"questions\": [\"...\", \"...\"]}.\n\n"
            f"Incident state JSON:\n{incident_state}\n"
        )
        resp = await client.extract_json(prompt=prompt)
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

        # Deduplicate and cap at 4.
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
        return base

