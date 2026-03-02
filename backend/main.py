from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlmodel import Session, select
import websockets
from websockets.exceptions import ConnectionClosed

from db import get_session, init_db
from firebase_auth import verify_firebase_token
from models import (
    AuditActor,
    AuditEvent,
    CallSession,
    Camera,
    Incident,
    IncidentStatus,
    Scenario,
    CallerIdAttestation,
    IncidentType,
)
from schemas import IncidentActionRequest, SimStartRequest, SimStartResponse
from services.cctv import haversine_m, compute_time_window, select_nearby_cameras
from services.media_seed import ensure_sample_cctv_media
from services.seed import seed_cameras
from services.simulator import SimulatorManager
from services.llm import get_effective_api_key, set_runtime_api_key
from services.scoring import (
    priority_from_risk,
    ConsistencyState,
    compute_authenticity_risk,
    recommend_dispatch,
)
from services.extraction import Gazetteer, extract_entities
from services.ai_pipeline import (
    extract_entities_ai,
    recommend_dispatch_ai,
    rerank_cctv_ai,
    score_authenticity_ai,
)
from services.questions import suggested_questions


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MEDIA_DIR = BASE_DIR / "media"


app = FastAPI(title="SignalSanctum Dispatch Copilot", version="0.1.0")

_LIVE_GAZETTEER = Gazetteer.load(DATA_DIR / "gazetteer.json")

# ✅ ROOT ROUTE ADDED HERE
@app.get("/")
def root():
    return {"ok": True, "message": "Backend is running"}


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

sim_manager = SimulatorManager(data_dir=DATA_DIR, media_dir=MEDIA_DIR)
OPENAI_REALTIME_WS_URL = "wss://api.openai.com/v1/realtime?intent=transcription"
TRANSCRIBE_SAMPLE_RATE = 24000


@app.on_event("startup")
def _startup() -> None:
    init_db()
    ensure_sample_cctv_media(MEDIA_DIR)

    from db import session_scope

    with session_scope() as session:
        seed_cameras(session, DATA_DIR)

    if not get_effective_api_key():
        logging.warning(
            "OPENAI_API_KEY not configured; live-call AI features will be disabled."
        )


@app.get("/api/me")
def get_current_user(user=Depends(verify_firebase_token)) -> dict[str, Any]:
    return {
        "uid": user.get("uid"),
        "email": user.get("email"),
        "name": user.get("name"),
        "claims": user,
    }


@app.get("/api/incidents")
def list_incidents(session: Session = Depends(get_session)) -> list[Incident]:
    incidents = session.exec(
        select(Incident).order_by(Incident.created_at.desc())
    ).all()

    changed = False
    for inc in incidents:
        mapped = priority_from_risk(int(inc.authenticity_risk_score or 0))
        if inc.priority != mapped:
            inc.priority = mapped
            session.add(inc)
            changed = True

    if changed:
        session.commit()

    return incidents


@app.get("/api/incidents/{incident_id}")
def get_incident(
    incident_id: str, session: Session = Depends(get_session)
) -> dict[str, Any]:
    inc = session.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    mapped = priority_from_risk(int(inc.authenticity_risk_score or 0))
    if inc.priority != mapped:
        inc.priority = mapped
        session.add(inc)
        session.commit()
        session.refresh(inc)

    calls = session.exec(
        select(CallSession)
        .where(CallSession.incident_id == incident_id)
        .order_by(CallSession.start_time.desc())
    ).all()

    audits = session.exec(
        select(AuditEvent)
        .where(AuditEvent.incident_id == incident_id)
        .order_by(AuditEvent.timestamp.desc())
    ).all()

    return {
        "incident": inc,
        "call_sessions": calls,
        "audit_events": list(reversed(audits[-200:])),
    }


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return {"openaiConfigured": bool(get_effective_api_key())}


@app.post("/api/settings/key")
def set_settings_key(body: dict[str, str]) -> dict[str, Any]:
    api_key = str(body.get("apiKey") or "").strip()

    if not api_key:
        raise HTTPException(status_code=400, detail="apiKey is required")

    if not api_key.startswith("sk-"):
        raise HTTPException(
            status_code=400,
            detail="apiKey must look like an OpenAI key (start with 'sk-').",
        )

    set_runtime_api_key(api_key)
    return {"openaiConfigured": True}


@app.get("/api/incidents/{incident_id}/audit")
def get_audit(
    incident_id: str, session: Session = Depends(get_session)
) -> list[AuditEvent]:
    return session.exec(
        select(AuditEvent)
        .where(AuditEvent.incident_id == incident_id)
        .order_by(AuditEvent.timestamp.asc())
    ).all()


@app.post("/api/incidents/{incident_id}/action")
def incident_action(
    incident_id: str,
    req: IncidentActionRequest,
    session: Session = Depends(get_session),
) -> Incident:
    inc = session.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    action = req.action

    if action == "ACKNOWLEDGE":
        inc.status = IncidentStatus.ACKNOWLEDGED
    elif action == "DISPATCH":
        inc.status = IncidentStatus.DISPATCHED
        units = req.payload.get("units")
        if isinstance(units, list):
            inc.units_dispatched = [str(u) for u in units][:12]
    elif action == "MARK_VERIFIED":
        inc.authenticity_risk_score = max(
            0, int(inc.authenticity_risk_score) - 8
        )
    elif action == "MARK_SUSPICIOUS":
        inc.authenticity_risk_score = min(
            100, int(inc.authenticity_risk_score) + 10
        )
    elif action == "RESOLVE":
        inc.status = IncidentStatus.RESOLVED
    else:
        raise HTTPException(status_code=400, detail="Unknown action")

    inc.priority = priority_from_risk(
        int(inc.authenticity_risk_score or 0)
    )

    session.add(inc)
    session.add(
        AuditEvent(
            incident_id=inc.id,
            actor=AuditActor.DISPATCHER,
            event_type=f"ACTION_{action}",
            details=req.payload or {},
        )
    )

    session.commit()
    session.refresh(inc)
    return inc


@app.post("/api/simulate/start", response_model=SimStartResponse)
async def simulate_start(
    req: SimStartRequest,
    session: Session = Depends(get_session),
) -> SimStartResponse:
    scenario = Scenario(req.scenario)

    incident_id, call_session_id = await sim_manager.start_run(
        session=session,
        scenario=scenario,
        sensor_feed_available=req.sensor_feed_available,
        cctv_available=req.cctv_available,
    )

    return SimStartResponse(
        incident_id=incident_id,
        call_session_id=call_session_id,
        started_at=datetime.utcnow(),
    )


@app.post("/api/simulate/stop/{call_session_id}")
async def simulate_stop(
    call_session_id: str, session: Session = Depends(get_session)
) -> dict[str, Any]:
    await sim_manager.stop_run(
        session=session, call_session_id=call_session_id
    )
    return {"ok": True, "call_session_id": call_session_id}


@app.post("/api/live/analyze")
async def live_analyze(
    body: dict[str, Any],
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    transcript_full = str(body.get("transcript_full") or "").strip()
    last_segment_text = str(body.get("last_segment_text") or "").strip()
    if not transcript_full:
        return {
            "extraction": None,
            "dispatch_recommendation": None,
            "authenticity": None,
            "cctv": {"triggered": False},
            "questions": [],
            "corroboration": {"score": 0.0, "signals": []},
        }

    now = datetime.utcnow()

    heuristic_extraction = extract_entities(
        transcript_full=transcript_full,
        last_segment_text=last_segment_text or transcript_full[-400:],
        gazetteer=_LIVE_GAZETTEER,
    )
    gazetteer_places = [
        {"text": p.text, "lat": p.lat, "lng": p.lng} for p in _LIVE_GAZETTEER.places
    ]
    extraction = await extract_entities_ai(
        transcript_full=transcript_full,
        last_segment_text=last_segment_text or transcript_full[-400:],
        heuristic_extraction=heuristic_extraction,
        gazetteer_places=gazetteer_places,
    )

    # Dispatch recommendation
    _, fallback_units, fallback_reasons = recommend_dispatch(extraction)
    ai_dispatch = await recommend_dispatch_ai(
        extraction=extraction,
        transcript_full=transcript_full,
        fallback_units=fallback_units,
        fallback_reasons=fallback_reasons,
    )
    units = ai_dispatch.units
    unit_reasons = ai_dispatch.reasons

    # Authenticity risk (stateless, conservative defaults)
    risk, risk_reasons, corr_score, _ = compute_authenticity_risk(
        now=now,
        scenario=Scenario.REAL,
        caller_id_attestation=CallerIdAttestation.UNKNOWN,
        caller_history=None,
        extraction=extraction,
        sensors=[],
        markers={},
        consistency=ConsistencyState(),
        sensor_feed_available=False,
        verification_requested=False,
    )
    ai_risk = await score_authenticity_ai(
        extraction=extraction,
        transcript_full=transcript_full,
        caller_id_attestation=CallerIdAttestation.UNKNOWN.value,
        caller_total_calls=0,
        caller_suspicious_calls=0,
        markers={},
        sensor_feed_available=False,
        corroboration_score=corr_score,
        fallback_risk=risk,
        fallback_reasons=risk_reasons,
    )
    risk = ai_risk.risk_score
    risk_reasons = ai_risk.reasons

    # Attach priority back onto extraction for UI
    extraction["priority"] = priority_from_risk(risk).value

    # CCTV selection (best-effort if we have lat/lng)
    cctv_payload: dict[str, Any] = {"triggered": False}
    loc_candidates = extraction.get("location_candidates") or []
    best = loc_candidates[0] if loc_candidates else None
    if (
        best
        and best.get("lat") is not None
        and best.get("lng") is not None
        and float(best.get("confidence", 0.0)) > 0.70
    ):
        cams = session.exec(select(Camera)).all()
        start, end = compute_time_window(now, transcript_full)
        nearby = select_nearby_cameras(
            incident_type=IncidentType(extraction.get("incident_type", IncidentType.OTHER.value)),
            lat=float(best["lat"]),
            lng=float(best["lng"]),
            cameras=cams,
            window_start=start,
            window_end=end,
            media_dir=MEDIA_DIR,
            radius_m=300.0,
            limit=6,
        )
        nearby = (
            await rerank_cctv_ai(
                transcript_full=transcript_full,
                location_text=str(best.get("text") or ""),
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

    qs = await suggested_questions(extraction, transcript_full)

    return {
        "extraction": extraction,
        "dispatch_recommendation": {"units": units, "reasoning": unit_reasons},
        "authenticity": {"risk_score": risk, "reasons": risk_reasons},
        "cctv": cctv_payload,
        "questions": qs,
        "corroboration": {"score": corr_score, "signals": []},
    }


@app.get("/api/cameras/nearby")
def nearby_cameras(
    lat: float,
    lng: float,
    radius_m: float = 300.0,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    cams = session.exec(select(Camera)).all()
    out: list[dict[str, Any]] = []

    for c in cams:
        d = haversine_m(lat, lng, c.lat, c.lng)
        if d <= radius_m:
            out.append(
                {
                    "camera_id": c.camera_id,
                    "name": c.name,
                    "distance_m": float(round(d, 1)),
                }
            )

    out.sort(key=lambda r: r["distance_m"])
    return out[:12]


@app.get("/api/media/{path:path}")
def get_media(path: str) -> FileResponse:
    rel = Path(path)
    full = (MEDIA_DIR / rel).resolve()

    if not str(full).startswith(str(MEDIA_DIR.resolve())):
        raise HTTPException(status_code=404, detail="Not found")

    if not full.exists() or not full.is_file():
        raise HTTPException(status_code=404, detail="Not found")

    return FileResponse(full)


@app.websocket("/ws/call/{call_session_id}")
async def ws_call(ws: WebSocket, call_session_id: str) -> None:
    await ws.accept()
    await sim_manager.register_ws(call_session_id, ws)

    try:
        while True:
            msg = await ws.receive_json()
            if isinstance(msg, dict):
                from db import session_scope

                with session_scope() as session:
                    await sim_manager.handle_control(
                        session=session,
                        call_session_id=call_session_id,
                        msg=msg,
                    )
    except WebSocketDisconnect:
        pass
    finally:
        await sim_manager.unregister_ws(call_session_id, ws)


@app.websocket("/ws/transcription")
async def ws_transcription(ws: WebSocket) -> None:
    await ws.accept()

    api_key = get_effective_api_key()
    if not api_key:
        await ws.send_json(
            {
                "type": "error",
                "message": "OPENAI_API_KEY is not configured on the backend.",
            }
        )
        await ws.close(code=1011)
        return

    started_at = datetime.utcnow()
    upstream: websockets.WebSocketClientProtocol | None = None
    upstream_reader: asyncio.Task[None] | None = None
    live_text = ""

    async def close_upstream() -> None:
        nonlocal upstream, upstream_reader
        if upstream_reader:
            upstream_reader.cancel()
            await asyncio.gather(upstream_reader, return_exceptions=True)
            upstream_reader = None
        if upstream:
            try:
                await upstream.close()
            except Exception:
                pass
            upstream = None

    async def forward_upstream() -> None:
        nonlocal live_text
        assert upstream is not None
        try:
            while True:
                raw = await upstream.recv()
                event = json.loads(raw)
                event_type = str(event.get("type") or "")

                if event_type == "conversation.item.input_audio_transcription.delta":
                    delta = str(event.get("delta") or "")
                    if delta:
                        live_text += delta
                        await ws.send_json(
                            {
                                "type": "transcription_delta",
                                "delta": delta,
                                "text": live_text,
                            }
                        )
                elif event_type == "conversation.item.input_audio_transcription.completed":
                    transcript = str(event.get("transcript") or "").strip()
                    t_offset_sec = int((datetime.utcnow() - started_at).total_seconds())
                    if transcript:
                        await ws.send_json(
                            {
                                "type": "transcription_completed",
                                "transcript": transcript,
                                "t_offset_sec": t_offset_sec,
                            }
                        )
                    live_text = ""
                elif event_type == "error":
                    await ws.send_json(
                        {
                            "type": "error",
                            "message": str(event),
                        }
                    )
        except ConnectionClosed:
            pass
        except Exception as exc:
            await ws.send_json({"type": "error", "message": str(exc)})

    try:
        while True:
            msg = await ws.receive_json()
            if not isinstance(msg, dict):
                continue

            msg_type = str(msg.get("type") or "")

            if msg_type == "start":
                if upstream is not None:
                    continue

                upstream = await websockets.connect(
                    OPENAI_REALTIME_WS_URL,
                    additional_headers={"Authorization": f"Bearer {api_key}"},
                )
                await upstream.send(
                    json.dumps(
                        {
                            "type": "session.update",
                            "session": {
                                "type": "transcription",
                                "audio": {
                                    "input": {
                                        "format": {
                                            "type": "audio/pcm",
                                            "rate": TRANSCRIBE_SAMPLE_RATE,
                                        },
                                        "transcription": {
                                            "model": "gpt-4o-transcribe"
                                        },
                                        "turn_detection": {
                                            "type": "server_vad",
                                            "threshold": 0.5,
                                            "prefix_padding_ms": 200,
                                            "silence_duration_ms": 250,
                                        },
                                    }
                                },
                            },
                        }
                    )
                )
                upstream_reader = asyncio.create_task(forward_upstream())
                await ws.send_json({"type": "transcription_started"})

            elif msg_type == "audio_chunk":
                if upstream is None:
                    continue
                audio_b64 = msg.get("audio")
                if not isinstance(audio_b64, str) or not audio_b64:
                    continue
                await upstream.send(
                    json.dumps(
                        {
                            "type": "input_audio_buffer.append",
                            "audio": audio_b64,
                        }
                    )
                )

            elif msg_type == "stop":
                await close_upstream()
                await ws.send_json({"type": "transcription_stopped"})
                break
    except WebSocketDisconnect:
        pass
    finally:
        await close_upstream()

        
