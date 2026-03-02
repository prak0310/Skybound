from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlmodel import Session, select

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
)
from schemas import IncidentActionRequest, SimStartRequest, SimStartResponse
from services.cctv import haversine_m
from services.media_seed import ensure_sample_cctv_media
from services.seed import seed_cameras
from services.simulator import SimulatorManager
from services.llm import get_effective_api_key, set_runtime_api_key
from services.scoring import priority_from_risk


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MEDIA_DIR = BASE_DIR / "media"


app = FastAPI(title="SignalSanctum Dispatch Copilot", version="0.1.0")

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


@app.on_event("startup")
def _startup() -> None:
    init_db()
    ensure_sample_cctv_media(MEDIA_DIR)
    # Seed camera registry
    from db import session_scope

    with session_scope() as session:
        seed_cameras(session, DATA_DIR)

    # Simple startup check for OpenAI configuration – live features rely on this.
    if not get_effective_api_key():
        # Do not log the key; just note that live features are disabled.
        logging.warning("OPENAI_API_KEY not configured; live-call AI features will be disabled.")


@app.get("/api/me")
def get_current_user(user=Depends(verify_firebase_token)) -> dict[str, Any]:
    """
    Return information about the currently authenticated Firebase user.

    The frontend should include a Firebase ID token in:
        Authorization: Bearer <token>
    """
    return {
        "uid": user.get("uid"),
        "email": user.get("email"),
        "name": user.get("name"),
        "claims": user,
    }


@app.get("/api/incidents")
def list_incidents(session: Session = Depends(get_session)) -> list[Incident]:
    incidents = session.exec(select(Incident).order_by(Incident.created_at.desc())).all()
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
def get_incident(incident_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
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
        select(CallSession).where(CallSession.incident_id == incident_id).order_by(CallSession.start_time.desc())
    ).all()
    audits = session.exec(
        select(AuditEvent).where(AuditEvent.incident_id == incident_id).order_by(AuditEvent.timestamp.desc())
    ).all()
    return {"incident": inc, "call_sessions": calls, "audit_events": list(reversed(audits[-200:]))}


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    """
    Lightweight settings probe for the frontend.

    Returns whether an OpenAI API key is configured (env or in‑memory override).
    Never returns or logs the actual key.
    """
    return {"openaiConfigured": bool(get_effective_api_key())}


@app.post("/api/settings/key")
def set_settings_key(body: dict[str, str]) -> dict[str, Any]:
    """
    Accept an OpenAI API key from the UI and store it in memory only.

    The key is:
    - validated to look like an OpenAI key (starts with \"sk-\")
    - stored only in process memory via services.llm.set_runtime_api_key
    - never logged or written to disk
    """
    api_key = str(body.get("apiKey") or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="apiKey is required")
    if not api_key.startswith("sk-"):
        raise HTTPException(status_code=400, detail="apiKey must look like an OpenAI key (start with 'sk-').")

    # Store in memory for this process only.
    set_runtime_api_key(api_key)
    return {"openaiConfigured": True}


@app.get("/api/incidents/{incident_id}/audit")
def get_audit(incident_id: str, session: Session = Depends(get_session)) -> list[AuditEvent]:
    return session.exec(
        select(AuditEvent).where(AuditEvent.incident_id == incident_id).order_by(AuditEvent.timestamp.asc())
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
        # Reduce risk slightly (human-in-loop), but keep bounded.
        inc.authenticity_risk_score = max(0, int(inc.authenticity_risk_score) - 8)
    elif action == "MARK_SUSPICIOUS":
        inc.authenticity_risk_score = min(100, int(inc.authenticity_risk_score) + 10)
    elif action == "RESOLVE":
        inc.status = IncidentStatus.RESOLVED
    else:
        raise HTTPException(status_code=400, detail="Unknown action")

    inc.priority = priority_from_risk(int(inc.authenticity_risk_score or 0))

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
    return SimStartResponse(incident_id=incident_id, call_session_id=call_session_id, started_at=datetime.utcnow())


@app.post("/api/simulate/stop/{call_session_id}")
async def simulate_stop(call_session_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    await sim_manager.stop_run(session=session, call_session_id=call_session_id)
    return {"ok": True, "call_session_id": call_session_id}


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
            out.append({"camera_id": c.camera_id, "name": c.name, "distance_m": float(round(d, 1))})
    out.sort(key=lambda r: r["distance_m"])
    return out[:12]


@app.get("/api/media/{path:path}")
def get_media(path: str) -> FileResponse:
    # Whitelist: only serve files within backend/media.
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
                # Control messages are dispatcher-driven.
                from db import session_scope

                with session_scope() as session:
                    await sim_manager.handle_control(session=session, call_session_id=call_session_id, msg=msg)
    except WebSocketDisconnect:
        pass
    finally:
        await sim_manager.unregister_ws(call_session_id, ws)

