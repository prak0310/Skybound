from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import WebSocket
from sqlmodel import Session, select

from models import (
    AuditActor,
    AuditEvent,
    CallSegment,
    CallSession,
    CallerIdAttestation,
    Camera,
    Incident,
    IncidentStatus,
    IncidentType,
    Priority,
    Scenario,
    SensorEvent,
    SensorType,
)
from services.cctv import compute_time_window, select_nearby_cameras
from services.extraction import Gazetteer, extract_entities
from services.ai_pipeline import (
    extract_entities_ai,
    recommend_dispatch_ai,
    rerank_cctv_ai,
    score_authenticity_ai,
)
from services.questions import suggested_questions
from services.scoring import ConsistencyState, compute_authenticity_risk, priority_from_risk, recommend_dispatch
from services.seed import upsert_caller_history


@dataclass
class ScenarioData:
    scenario: Scenario
    caller_number: str
    caller_id_attestation: CallerIdAttestation
    segments: list[dict[str, Any]]
    markers: dict[str, Any]
    sensor_feed: list[dict[str, Any]]


def load_scenario(data_dir: Path, scenario: Scenario) -> ScenarioData:
    path = data_dir / "scenarios" / f"{scenario.value.lower()}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    return ScenarioData(
        scenario=Scenario(raw["scenario"]),
        caller_number=raw["caller_number"],
        caller_id_attestation=CallerIdAttestation(raw["caller_id_attestation"]),
        segments=raw["segments"],
        markers=raw.get("markers") or {},
        sensor_feed=raw.get("sensor_feed") or [],
    )


@dataclass
class CallRun:
    call_session_id: str
    incident_id: str
    scenario: Scenario
    markers: dict[str, Any]
    segments: list[dict[str, Any]]
    sensor_feed: list[dict[str, Any]]
    sensor_feed_available: bool
    cctv_available: bool
    verification_requested: bool = False
    pinned_camera_id: Optional[str] = None
    started_at: datetime = field(default_factory=lambda: datetime.utcnow())
    consistency: ConsistencyState = field(default_factory=ConsistencyState)
    sent_segment_ids: set[int] = field(default_factory=set)
    emitted_sensor_offsets: set[int] = field(default_factory=set)
    websockets: set[WebSocket] = field(default_factory=set)
    task: Optional[asyncio.Task] = None


class SimulatorManager:
    def __init__(self, *, data_dir: Path, media_dir: Path) -> None:
        self.data_dir = data_dir
        self.media_dir = media_dir
        self._runs: dict[str, CallRun] = {}
        self._lock = asyncio.Lock()

        self._gazetteer = Gazetteer.load(self.data_dir / "gazetteer.json")

    async def start_run(
        self,
        *,
        session: Session,
        scenario: Scenario,
        sensor_feed_available: bool,
        cctv_available: bool,
    ) -> tuple[str, str]:
        s = load_scenario(self.data_dir, scenario)

        incident = Incident(
            status=IncidentStatus.NEW,
            incident_type=IncidentType.OTHER,
            priority=Priority.P3,
        )
        session.add(incident)
        session.commit()
        session.refresh(incident)

        call = CallSession(
            incident_id=incident.id,
            caller_number=s.caller_number,
            caller_id_attestation=s.caller_id_attestation,
            scenario=s.scenario,
            start_time=datetime.utcnow(),
            transcript_full="",
        )
        session.add(call)
        session.commit()
        session.refresh(call)

        # Persist segments (for audit/replay/demo).
        for seg in s.segments:
            session.add(
                CallSegment(
                    call_session_id=call.id,
                    t_offset_sec=int(seg["t_offset_sec"]),
                    text=str(seg["text"]),
                    audio_path=seg.get("audio_path"),
                )
            )
        session.commit()

        # Seed caller history (demo shaping).
        if scenario == Scenario.PRANK:
            upsert_caller_history(
                session,
                caller_number=s.caller_number,
                total_calls_add=3,
                suspicious_calls_add=2,
                notes="Prior prank-like calls reported by dispatch.",
            )
        elif scenario == Scenario.SPOOF:
            upsert_caller_history(
                session,
                caller_number=s.caller_number,
                total_calls_add=2,
                suspicious_calls_add=1,
                notes="Possible replay/spoof pattern; monitor closely.",
            )
        else:
            upsert_caller_history(session, caller_number=s.caller_number, total_calls_add=1, suspicious_calls_add=0)

        async with self._lock:
            run = CallRun(
                call_session_id=call.id,
                incident_id=incident.id,
                scenario=scenario,
                markers=s.markers,
                segments=s.segments,
                sensor_feed=s.sensor_feed,
                sensor_feed_available=sensor_feed_available,
                cctv_available=cctv_available,
            )
            self._runs[call.id] = run
            run.task = asyncio.create_task(self._stream_loop(call_session_id=call.id))

        # Initial audit
        session.add(
            AuditEvent(
                incident_id=incident.id,
                actor=AuditActor.SYSTEM,
                event_type="CALL_STARTED",
                details={
                    "scenario": scenario.value,
                    "call_session_id": call.id,
                    "sensor_feed_available": sensor_feed_available,
                    "cctv_available": cctv_available,
                },
            )
        )
        session.commit()

        return incident.id, call.id

    async def stop_run(self, *, session: Session, call_session_id: str) -> None:
        async with self._lock:
            run = self._runs.get(call_session_id)
            if not run:
                return
            if run.task and not run.task.done():
                run.task.cancel()
            self._runs.pop(call_session_id, None)

        call = session.get(CallSession, call_session_id)
        if call and call.end_time is None:
            call.end_time = datetime.utcnow()
            session.add(call)
            session.commit()

        incident = session.get(Incident, call.incident_id) if call else None
        if incident:
            session.add(
                AuditEvent(
                    incident_id=incident.id,
                    actor=AuditActor.SYSTEM,
                    event_type="CALL_STOPPED",
                    details={"call_session_id": call_session_id},
                )
            )
            session.commit()

    async def register_ws(self, call_session_id: str, ws: WebSocket) -> None:
        async with self._lock:
            run = self._runs.get(call_session_id)
            if run:
                run.websockets.add(ws)

    async def unregister_ws(self, call_session_id: str, ws: WebSocket) -> None:
        async with self._lock:
            run = self._runs.get(call_session_id)
            if run and ws in run.websockets:
                run.websockets.remove(ws)

    async def handle_control(self, *, session: Session, call_session_id: str, msg: dict[str, Any]) -> None:
        t = msg.get("type")
        async with self._lock:
            run = self._runs.get(call_session_id)
        if not run:
            return

        incident = session.get(Incident, run.incident_id)
        if not incident:
            return

        if t == "pin_camera":
            cam_id = str(msg.get("camera_id") or "")
            run.pinned_camera_id = cam_id or None
            incident.cctv_selected_camera_id = run.pinned_camera_id
            session.add(incident)
            session.add(
                AuditEvent(
                    incident_id=incident.id,
                    actor=AuditActor.DISPATCHER,
                    event_type="PIN_CAMERA",
                    details={"camera_id": run.pinned_camera_id},
                )
            )
            session.commit()
        elif t == "dispatcher_note":
            text = str(msg.get("text") or "")[:400]
            session.add(
                AuditEvent(
                    incident_id=incident.id,
                    actor=AuditActor.DISPATCHER,
                    event_type="NOTE",
                    details={"text": text},
                )
            )
            session.commit()
        elif t == "request_verification":
            run.verification_requested = True
            session.add(
                AuditEvent(
                    incident_id=incident.id,
                    actor=AuditActor.DISPATCHER,
                    event_type="REQUEST_VERIFICATION",
                    details={},
                )
            )
            session.commit()
        elif t == "inject_segment":
            text = str(msg.get("text") or "").strip()
            if not text:
                return
            # Append as a new segment at the end; it will be streamed out.
            last_off = 0
            if run.segments:
                try:
                    last_off = int(run.segments[-1].get("t_offset_sec", 0))
                except Exception:
                    last_off = 0
            off = last_off + 3
            seg = {"t_offset_sec": off, "text": text}
            run.segments.append(seg)
            session.add(CallSegment(call_session_id=call_session_id, t_offset_sec=off, text=text, audio_path=None))
            session.add(
                AuditEvent(
                    incident_id=incident.id,
                    actor=AuditActor.DISPATCHER,
                    event_type="INJECT_SEGMENT",
                    details={"t_offset_sec": off, "text": text[:200]},
                )
            )
            session.commit()

    async def _broadcast(self, call_session_id: str, payload: dict[str, Any]) -> None:
        async with self._lock:
            run = self._runs.get(call_session_id)
            sockets = list(run.websockets) if run else []
        dead: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                run = self._runs.get(call_session_id)
                if run:
                    for ws in dead:
                        run.websockets.discard(ws)

    async def _stream_loop(self, *, call_session_id: str) -> None:
        # This loop is purposely deterministic & demo-friendly.
        from db import session_scope

        async with self._lock:
            run = self._runs.get(call_session_id)
        if not run:
            return

        for idx, seg in enumerate(run.segments):
            async with self._lock:
                run = self._runs.get(call_session_id)
            if not run:
                return

            if idx in run.sent_segment_ids:
                continue

            await asyncio.sleep(1.2)

            now = datetime.utcnow()
            t_offset = int(seg["t_offset_sec"])
            text = str(seg["text"])

            with session_scope() as session:
                call = session.get(CallSession, call_session_id)
                incident = session.get(Incident, run.incident_id)
                if not call or not incident:
                    return

                # Append transcript
                call.transcript_full = (call.transcript_full + "\n" + text).strip()
                session.add(call)

                # Emit sensors (scenario schedule)
                if run.sensor_feed_available:
                    for ev in run.sensor_feed:
                        off = int(ev["t_offset_sec"])
                        if off <= t_offset and off not in run.emitted_sensor_offsets:
                            run.emitted_sensor_offsets.add(off)
                            session.add(
                                SensorEvent(
                                    incident_id=incident.id,
                                    sensor_type=SensorType(ev["sensor_type"]),
                                    timestamp=now,
                                    value=float(ev["value"]),
                                    confidence=float(ev.get("confidence", 0.6)),
                                )
                            )

                session.commit()

                sensors = session.exec(
                    select(SensorEvent).where(SensorEvent.incident_id == incident.id).order_by(SensorEvent.timestamp.desc())
                ).all()
                sensors_recent = list(reversed(sensors[-10:]))

                heuristic_extraction = extract_entities(call.transcript_full, text, self._gazetteer)
                extraction = await extract_entities_ai(
                    transcript_full=call.transcript_full,
                    last_segment_text=text,
                    heuristic_extraction=heuristic_extraction,
                    gazetteer_places=[
                        {"text": p.text, "lat": p.lat, "lng": p.lng}
                        for p in self._gazetteer.places
                    ],
                )
                incident.incident_type = IncidentType(extraction["incident_type"])

                # Best location -> incident fields
                best = (extraction.get("location_candidates") or [None])[0]
                if best:
                    incident.location_text = str(best.get("text") or incident.location_text)
                    if best.get("lat") is not None and best.get("lng") is not None:
                        incident.location_lat = float(best["lat"])
                        incident.location_lng = float(best["lng"])
                    incident.location_confidence = float(best.get("confidence", incident.location_confidence))

                incident.weapons_mentioned = bool(extraction.get("weapons_mentioned"))
                incident.suspects = extraction.get("suspects") or {}
                incident.victims = extraction.get("victims") or {}
                incident.safety_hazards = extraction.get("safety_hazards") or []

                _, fallback_units, fallback_reasons = recommend_dispatch(extraction)

                from models import CallerHistory

                # Ensure caller history exists and then retrieve it.
                upsert_caller_history(session, caller_number=call.caller_number, total_calls_add=0, suspicious_calls_add=0)
                caller_history = session.get(CallerHistory, call.caller_number)

                risk, risk_reasons, corr_score, consistency = compute_authenticity_risk(
                    now=now,
                    scenario=call.scenario,
                    caller_id_attestation=call.caller_id_attestation,
                    caller_history=caller_history,
                    extraction=extraction,
                    sensors=sensors_recent,
                    markers=run.markers,
                    consistency=run.consistency,
                    sensor_feed_available=run.sensor_feed_available,
                    verification_requested=run.verification_requested,
                )
                run.consistency = consistency
                ai_risk = await score_authenticity_ai(
                    extraction=extraction,
                    transcript_full=call.transcript_full,
                    caller_id_attestation=call.caller_id_attestation.value,
                    caller_total_calls=int(caller_history.total_calls if caller_history else 0),
                    caller_suspicious_calls=int(caller_history.suspicious_calls if caller_history else 0),
                    markers=run.markers,
                    sensor_feed_available=run.sensor_feed_available,
                    corroboration_score=corr_score,
                    fallback_risk=risk,
                    fallback_reasons=risk_reasons,
                )
                risk = ai_risk.risk_score
                risk_reasons = ai_risk.reasons
                incident.authenticity_risk_score = risk
                incident.authenticity_reasons = risk_reasons
                incident.corroboration_score = corr_score
                incident.priority = priority_from_risk(risk)
                extraction["priority"] = incident.priority.value

                ai_dispatch = await recommend_dispatch_ai(
                    extraction=extraction,
                    transcript_full=call.transcript_full,
                    fallback_units=fallback_units,
                    fallback_reasons=fallback_reasons,
                )
                units = ai_dispatch.units
                unit_reasons = ai_dispatch.reasons
                incident.units_recommended = units

                # CCTV trigger (simulated)
                cctv_payload: dict[str, Any] = {"triggered": False}
                if (
                    run.cctv_available
                    and incident.location_lat is not None
                    and incident.location_lng is not None
                    and incident.location_confidence > 0.70
                ):
                    cams = session.exec(select(Camera)).all()
                    start, end = compute_time_window(now, call.transcript_full)
                    nearby = select_nearby_cameras(
                        incident_type=incident.incident_type,
                        lat=float(incident.location_lat),
                        lng=float(incident.location_lng),
                        cameras=cams,
                        window_start=start,
                        window_end=end,
                        media_dir=self.media_dir,
                        radius_m=300.0,
                        limit=6,
                    )
                    nearby = (
                        await rerank_cctv_ai(
                            transcript_full=call.transcript_full,
                            location_text=str(incident.location_text or ""),
                            window_start_iso=start.isoformat(),
                            window_end_iso=end.isoformat(),
                            cameras=nearby,
                        )
                    )[:6]
                    cctv_payload = {
                        "triggered": True,
                        "time_window": {"start": start.isoformat(), "end": end.isoformat()},
                        "nearby_cameras": nearby,
                    }
                    incident.cctv_time_start = start
                    incident.cctv_time_end = end
                    if run.pinned_camera_id:
                        incident.cctv_selected_camera_id = run.pinned_camera_id

                qs = await suggested_questions(extraction, call.transcript_full)

                # Audit AI update
                ai_details = {
                    "t_offset_sec": t_offset,
                    "segment_text": text,
                    "incident_type": incident.incident_type.value,
                    "priority": incident.priority.value,
                    "authenticity_risk_score": risk,
                }
                audit = AuditEvent(
                    incident_id=incident.id,
                    actor=AuditActor.AI,
                    event_type="INCIDENT_UPDATE",
                    details=ai_details,
                )
                session.add(audit)

                session.add(incident)
                session.commit()
                session.refresh(incident)

                payload = {
                    "type": "incident_update",
                    "incident_id": incident.id,
                    "now": now.isoformat(),
                    "transcript_segment": {"t_offset_sec": t_offset, "text": text},
                    "extraction": extraction,
                    "dispatch_recommendation": {"units": units, "reasoning": unit_reasons},
                    "authenticity": {"risk_score": risk, "reasons": risk_reasons},
                    "cctv": cctv_payload,
                    "questions": qs,
                    "corroboration": {
                        "score": incident.corroboration_score,
                        "signals": [
                            {
                                "sensor_type": s.sensor_type.value,
                                "timestamp": s.timestamp.isoformat(),
                                "value": s.value,
                                "confidence": s.confidence,
                            }
                            for s in sensors_recent
                        ],
                    },
                    "audit_event": {
                        "timestamp": audit.timestamp.isoformat(),
                        "actor": audit.actor.value,
                        "event_type": audit.event_type,
                        "details": audit.details,
                    },
                }

            run.sent_segment_ids.add(idx)
            await self._broadcast(call_session_id, payload)

        # Mark call ended
        with session_scope() as session:
            call = session.get(CallSession, call_session_id)
            if call and call.end_time is None:
                call.end_time = datetime.utcnow()
                session.add(call)
                session.commit()

