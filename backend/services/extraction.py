from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Optional

from models import IncidentType, Priority


@dataclass(frozen=True)
class GazetteerPlace:
    text: str
    lat: float
    lng: float


class Gazetteer:
    def __init__(self, places: list[GazetteerPlace]) -> None:
        self.places = places

    @staticmethod
    def load(path: Path) -> "Gazetteer":
        raw = json.loads(path.read_text(encoding="utf-8"))
        places: list[GazetteerPlace] = []
        for item in raw:
            places.append(GazetteerPlace(text=item["text"], lat=item["lat"], lng=item["lng"]))
        return Gazetteer(places)


_RE_MINUTES_AGO = re.compile(r"\b(\d{1,2})\s*(?:minutes?|mins?)\s+ago\b", re.IGNORECASE)


def parse_minutes_ago(text: str) -> Optional[int]:
    m = _RE_MINUTES_AGO.search(text)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def _token_overlap_score(a: str, b: str) -> float:
    ta = {t for t in re.findall(r"[a-z0-9]+", _norm(a)) if len(t) > 2}
    tb = {t for t in re.findall(r"[a-z0-9]+", _norm(b)) if len(t) > 2}
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    denom = max(1, min(len(ta), len(tb)))
    return inter / denom


def _incident_type_from_text(text: str) -> IncidentType:
    t = text.lower()
    if any(k in t for k in ["smoke", "fire", "flames", "burning", "explosion"]):
        return IncidentType.FIRE
    if any(k in t for k in ["knife", "gun", "shoot", "stab", "attacking", "fight", "threaten"]):
        return IncidentType.VIOLENCE
    if any(k in t for k in ["bleeding", "unconscious", "not breathing", "heart attack", "collapse", "seizure"]):
        return IncidentType.MEDICAL
    if any(k in t for k in ["robbed", "robbery", "stolen", "steal", "theft", "snatch"]):
        return IncidentType.THEFT
    if any(k in t for k in ["car crash", "accident", "collision", "knocked down", "hit by a car"]):
        return IncidentType.TRAFFIC
    if any(k in t for k in ["suicidal", "self-harm", "kill myself", "jump", "overdose"]):
        return IncidentType.MENTAL_HEALTH
    return IncidentType.OTHER


def _weapons_mentioned(text: str) -> bool:
    t = text.lower()
    return any(k in t for k in ["knife", "gun", "pistol", "rifle", "machete", "bomb", "weapon", "stab", "shoot"])


def _extract_direction(text: str) -> Optional[str]:
    m = re.search(r"\b(?:heading|going|ran|running|walked)\s+(?:towards|to)\s+([^.,;]+)", text, re.IGNORECASE)
    if m:
        return m.group(1).strip()[:80]
    m2 = re.search(r"\b(?:towards|to)\s+([^.,;]+)", text, re.IGNORECASE)
    if m2:
        return m2.group(1).strip()[:80]
    return None


def _extract_vehicle(text: str) -> Optional[str]:
    m = re.search(
        r"\b(blue|black|white|silver|red)?\s*(car|van|motorbike|bike|taxi|truck)\b",
        text,
        re.IGNORECASE,
    )
    if not m:
        return None
    return " ".join([p for p in m.groups() if p]).strip()


def _extract_count(text: str, kind: str) -> Optional[int]:
    # Simple patterns: "one man", "2 people", "three guys"
    t = text.lower()
    word_to_num = {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
    }
    m = re.search(rf"\b(\d+)\s+{kind}\b", t)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            pass
    m2 = re.search(rf"\b(one|two|three|four|five|six)\s+{kind}\b", t)
    if m2:
        return word_to_num.get(m2.group(1))
    return None


def extract_entities(
    transcript_full: str,
    last_segment_text: str,
    gazetteer: Gazetteer,
) -> dict[str, Any]:
    full = transcript_full.strip()
    seg = last_segment_text.strip()
    combined = f"{full}\n{seg}".strip()

    incident_type = _incident_type_from_text(combined)
    weapons = _weapons_mentioned(combined)

    hazards: list[str] = []
    t = combined.lower()
    if weapons:
        hazards.append("weapon")
    if any(k in t for k in ["crowd", "many people", "packed"]):
        hazards.append("crowd")
    if any(k in t for k in ["gas", "chemical", "leak"]):
        hazards.append("hazmat")
    if any(k in t for k in ["smoke", "fire", "flames"]):
        hazards.append("smoke/fire")

    direction = _extract_direction(seg) or _extract_direction(full) or None
    vehicle = _extract_vehicle(seg) or _extract_vehicle(full) or None

    suspect_count = _extract_count(combined, r"(?:suspects?|men|guys|people|person)")
    victim_count = _extract_count(combined, r"(?:victims?|people|person|friend)")

    suspects: dict[str, Any] = {"count": suspect_count or 1 if "suspect" in t else suspect_count}
    victims: dict[str, Any] = {"count": victim_count}

    # Add a few heuristic descriptors if present.
    desc_m = re.search(r"\b(male|female|man|woman)\b[^.]{0,40}\b(hoodie|jacket|shirt|cap)\b", combined, re.IGNORECASE)
    if desc_m:
        suspects["description"] = desc_m.group(0).strip()[:120]
    if direction:
        suspects["direction"] = direction
    if vehicle:
        suspects["vehicle"] = vehicle

    if any(k in t for k in ["bleeding", "blood"]):
        victims["injuries"] = "bleeding"
    elif any(k in t for k in ["unconscious", "not breathing"]):
        victims["injuries"] = "unconscious/not breathing"

    # Gazetteer matching: contains or fuzzy similarity.
    loc_candidates: list[dict[str, Any]] = []
    combined_norm = _norm(combined)
    seg_norm = _norm(seg)
    for place in gazetteer.places:
        p = place.text
        p_norm = _norm(p)
        if p_norm in combined_norm or p_norm in seg_norm:
            conf = 0.82
        else:
            sim = max(_similar(p, seg), _similar(p, combined))
            overlap = max(_token_overlap_score(p, seg), _token_overlap_score(p, combined))
            conf = 0.0
            if sim >= 0.78:
                conf = 0.60 + (sim - 0.78) * 1.2  # 0.60..~0.86
            elif overlap >= 0.66:
                # Allow partial mentions like "Clementi MRT station" to map to
                # known entries such as "Clementi MRT exit B".
                conf = 0.74
        if conf > 0:
            loc_candidates.append(
                {
                    "text": p,
                    "lat": place.lat,
                    "lng": place.lng,
                    "confidence": float(min(0.92, conf)),
                }
            )

    loc_candidates.sort(key=lambda c: c["confidence"], reverse=True)
    loc_candidates = loc_candidates[:5]

    # If caller says "near X" where X isn't in gazetteer, keep as text-only candidate.
    near_m = re.search(r"\b(?:at|near|outside|in front of|behind)\s+([^.,;]{4,60})", seg, re.IGNORECASE)
    if near_m:
        phrase = near_m.group(1).strip()
        if not any(_similar(phrase, c["text"]) > 0.9 for c in loc_candidates):
            loc_candidates.insert(
                0,
                {
                    "text": phrase,
                    "lat": None,
                    "lng": None,
                    "confidence": 0.45,
                },
            )

    # Priority here is a placeholder; final priority is computed in scoring rules.
    priority_guess = Priority.P3
    if weapons or incident_type in {IncidentType.FIRE, IncidentType.VIOLENCE}:
        priority_guess = Priority.P1
    elif incident_type in {IncidentType.MEDICAL, IncidentType.TRAFFIC, IncidentType.MENTAL_HEALTH}:
        priority_guess = Priority.P2

    return {
        "location_candidates": loc_candidates,
        "incident_type": incident_type.value,
        "priority": priority_guess.value,
        "suspects": suspects,
        "victims": victims,
        "weapons_mentioned": weapons,
        "safety_hazards": hazards,
    }

