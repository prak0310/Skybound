from __future__ import annotations

from typing import Any


def suggested_questions(extraction: dict[str, Any]) -> list[str]:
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

    # Keep it short; pick top 3.
    return qs[:3]

