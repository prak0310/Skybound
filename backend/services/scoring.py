from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from models import (
    CallerHistory,
    CallerIdAttestation,
    IncidentType,
    Priority,
    Scenario,
    SensorEvent,
    SensorType,
)


@dataclass
class ConsistencyState:
    last_best_location: Optional[str] = None
    location_changes: int = 0


def _priority_rank(p: Priority) -> int:
    # Smaller is more urgent.
    return {"P1": 1, "P2": 2, "P3": 3}[p.value]


def _raise_priority(current: Priority, target: Priority) -> Priority:
    return current if _priority_rank(current) <= _priority_rank(target) else target


def recommend_dispatch(extraction: dict[str, Any]) -> tuple[Priority, list[str], list[str]]:
    incident_type = IncidentType(extraction.get("incident_type", IncidentType.OTHER.value))
    weapons = bool(extraction.get("weapons_mentioned"))
    victims = extraction.get("victims") or {}
    injuries = str(victims.get("injuries") or "").lower()
    text_hazards = [str(x).lower() for x in (extraction.get("safety_hazards") or [])]

    units: list[str] = []
    reasons: list[str] = []

    priority = Priority.P3

    def add(unit: str) -> None:
        if unit not in units:
            units.append(unit)

    if weapons:
        priority = Priority.P1
        add("Police Patrol x2")
        reasons.append("Weapon mentioned")
    if incident_type == IncidentType.VIOLENCE:
        priority = Priority.P1
        add("Police Patrol x2")
        reasons.append("Active violence keywords")
    if incident_type == IncidentType.FIRE:
        priority = Priority.P1
        add("Fire Engine x1")
        add("Rescue Unit x1")
        reasons.append("Fire/smoke reported")
    if incident_type == IncidentType.MEDICAL:
        if any(k in injuries for k in ["not breathing", "unconscious", "bleeding"]):
            priority = Priority.P1
            reasons.append("Critical injury/medical keywords")
        else:
            priority = _raise_priority(priority, Priority.P2)
            reasons.append("Medical assistance likely needed")
        add("Ambulance x1")
    if incident_type == IncidentType.MENTAL_HEALTH:
        priority = _raise_priority(priority, Priority.P2)
        add("Mental Health Crisis Team x1")
        add("Ambulance x1")
        reasons.append("Mental health/self-harm keywords")
        if weapons or "weapon" in text_hazards:
            add("Police Patrol x1")
            reasons.append("Scene safety risk")
    if incident_type == IncidentType.TRAFFIC:
        priority = _raise_priority(priority, Priority.P2)
        add("Ambulance x1")
        add("Police Traffic x1")
        reasons.append("Traffic collision keywords")
    if incident_type == IncidentType.THEFT:
        priority = _raise_priority(priority, Priority.P2)
        add("Police Patrol x1")
        reasons.append("Theft/robbery keywords")

    # Injury reported implies ambulance even for violence/fire.
    if any(k in injuries for k in ["bleeding", "unconscious", "not breathing"]):
        add("Ambulance x1")
        if "Injury reported" not in reasons:
            reasons.append("Injury reported")

    # If nothing matched, keep minimal response.
    if not units:
        add("Police Patrol x1")
        reasons.append("Insufficient details; default to welfare check")

    return priority, units, reasons[:6]


def priority_from_risk(risk_score: int) -> Priority:
    """Map authenticity risk score to priority bands.

    Mapping:
    - P1 (highest): 70..100
    - P2 (medium): 40..69
    - P3 (low): 0..39
    """
    score = max(0, min(100, int(risk_score)))
    if score >= 70:
        return Priority.P1
    if score >= 40:
        return Priority.P2
    return Priority.P3


def _sensor_support_score(incident_type: IncidentType, sensors: list[SensorEvent]) -> float:
    if not sensors:
        return 0.0
    types = {s.sensor_type for s in sensors}
    if incident_type == IncidentType.FIRE:
        if SensorType.FIRE_ALARM in types or SensorType.TEMPERATURE_SPIKE in types:
            return 1.0
    if incident_type in {IncidentType.VIOLENCE, IncidentType.THEFT}:
        if SensorType.MOTION_SPIKE in types or SensorType.AUDIO_SPIKE in types:
            return 0.8
    if incident_type == IncidentType.TRAFFIC:
        if SensorType.AUDIO_SPIKE in types or SensorType.POWER_OUTAGE in types:
            return 0.6
    if incident_type in {IncidentType.MEDICAL, IncidentType.MENTAL_HEALTH}:
        if SensorType.MOTION_SPIKE in types:
            return 0.5
    return 0.3


def compute_authenticity_risk(
    *,
    now: datetime,
    scenario: Scenario,
    caller_id_attestation: CallerIdAttestation,
    caller_history: Optional[CallerHistory],
    extraction: dict[str, Any],
    sensors: list[SensorEvent],
    markers: dict[str, Any],
    consistency: ConsistencyState,
    sensor_feed_available: bool,
    verification_requested: bool,
) -> tuple[int, list[str], float, ConsistencyState]:
    incident_type = IncidentType(extraction.get("incident_type", IncidentType.OTHER.value))
    loc_candidates = extraction.get("location_candidates") or []
    best_loc = loc_candidates[0]["text"] if loc_candidates else None

    if best_loc and consistency.last_best_location and best_loc.lower() != consistency.last_best_location.lower():
        consistency.location_changes += 1
    if best_loc:
        consistency.last_best_location = best_loc

    risk = 18.0
    reasons: list[str] = []

    # 1) Caller metadata
    if caller_id_attestation == CallerIdAttestation.UNKNOWN:
        risk += 16
        reasons.append("Caller ID attestation unknown")
    elif caller_id_attestation == CallerIdAttestation.PARTIAL:
        risk += 6
        reasons.append("Caller ID attestation partial")
    else:
        risk -= 4
        reasons.append("Caller ID attestation verified")

    # 2) Caller history
    if caller_history:
        total = max(1, int(caller_history.total_calls))
        suspicious = max(0, int(caller_history.suspicious_calls))
        rate = suspicious / total
        if suspicious >= 2 and rate >= 0.4:
            bump = 10 + min(18, rate * 30)
            risk += bump
            reasons.append("Caller has prior suspicious call history")
        else:
            reasons.append("No major caller history issues")

    # 3) Content consistency (heuristic)
    if consistency.location_changes >= 2:
        risk += 14
        reasons.append("Location changed multiple times")
    elif consistency.location_changes == 1:
        risk += 7
        reasons.append("Location changed once")
    else:
        reasons.append("Caller location consistent so far")

    # 4) Audio integrity markers (simulated)
    if bool(markers.get("replay_signature")):
        risk += 26
        reasons.append("Replay-like audio signature marker")

    # 5) Coordinated burst marker (simulated)
    if bool(markers.get("coordinated_burst")):
        risk += 10
        reasons.append("Coordinated burst marker")

    # 6) Cross-signal corroboration
    support = _sensor_support_score(incident_type, sensors) if sensor_feed_available else 0.0
    if sensor_feed_available:
        if support >= 0.8:
            risk -= 12
            reasons.append("Corroborating sensor signal nearby")
        elif support >= 0.5:
            risk -= 6
            reasons.append("Some sensor support nearby")
        else:
            # Small bump only — we are not treating it as disproof.
            risk += 6
            reasons.append("Weak/no sensor corroboration yet")
    else:
        reasons.append("Sensor feed unavailable")

    # 7) Scrutiny mode: dispatcher requested verification
    if verification_requested:
        risk += 4
        reasons.append("Verification requested; elevated scrutiny")

    # Scenario shaping for demo polish (still explainable)
    if scenario == Scenario.REAL:
        risk -= 6
    elif scenario == Scenario.PRANK:
        risk += 10
    elif scenario == Scenario.SPOOF:
        risk += 14

    risk = max(0.0, min(100.0, risk))
    risk_i = int(round(risk))
    reasons = reasons[:6]
    corroboration_score = float(max(0.0, min(1.0, support)))
    return risk_i, reasons, corroboration_score, consistency

