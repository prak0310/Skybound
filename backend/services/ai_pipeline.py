from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any
import asyncio

from models import IncidentType, Priority
from services.llm import get_effective_api_key, get_llm_client


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(v)))


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, (a or "").lower().strip(), (b or "").lower().strip()).ratio()


def _safe_incident_type(raw: str, fallback: str) -> str:
    allowed = {x.value for x in IncidentType}
    return raw if raw in allowed else fallback


def _safe_priority(raw: str) -> str:
    return raw if raw in {Priority.P1.value, Priority.P2.value, Priority.P3.value} else Priority.P3.value


def _safe_loc_candidates(
    raw: Any,
    gazetteer_places: list[dict[str, Any]],
    fallback: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return fallback
    out: list[dict[str, Any]] = []
    for item in raw[:5]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        lat = item.get("lat")
        lng = item.get("lng")
        conf = item.get("confidence", 0.5)
        try:
            conf_f = float(conf)
        except Exception:
            conf_f = 0.5
        conf_f = max(0.0, min(1.0, conf_f))

        # Snap to gazetteer when model text is similar, to reduce hallucinated coordinates.
        best = None
        best_s = 0.0
        for p in gazetteer_places:
            s = _sim(text, str(p.get("text") or ""))
            if s > best_s:
                best_s = s
                best = p
        if best and best_s >= 0.84:
            out.append(
                {
                    "text": best["text"],
                    "lat": best.get("lat"),
                    "lng": best.get("lng"),
                    "confidence": max(conf_f, 0.72),
                }
            )
        else:
            out.append(
                {
                    "text": text[:120],
                    "lat": float(lat) if isinstance(lat, (int, float)) else None,
                    "lng": float(lng) if isinstance(lng, (int, float)) else None,
                    "confidence": conf_f,
                }
            )
    return out or fallback


async def extract_entities_ai(
    *,
    transcript_full: str,
    last_segment_text: str,
    heuristic_extraction: dict[str, Any],
    gazetteer_places: list[dict[str, Any]],
) -> dict[str, Any]:
    if not get_effective_api_key():
        return heuristic_extraction
    try:
        client = get_llm_client()
        prompt = (
            "You are an emergency-call information extraction engine.\n"
            "Return ONLY one JSON object, no markdown.\n\n"
            "Output schema:\n"
            "{\n"
            '  "incident_type": "MEDICAL|FIRE|VIOLENCE|THEFT|TRAFFIC|MENTAL_HEALTH|OTHER",\n'
            '  "location_candidates": [{"text": string, "lat": number|null, "lng": number|null, "confidence": number}],\n'
            '  "suspects": {"count": number|null, "description": string|null, "direction": string|null, "vehicle": string|null},\n'
            '  "victims": {"count": number|null, "injuries": string|null},\n'
            '  "weapons_mentioned": boolean,\n'
            '  "safety_hazards": [string],\n'
            '  "priority": "P1|P2|P3"\n'
            "}\n\n"
            f"Recent segment:\n{last_segment_text}\n\n"
            f"Transcript so far:\n{transcript_full[-2500:]}\n\n"
            f"Gazetteer places (prefer these names/coords):\n{gazetteer_places[:80]}\n"
        )
        resp = await asyncio.wait_for(client.extract_json(prompt=prompt), timeout=4.0)
        out = dict(heuristic_extraction)
        out["incident_type"] = _safe_incident_type(str(resp.get("incident_type") or ""), out["incident_type"])
        out["location_candidates"] = _safe_loc_candidates(resp.get("location_candidates"), gazetteer_places, out.get("location_candidates") or [])
        out["suspects"] = resp.get("suspects") if isinstance(resp.get("suspects"), dict) else out.get("suspects") or {}
        out["victims"] = resp.get("victims") if isinstance(resp.get("victims"), dict) else out.get("victims") or {}
        out["weapons_mentioned"] = bool(resp.get("weapons_mentioned", out.get("weapons_mentioned")))
        hazards = resp.get("safety_hazards")
        out["safety_hazards"] = [str(x) for x in hazards[:8]] if isinstance(hazards, list) else out.get("safety_hazards") or []
        out["priority"] = _safe_priority(str(resp.get("priority") or out.get("priority") or "P3"))
        return out
    except Exception:
        return heuristic_extraction


@dataclass
class DispatchOut:
    units: list[str]
    reasons: list[str]


async def recommend_dispatch_ai(
    *,
    extraction: dict[str, Any],
    transcript_full: str,
    fallback_units: list[str],
    fallback_reasons: list[str],
) -> DispatchOut:
    if not get_effective_api_key():
        return DispatchOut(units=fallback_units, reasons=fallback_reasons)
    try:
        client = get_llm_client()
        prompt = (
            "You are dispatch support AI. Return only JSON.\n"
            "Schema: {\"units\": [string], \"reasoning\": [string]}\n"
            "Keep max 6 units and max 6 reasons.\n"
            f"Extraction:\n{extraction}\n\n"
            f"Transcript:\n{transcript_full[-2200:]}\n"
        )
        resp = await asyncio.wait_for(client.extract_json(prompt=prompt), timeout=3.0)
        units = [str(x) for x in (resp.get("units") or []) if str(x).strip()][:6]
        reasons = [str(x) for x in (resp.get("reasoning") or []) if str(x).strip()][:6]
        if not units:
            return DispatchOut(units=fallback_units, reasons=fallback_reasons)
        return DispatchOut(units=units, reasons=reasons or fallback_reasons)
    except Exception:
        return DispatchOut(units=fallback_units, reasons=fallback_reasons)


@dataclass
class RiskOut:
    risk_score: int
    reasons: list[str]


async def score_authenticity_ai(
    *,
    extraction: dict[str, Any],
    transcript_full: str,
    caller_id_attestation: str,
    caller_total_calls: int,
    caller_suspicious_calls: int,
    markers: dict[str, Any],
    sensor_feed_available: bool,
    corroboration_score: float,
    fallback_risk: int,
    fallback_reasons: list[str],
) -> RiskOut:
    if not get_effective_api_key():
        return RiskOut(risk_score=fallback_risk, reasons=fallback_reasons)
    try:
        client = get_llm_client()
        prompt = (
            "You assess call authenticity risk for dispatch triage.\n"
            "Return only JSON with schema:\n"
            '{"risk_score": number(0-100), "reasons": [string]}\n'
            "Risk means suspiciousness (higher = more suspicious). Keep <= 6 reasons.\n"
            f"Extraction:\n{extraction}\n"
            f"Transcript:\n{transcript_full[-2200:]}\n"
            f"Caller attestation: {caller_id_attestation}\n"
            f"Caller history total={caller_total_calls}, suspicious={caller_suspicious_calls}\n"
            f"Markers: {markers}\n"
            f"Sensor feed available: {sensor_feed_available}\n"
            f"Corroboration score(0-1): {corroboration_score}\n"
        )
        resp = await asyncio.wait_for(client.extract_json(prompt=prompt), timeout=3.0)
        risk = _clamp(resp.get("risk_score", fallback_risk), 0, 100)
        reasons_raw = resp.get("reasons")
        reasons = [str(x) for x in reasons_raw[:6]] if isinstance(reasons_raw, list) else fallback_reasons
        return RiskOut(risk_score=risk, reasons=reasons or fallback_reasons)
    except Exception:
        return RiskOut(risk_score=fallback_risk, reasons=fallback_reasons)


async def rerank_cctv_ai(
    *,
    transcript_full: str,
    location_text: str,
    window_start_iso: str,
    window_end_iso: str,
    cameras: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not get_effective_api_key() or not cameras:
        return cameras
    try:
        client = get_llm_client()
        prompt = (
            "Rank CCTV cameras by likely relevance for this incident.\n"
            "Return only JSON: {\"ordered_camera_ids\": [\"...\"]}\n"
            f"Location: {location_text}\n"
            f"Window: {window_start_iso} to {window_end_iso}\n"
            f"Transcript:\n{transcript_full[-1800:]}\n"
            f"Cameras:\n{cameras}\n"
        )
        resp = await asyncio.wait_for(client.extract_json(prompt=prompt), timeout=2.5)
        ids = [str(x) for x in (resp.get("ordered_camera_ids") or [])]
        if not ids:
            return cameras
        by_id = {c.get("camera_id"): c for c in cameras}
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for cid in ids:
            if cid in by_id and cid not in seen:
                out.append(by_id[cid])
                seen.add(cid)
        for c in cameras:
            cid = str(c.get("camera_id") or "")
            if cid and cid not in seen:
                out.append(c)
        return out
    except Exception:
        return cameras

