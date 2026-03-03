from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# Load .env from project root (parent of backend/) so GOOGLE_MAPS_API_KEY etc. are set
from dotenv import load_dotenv
_load_env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_load_env_path)

from urllib.request import Request, urlopen

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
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
    IncidentType,
    Priority,
    Scenario,
)
from schemas import IncidentActionRequest, SimStartRequest, SimStartResponse
from services.cctv import haversine_m
from services.media_seed import ensure_sample_cctv_media
from services.seed import seed_cameras
from services.simulator import SimulatorManager
from services.llm import get_effective_api_key, set_runtime_api_key
from services.scoring import priority_from_risk
from services.extraction import Gazetteer, parse_minutes_ago
from services.ai_extraction import extract_incident_information
from services.ai_questions import generate_dispatcher_questions
from services.cctv import select_cctv_media_by_location_and_time
from services.transcript_postprocessing import postprocess_transcript_rows
from services.map_preview import (
    resolve_active_event_coords,
    build_map_image_url,
    build_nearby_landmarks,
)
from services.openai_map_image import (
    generate_openai_map_image,
    load_primary_style_reference_data_url,
)


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MEDIA_DIR = BASE_DIR / "media"


app = FastAPI(title="SignalSanctum Dispatch Copilot", version="0.1.0")

_LIVE_GAZETTEER = Gazetteer.load(DATA_DIR / "gazetteer.json")
_LIVE_STATE: dict[str, Any] = {
    "incident_state": {},
    "last_analysis_at": None,
    "last_result": None,
    "incident_id": None,
}
_CLEMENTI_MRT_RE = re.compile(
    r"\b(?:clementi|klementi|clemanti|clem[ea]nti)\b(?:\s+|\W+)*(?:m\s*r\s*t|mrt)\b",
    flags=re.IGNORECASE,
)
_OPENAI_MAP_CACHE: dict[str, str] = {}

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
    """
    Return all incidents, newest first, keeping priority in sync with
    authenticity_risk_score for both simulator and live mic calls.
    """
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


@app.post("/api/incidents/{incident_id}/verification")
def incident_verification(
    incident_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """
    Record a dispatcher 'request verification' event for an incident.
    """
    inc = session.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    session.add(
        AuditEvent(
            incident_id=inc.id,
            actor=AuditActor.DISPATCHER,
            event_type="REQUEST_VERIFICATION",
            details={},
        )
    )
    session.commit()
    return {"ok": True}


@app.post("/api/incidents/{incident_id}/note")
def incident_note(
    incident_id: str,
    body: dict[str, Any],
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """
    Record a free-text dispatcher note on an incident.
    """
    inc = session.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    text = str(body.get("text") or "").strip()[:400]
    if not text:
        raise HTTPException(status_code=400, detail="text is required")

    session.add(
        AuditEvent(
            incident_id=inc.id,
            actor=AuditActor.DISPATCHER,
            event_type="NOTE",
            details={"text": text},
        )
    )
    session.commit()
    return {"ok": True}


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


@app.post("/api/live/reset")
def live_reset() -> dict[str, Any]:
    """
    Reset the in-memory live incident state used by the mic-based assistant.
    Called by the frontend at the start of each new live call.
    """
    _LIVE_STATE["incident_state"] = {}
    _LIVE_STATE["last_analysis_at"] = None
    _LIVE_STATE["last_result"] = None
    _LIVE_STATE["incident_id"] = None
    return {"ok": True}


@app.post("/api/live/start")
def live_start(session: Session = Depends(get_session)) -> dict[str, Any]:
    """
    Create a fresh Incident row for a mic-based live call and bind it to the
    in-memory live state so dispatcher actions can target a real incident_id.
    """
    inc = Incident(status=IncidentStatus.NEW)
    session.add(inc)
    session.commit()
    session.refresh(inc)

    _LIVE_STATE["incident_state"] = {}
    _LIVE_STATE["last_analysis_at"] = None
    _LIVE_STATE["last_result"] = None
    _LIVE_STATE["incident_id"] = inc.id

    return {"incident_id": inc.id}


@app.post("/api/live/stop")
def live_stop(session: Session = Depends(get_session)) -> dict[str, Any]:
    """
    Finalize the current live-call incident (if any) when the dispatcher ends
    the mic session. We keep the Incident in the database but clear the
    in-memory live state so the next call starts fresh.
    """
    live_id = _LIVE_STATE.get("incident_id")
    if isinstance(live_id, str):
        inc = session.get(Incident, live_id)
        if inc and inc.status == IncidentStatus.NEW:
            # Optionally mark as RESOLVED here; for now we leave status as-is so
            # the dispatcher can still take actions after call ends.
            session.add(inc)
            session.commit()
    _LIVE_STATE["incident_state"] = {}
    _LIVE_STATE["last_analysis_at"] = None
    _LIVE_STATE["last_result"] = None
    _LIVE_STATE["incident_id"] = None
    return {"ok": True}


@app.post("/api/live/analyze")
async def live_analyze(
    body: dict[str, Any],
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """
    Live-call AI endpoint.

    - Takes the latest transcript window.
    - Runs the structured incident extraction pipeline (OpenAI JSON-only).
    - Updates an in-memory incident_state with conservative merging.
    - Derives dispatcher questions and CCTV hints.
    - Returns a shape the frontend can map into panels.
    """
    from datetime import timedelta

    transcript_full = str(body.get("transcript_full") or "").strip()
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

    # Simple rate limiting: reuse last result if called too frequently.
    last_at = _LIVE_STATE.get("last_analysis_at")
    if isinstance(last_at, datetime) and (now - last_at) < timedelta(seconds=3):
        cached = _LIVE_STATE.get("last_result")
        if isinstance(cached, dict):
            return cached

    prev_state = _LIVE_STATE.get("incident_state") or {}
    live_incident_id = _LIVE_STATE.get("incident_id")
    incident_state = await extract_incident_information(
        transcript=transcript_full[-2400:],
        previous_state=prev_state,
    )
    _LIVE_STATE["incident_state"] = incident_state
    _LIVE_STATE["last_analysis_at"] = now

    # --- Map incident_state into existing frontend-friendly structures ---

    # 1) Extraction block (for IncidentCard / Safety / Search)
    loc = incident_state.get("location") or {}
    loc_text = (loc.get("text") or "").strip() if isinstance(loc, dict) else ""
    loc_conf = float(loc.get("confidence", 0.0)) if isinstance(loc, dict) else 0.0

    # Resolve to gazetteer coordinates if we have a text match.
    lat = None
    lng = None
    if loc_text:
        for p in _LIVE_GAZETTEER.places:
            if p.text.lower() == loc_text.lower():
                lat = p.lat
                lng = p.lng
                break

    # Deterministic override for noisy ASR around Clementi MRT mentions.
    if _CLEMENTI_MRT_RE.search(transcript_full):
        loc_text = "Clementi MRT"
        loc_conf = max(loc_conf, 0.96)
        lat = 1.3151
        lng = 103.7649
        incident_state["location"] = {
            "text": loc_text,
            "confidence": loc_conf,
        }

    # Time reference: use AI value or fallback to parsing "X mins ago" from transcript.
    tref = incident_state.get("time_reference") or {}
    if str(tref.get("type") or "").upper() == "UNKNOWN":
        mins_ago = parse_minutes_ago(transcript_full)
        if mins_ago is not None:
            tref = {"type": "MINUTES_AGO", "minutes_ago": mins_ago}
    incident_state["time_reference"] = tref

    incident_type = str(incident_state.get("incident_type") or "OTHER")
    priority_level = str(incident_state.get("priority_level") or "P3")

    weapons = incident_state.get("weapons_involved") or {}
    weapons_mentioned = bool(weapons.get("mentioned"))

    hazards_raw = incident_state.get("hazards") or []
    hazards = [str(h) for h in hazards_raw] if isinstance(hazards_raw, list) else []

    suspects_src = incident_state.get("suspects") or {}
    vehicles_src = incident_state.get("vehicles") or {}
    vehicle_parts = []
    if vehicles_src.get("color"):
        vehicle_parts.append(str(vehicles_src["color"]))
    if vehicles_src.get("type"):
        vehicle_parts.append(str(vehicles_src["type"]))
    if vehicles_src.get("plate_partial"):
        vehicle_parts.append(f"plate {vehicles_src['plate_partial']}")
    vehicle_str = " ".join(vehicle_parts) if vehicle_parts else None
    suspects = {
        "count": suspects_src.get("count"),
        "description": suspects_src.get("description"),
        "direction": suspects_src.get("direction_of_travel"),
        "vehicle": vehicle_str,
    }

    victims_src = incident_state.get("victims") or {}
    victims = {
        "count": victims_src.get("count"),
        "injuries": victims_src.get("condition"),
    }

    extraction = {
        "location_candidates": [
            {
                "text": loc_text,
                "lat": lat,
                "lng": lng,
                "confidence": loc_conf,
            }
        ]
        if loc_text
        else [],
        "incident_type": incident_type,
        "priority": priority_level,
        "suspects": suspects,
        "victims": victims,
        "weapons_mentioned": weapons_mentioned,
        "safety_hazards": hazards,
    }

    # 2) Dispatch recommendation (rule-of-thumb mapping from priority)
    reasoning: list[str] = []
    units: list[str] = []
    if incident_type == "FIRE":
        units = ["Fire Engine x1", "Rescue Unit x1"]
        reasoning.append("Fire/smoke-related incident")
    elif incident_type == "MEDICAL":
        units = ["Ambulance x1"]
        reasoning.append("Medical emergency likely")
    elif incident_type == "VIOLENCE":
        units = ["Police Patrol x2"]
        reasoning.append("Violence or assault reported")
    else:
        units = ["Police Patrol x1"]
        reasoning.append("Caller request / welfare check")

    if weapons_mentioned and "Weapon mentioned" not in reasoning:
        reasoning.append("Weapon mentioned by caller")

    # 3) Authenticity risk: derive a simple band from priority.
    if priority_level == "P1":
        risk_score = 80
    elif priority_level == "P2":
        risk_score = 55
    else:
        risk_score = 30
    authenticity = {
        "risk_score": risk_score,
        "reasons": [
            f"Priority level {priority_level} based on incident type {incident_type}",
        ],
    }

    # 4) CCTV: filter media files by location words + time from transcript.
    cctv_payload: dict[str, Any] = {"triggered": False}
    if loc_text and loc_conf > 0.3:
        tref = incident_state.get("time_reference") or {}
        nearby = select_cctv_media_by_location_and_time(
            media_dir=MEDIA_DIR,
            location_text=loc_text,
            time_reference=tref,
            now=now,
        )
        if nearby:
            # Use first clip's time_window if present; else derive from time_reference.
            first_window = nearby[0].get("time_window") or {}
            if first_window:
                start_s, end_s = first_window.get("start"), first_window.get("end")
            else:
                if str(tref.get("type") or "").upper() == "NOW":
                    start_s = (now - timedelta(seconds=120)).isoformat()
                    end_s = now.isoformat()
                elif str(tref.get("type") or "").upper() == "MINUTES_AGO" and isinstance(tref.get("minutes_ago"), (int, float)):
                    m = int(tref["minutes_ago"])
                    start_s = (now - timedelta(minutes=m + 2)).isoformat()
                    end_s = (now - timedelta(minutes=max(0, m - 1))).isoformat()
                else:
                    start_s = (now - timedelta(seconds=120)).isoformat()
                    end_s = now.isoformat()
            cctv_payload = {
                "triggered": True,
                "time_window": {"start": start_s, "end": end_s},
                "nearby_cameras": nearby,
            }

    # 5) Persist live incident fields into the Incident row (for Incidents list & actions).
    if isinstance(live_incident_id, str):
        inc = session.get(Incident, live_incident_id)
        if inc:
            if loc_text:
                inc.location_text = loc_text
                inc.location_confidence = max(float(inc.location_confidence or 0.0), float(loc_conf))
                if lat is not None and lng is not None:
                    inc.location_lat = lat
                    inc.location_lng = lng
            try:
                inc.incident_type = IncidentType(incident_type)
            except ValueError:
                pass
            try:
                inc.priority = Priority(priority_level)
            except ValueError:
                pass
            inc.weapons_mentioned = weapons_mentioned
            inc.suspects = suspects
            inc.victims = victims
            inc.safety_hazards = hazards
            inc.authenticity_risk_score = int(authenticity["risk_score"])
            inc.authenticity_reasons = list(authenticity.get("reasons") or [])
            if cctv_payload.get("time_window"):
                tw = cctv_payload["time_window"]
                try:
                    inc.cctv_time_start = datetime.fromisoformat(tw["start"])
                    inc.cctv_time_end = datetime.fromisoformat(tw["end"])
                except Exception:
                    pass
            session.add(inc)
            session.commit()

    # 6) Suggested dispatcher questions.
    questions = await generate_dispatcher_questions(incident_state)

    # 7) Corroboration is minimal in live mode (no sensors wired yet).
    corroboration = {"score": 0.0, "signals": []}

    result = {
        "extraction": extraction,
        "dispatch_recommendation": {"units": units, "reasoning": reasoning},
        "authenticity": authenticity,
        "cctv": cctv_payload,
        "questions": questions,
        "corroboration": corroboration,
    }
    _LIVE_STATE["last_result"] = result
    return result


@app.post("/api/live/postprocess-transcript")
async def live_postprocess_transcript(body: dict[str, Any]) -> dict[str, Any]:
    """
    Clean transcript lines after call end and return per-line replacements.
    """
    conversation = body.get("conversation")
    if not isinstance(conversation, list):
        raise HTTPException(status_code=400, detail="conversation must be a list")

    rows: list[dict[str, Any]] = []
    for idx, raw_seg in enumerate(conversation, start=1):
        if not isinstance(raw_seg, dict):
            continue
        text = str(raw_seg.get("text") or "").strip()
        if not text:
            continue

        t_offset_sec = raw_seg.get("t_offset_sec")
        ts_iso = raw_seg.get("ts_iso")
        rows.append(
            {
                "id": idx,
                "offset_s": int(t_offset_sec) if isinstance(t_offset_sec, (int, float)) else 0,
                "time": str(ts_iso or ""),
                "raw_text": text,
            }
        )

    if not rows:
        return {"context_summary": "", "items": []}

    return await postprocess_transcript_rows(rows)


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


@app.get("/api/maps/static-image")
def maps_static_image(
    lat: float,
    lng: float,
    zoom: int = 14,
    width: int = 960,
    height: int = 560,
) -> Response:
    """
    Proxy static map image from Google (or OSM) so the frontend loads it
    from the same origin, avoiding referrer/CORS issues.
    """
    try:
        url = build_map_image_url(lat=lat, lng=lng, width=width, height=height, zoom=zoom)
        req = Request(url, headers={"User-Agent": "SignalSanctum/1.0"})
        with urlopen(req, timeout=10) as resp:
            body = resp.read()
            content_type = resp.headers.get("Content-Type") or "image/png"
        return Response(content=body, media_type=content_type)
    except Exception as e:
        logging.warning("Static map proxy failed: %s", e)
        raise HTTPException(status_code=502, detail="Map image unavailable")


@app.post("/api/maps/active-event-preview")
def active_event_preview(body: dict[str, Any]) -> dict[str, Any]:
    location_text = str(body.get("location_text") or "").strip()
    lat_raw = body.get("lat")
    lng_raw = body.get("lng")
    lat = float(lat_raw) if isinstance(lat_raw, (int, float)) else None
    lng = float(lng_raw) if isinstance(lng_raw, (int, float)) else None

    resolved = resolve_active_event_coords(
        location_text=location_text,
        lat=lat,
        lng=lng,
        gazetteer=_LIVE_GAZETTEER,
    )

    out_lat = float(resolved["lat"])
    out_lng = float(resolved["lng"])
    # Return same-origin proxy URL so the map image loads reliably (no referrer/CORS).
    image_url = f"/api/maps/static-image?lat={out_lat}&lng={out_lng}&zoom=14&width=960&height=560"
    landmarks = build_nearby_landmarks(
        center_lat=out_lat,
        center_lng=out_lng,
        gazetteer=_LIVE_GAZETTEER,
        limit=6,
    )
    return {
        "image_url": image_url,
        "lat": out_lat,
        "lng": out_lng,
        "source": str(resolved.get("source") or "unknown"),
        "landmarks": landmarks,
    }


@app.post("/api/maps/active-event-openai-image")
async def active_event_openai_image(body: dict[str, Any]) -> dict[str, Any]:
    location_text = str(body.get("location_text") or "").strip()
    lat_raw = body.get("lat")
    lng_raw = body.get("lng")
    lat = float(lat_raw) if isinstance(lat_raw, (int, float)) else None
    lng = float(lng_raw) if isinstance(lng_raw, (int, float)) else None

    resolved = resolve_active_event_coords(
        location_text=location_text,
        lat=lat,
        lng=lng,
        gazetteer=_LIVE_GAZETTEER,
    )
    out_lat = float(resolved["lat"])
    out_lng = float(resolved["lng"])
    landmarks = build_nearby_landmarks(
        center_lat=out_lat,
        center_lng=out_lng,
        gazetteer=_LIVE_GAZETTEER,
        limit=6,
    )

    key = f"{location_text.lower()}|{round(out_lat,4)}|{round(out_lng,4)}"
    cached = _OPENAI_MAP_CACHE.get(key)
    if cached:
        return {
            "image_url": cached,
            "lat": out_lat,
            "lng": out_lng,
            "source": "openai-cache",
            "error": "",
        }

    # User-requested mode: prefer local style reference image as immediate map visual.
    style_ref = load_primary_style_reference_data_url()
    if style_ref:
        _OPENAI_MAP_CACHE[key] = style_ref
        return {
            "image_url": style_ref,
            "lat": out_lat,
            "lng": out_lng,
            "source": "style-ref",
            "error": "",
        }

    image_result = await generate_openai_map_image(
        location_text=location_text or "Emergency location",
        lat=out_lat,
        lng=out_lng,
        landmarks=[str(x.get("name") or "") for x in landmarks],
    )
    image_url = str(image_result.get("image_url") or "")
    error = str(image_result.get("error") or "")
    if image_url:
        _OPENAI_MAP_CACHE[key] = image_url
        return {
            "image_url": image_url,
            "lat": out_lat,
            "lng": out_lng,
            "source": "openai",
            "error": "",
        }

    return {
        "image_url": "",
        "lat": out_lat,
        "lng": out_lng,
        "source": "unavailable",
        "error": error,
    }


@app.get("/api/maps/style-ref/primary")
def map_style_ref_primary() -> FileResponse:
    ref_dir = DATA_DIR / "map_style_refs"
    candidates = [
        ref_dir / "map_ref_1.jpeg",
        ref_dir / "map_ref_1.jpg",
        ref_dir / "map_ref_1.png",
        ref_dir / "map_ref_1.webp",
    ]
    for p in candidates:
        if p.exists() and p.is_file():
            return FileResponse(p)
    raise HTTPException(status_code=404, detail="Primary style reference image not found")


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
                                            "model": "gpt-4o-transcribe",
                                            "language": "en",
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

        
