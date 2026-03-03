from __future__ import annotations

from typing import Any, Dict

from services.llm import get_effective_api_key, get_llm_client


JsonDict = Dict[str, Any]


_SYSTEM_PROMPT = (
    "You are an AI assistant helping emergency dispatchers during live emergency calls.\n"
    "Your job is to analyze the call transcript and extract structured emergency information.\n"
    "You must NEVER generate normal conversation.\n"
    "You must ONLY return valid JSON matching the schema.\n\n"
    "Extract information from the transcript such as:\n"
    "- incident location\n"
    "- time reference: if the caller says e.g. '10 minutes ago' or '5 mins ago', set time_reference.type to MINUTES_AGO and time_reference.minutes_ago to that number; if the event is happening now, use NOW\n"
    "- emergency type\n"
    "- weapons mentioned\n"
    "- suspects\n"
    "- victims\n"
    "- vehicles\n"
    "- hazards\n"
    "- urgency level\n\n"
    "If information is unclear or not present, return null.\n"
    "Do NOT guess.\n"
    "Be conservative and accurate.\n"
    "Return only JSON.\n"
)


_USER_SCHEMA_HINT = """
You MUST return exactly one JSON object with this schema:

{
  "location": {
    "text": "string or null",
    "confidence": 0.0
  },

  "time_reference": {
    "type": "NOW | MINUTES_AGO | UNKNOWN",
    "minutes_ago": null
  },

  "incident_type": "MEDICAL | FIRE | VIOLENCE | THEFT | TRAFFIC | MENTAL_HEALTH | OTHER",

  "priority_level": "P1 | P2 | P3",

  "weapons_involved": {
    "mentioned": true,
    "type": "knife / gun / unknown / null"
  },

  "suspects": {
    "count": null,
    "description": "string or null",
    "direction_of_travel": "string or null"
  },

  "vehicles": {
    "type": "car / motorcycle / van / null",
    "color": "string or null",
    "plate_partial": "string or null"
  },

  "victims": {
    "count": null,
    "condition": "string or null"
  },

  "hazards": [
    "fire",
    "crowd",
    "weapon",
    "chemical",
    "unknown"
  ],

  "missing_information": [
    "exact_location",
    "suspect_description",
    "vehicle_details",
    "weapon_confirmation",
    "victim_condition"
  ]
}

If you are not sure about a value, use null or an empty list.
Do NOT add any extra keys.
"""


def _merge_text_additive(prev_s: str | None, new_s: str | None) -> str | None:
    """Merge two strings additively: prev + new, avoiding duplicate or overwrite."""
    if not (new_s and str(new_s).strip()):
        return prev_s
    new_s = str(new_s).strip()
    if not (prev_s and str(prev_s).strip()):
        return new_s
    prev_s = str(prev_s).strip()
    if new_s.lower() in prev_s.lower():
        return prev_s
    if prev_s.lower() in new_s.lower():
        return new_s
    return f"{prev_s}. {new_s}"


def _merge_incident_state(prev: JsonDict, new: JsonDict) -> JsonDict:
    """
    Merge new AI output into previous incident state without overwriting
    previously non-null values with nulls. For suspect description/direction
    and vehicle fields, merge additively (append new info) instead of overwriting.
    """

    if not prev:
        return new

    out: JsonDict = dict(prev)

    for key, value in new.items():
        if key not in out:
            out[key] = value
            continue

        prev_val = out[key]

        # Simple scalar merge: never overwrite non-null with null/empty.
        if isinstance(prev_val, (str, int, float)) or prev_val is None:
            if value is None or value == "":
                continue
            out[key] = value
            continue

        # Dict merge: recurse, with additive merge for text fields in suspects/vehicles.
        if isinstance(prev_val, dict) and isinstance(value, dict):
            if key == "suspects":
                merged = _merge_incident_state(prev_val, value)
                # Merge description and direction additively.
                for text_key in ("description", "direction_of_travel"):
                    p = merged.get(text_key) or (prev_val.get(text_key) if isinstance(prev_val, dict) else None)
                    n = value.get(text_key) if isinstance(value, dict) else None
                    merged[text_key] = _merge_text_additive(p, n)
                out[key] = merged
            elif key == "vehicles":
                out[key] = _merge_incident_state(prev_val, value)
            else:
                out[key] = _merge_incident_state(prev_val, value)
            continue

        # List merge: prefer new non-empty list, else keep previous.
        if isinstance(prev_val, list) and isinstance(value, list):
            out[key] = value or prev_val
            continue

        # Fallback: overwrite conservatively if new is truthy.
        if value:
            out[key] = value

    return out


def _validate_and_coerce(raw: JsonDict) -> JsonDict:
    """
    Coerce the raw model JSON into the expected schema, with safe defaults.
    """
    out: JsonDict = {}

    loc = raw.get("location") or {}
    if not isinstance(loc, dict):
        loc = {}
    text = loc.get("text")
    text_s = str(text).strip() if isinstance(text, str) and text.strip() else None
    try:
        conf = float(loc.get("confidence", 0.0))
    except Exception:
        conf = 0.0
    out["location"] = {
        "text": text_s,
        "confidence": max(0.0, min(1.0, conf)),
    }

    tref = raw.get("time_reference") or {}
    if not isinstance(tref, dict):
        tref = {}
    tref_type = str(tref.get("type") or "UNKNOWN").upper()
    if tref_type not in {"NOW", "MINUTES_AGO", "UNKNOWN"}:
        tref_type = "UNKNOWN"
    minutes_ago = tref.get("minutes_ago")
    try:
        minutes_ago_i = int(minutes_ago) if minutes_ago is not None else None
    except Exception:
        minutes_ago_i = None
    out["time_reference"] = {
        "type": tref_type,
        "minutes_ago": minutes_ago_i if tref_type == "MINUTES_AGO" else None,
    }

    itype = str(raw.get("incident_type") or "OTHER").upper()
    if itype not in {
        "MEDICAL",
        "FIRE",
        "VIOLENCE",
        "THEFT",
        "TRAFFIC",
        "MENTAL_HEALTH",
        "OTHER",
    }:
        itype = "OTHER"
    out["incident_type"] = itype

    pri = str(raw.get("priority_level") or "P3").upper()
    if pri not in {"P1", "P2", "P3"}:
        pri = "P3"
    out["priority_level"] = pri

    weapons = raw.get("weapons_involved") or {}
    if not isinstance(weapons, dict):
        weapons = {}
    mentioned = bool(weapons.get("mentioned"))
    wtype = weapons.get("type")
    wtype_s = str(wtype).lower().strip() if isinstance(wtype, str) else None
    if wtype_s not in {"knife", "gun", "unknown"}:
        wtype_s = None
    out["weapons_involved"] = {
        "mentioned": mentioned,
        "type": wtype_s,
    }

    suspects = raw.get("suspects") or {}
    if not isinstance(suspects, dict):
        suspects = {}
    try:
        s_count = int(suspects.get("count")) if suspects.get("count") is not None else None
    except Exception:
        s_count = None
    s_desc = suspects.get("description")
    s_desc_s = str(s_desc).strip() if isinstance(s_desc, str) and s_desc.strip() else None
    s_dir = suspects.get("direction_of_travel")
    s_dir_s = str(s_dir).strip() if isinstance(s_dir, str) and s_dir.strip() else None
    out["suspects"] = {
        "count": s_count,
        "description": s_desc_s,
        "direction_of_travel": s_dir_s,
    }

    vehicles = raw.get("vehicles") or {}
    if not isinstance(vehicles, dict):
        vehicles = {}
    v_type = vehicles.get("type")
    v_type_s = str(v_type).lower().strip() if isinstance(v_type, str) else None
    if v_type_s not in {"car", "motorcycle", "van"}:
        v_type_s = None
    v_color = vehicles.get("color")
    v_color_s = str(v_color).strip() if isinstance(v_color, str) and v_color.strip() else None
    v_plate = vehicles.get("plate_partial")
    v_plate_s = str(v_plate).strip() if isinstance(v_plate, str) and v_plate.strip() else None
    out["vehicles"] = {
        "type": v_type_s,
        "color": v_color_s,
        "plate_partial": v_plate_s,
    }

    victims = raw.get("victims") or {}
    if not isinstance(victims, dict):
        victims = {}
    try:
        v_count = int(victims.get("count")) if victims.get("count") is not None else None
    except Exception:
        v_count = None
    v_cond = victims.get("condition")
    v_cond_s = str(v_cond).strip() if isinstance(v_cond, str) and v_cond.strip() else None
    out["victims"] = {
        "count": v_count,
        "condition": v_cond_s,
    }

    hazards_raw = raw.get("hazards") or []
    hazards: list[str] = []
    if isinstance(hazards_raw, list):
        for h in hazards_raw:
            s = str(h).lower().strip()
            if s in {"fire", "crowd", "weapon", "chemical", "unknown"} and s not in hazards:
                hazards.append(s)
    out["hazards"] = hazards

    missing_raw = raw.get("missing_information") or []
    missing: list[str] = []
    allowed_missing = {
        "exact_location",
        "suspect_description",
        "vehicle_details",
        "weapon_confirmation",
        "victim_condition",
    }
    if isinstance(missing_raw, list):
        for m in missing_raw:
            s = str(m).strip()
            if s in allowed_missing and s not in missing:
                missing.append(s)
    out["missing_information"] = missing

    return out


async def extract_incident_information(transcript: str, previous_state: JsonDict | None) -> JsonDict:
    """
    Core entrypoint used by the live-call assistant.

    - Sends the latest transcript window to OpenAI.
    - Validates and coerces the JSON into the expected schema.
    - Merges it conservatively with the previous incident state.
    """
    transcript = (transcript or "").strip()
    prev = previous_state or {}

    if not transcript:
        return prev

    if not get_effective_api_key():
        # No key: return the previous state unchanged.
        return prev

    client = get_llm_client()
    prompt = (
        _SYSTEM_PROMPT
        + "\n\n"
        + _USER_SCHEMA_HINT
        + "\n\n"
        + "Transcript (may be partial, last 60–90 seconds):\n"
        + transcript[-2000:]
    )

    try:
        raw = await client.extract_json(prompt=prompt)
        if not isinstance(raw, dict):
            return prev
        coerced = _validate_and_coerce(raw)
        return _merge_incident_state(prev, coerced)
    except Exception:
        # On any error, keep previous state.
        return prev

