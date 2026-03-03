# Project: SignalSanctum Dispatch Copilot
Build a web app that assists 911/999 dispatchers in real time during an emergency call:
1) Live transcription + extraction of key details (location, incident type, suspects, weapons, victims).
2) Priority + unit recommendation (police/ambulance/fire/mental health).
3) “Signal Integrity / Authenticity Risk” scoring (spoof/replay/prank/bot/coordinated misinformation risk) using metadata + content consistency + cross-signal corroboration.
4) Automatic retrieval of nearby “CCTV feeds/recordings” (SIMULATED) once location confidence is high; uses time window from the call.
5) A dispatcher dashboard: incident card, search card, safety card, corroboration card, and an audit log.
This is a hackathon MVP: simulate telephony + CCTV + sensors with local data, but design the architecture like a real system.

## Tech Stack (use exactly this)
- Frontend: React + TypeScript + Vite
- UI: simple CSS or Tailwind (ok either)
- Backend API: Python FastAPI
- ML/AI: 
  - Use simple heuristics + optional sklearn (IsolationForest) for scoring.
  - Use an LLM call interface as an adapter, but DO NOT require a real API key to run; provide a local “mock LLM” fallback.
- Storage: SQLite (via SQLModel or SQLAlchemy) for incidents/calls/history
- Real-time: WebSocket between frontend and backend for streaming transcript + incremental extraction.
- Media: For CCTV and audio, use local sample mp4/wav files; do not require external services.

## Deliverables
1) A running full-stack app with:
   - `frontend/` (Vite React TS)
   - `backend/` (FastAPI)
2) A “Simulate Call” panel that streams pre-made transcript segments (and optional wav) to mimic a live call.
3) Auto-extraction that updates live (every 1–2 seconds).
4) Location -> CCTV retrieval (mock camera registry + sample clips).
5) Authenticity risk scoring with explainability.
6) A polished demo mode with 3 scenarios:
   - Real emergency (consistent + corroborated)
   - Prank call (inconsistent + history)
   - Spoof/replay call (audio/metadata anomalies + weak corroboration)

---

# Core UX (Frontend Pages)

## Page 1: Dispatcher Console (main)
Layout: 3 columns
- Left column:
  - Live Transcript (streaming)
  - Suggested Questions (2–3 next best questions, updates)
- Middle column:
  - Incident Card (structured fields)
  - Search Card (suspect/vehicle/direction)
  - Safety Card (weapons/hazards)
  - Recommended Dispatch (units + priority + reasoning)
- Right column:
  - Signal Integrity Panel (Authenticity Risk score 0–100 + reasons)
  - CCTV Panel (nearby camera grid + selected camera + time window)
  - Corroboration Panel (sensor “signals”: fire alarm, motion spike, audio spike etc; simulated)

Bottom:
- Timeline / Audit Log (every AI update + every dispatcher action)
- Buttons: Acknowledge, Dispatch Units, Request Verification, Mark Verified, Mark Suspicious, Resolve

## Page 2: Incidents List
Table: incident_id, time, location, type, priority, authenticity risk, status

## Page 3: (Removed) Settings / Simulator
- Pick scenario: Real / Prank / Spoof
- Start/stop call
- Inject message segments
- Toggle “sensor feed available” on/off
- Toggle “CCTV available” on/off

---

# Data Model (SQLite)

Use SQLModel or SQLAlchemy. Create tables:

## Incident
- id (uuid)
- created_at (datetime)
- status (enum: NEW, ACKNOWLEDGED, DISPATCHED, RESOLVED)
- location_text (string)
- location_lat (float nullable)
- location_lng (float nullable)
- location_confidence (float 0-1)
- incident_type (enum: MEDICAL, FIRE, VIOLENCE, THEFT, TRAFFIC, MENTAL_HEALTH, OTHER)
- priority (enum: P1, P2, P3)
- units_recommended (json array string)
- units_dispatched (json array string)
- suspects (json)
- victims (json)
- weapons_mentioned (bool)
- safety_hazards (json)
- authenticity_risk_score (int 0-100)
- authenticity_reasons (json array of strings)
- corroboration_score (float 0-1)
- cctv_selected_camera_id (string nullable)
- cctv_time_start (datetime nullable)
- cctv_time_end (datetime nullable)

## CallSession
- id (uuid)
- incident_id (uuid fk)
- caller_number (string)
- caller_id_attestation (enum: VERIFIED, PARTIAL, UNKNOWN)  # simulate STIR/SHAKEN-like
- start_time (datetime)
- end_time (datetime nullable)
- scenario (enum: REAL, PRANK, SPOOF)
- transcript_full (text)

## CallSegment
- id (uuid)
- call_session_id (uuid fk)
- t_offset_sec (int)  # seconds from call start
- text (string)
- audio_path (string nullable)

## CallerHistory
- caller_number (string pk)
- total_calls (int)
- suspicious_calls (int)
- last_call_time (datetime)
- notes (text nullable)

## Camera
- camera_id (string pk)
- name (string)
- lat (float)
- lng (float)
- street (string)
- tags (json array string)  # e.g., ["road","underpass","mall-entrance"]
- stream_type (enum: LIVE, RECORDING)
- sample_video_path (string) # local mp4 path

## SensorEvent
- id (uuid)
- incident_id (uuid fk)
- sensor_type (enum: FIRE_ALARM, MOTION_SPIKE, AUDIO_SPIKE, TEMPERATURE_SPIKE, POWER_OUTAGE)
- timestamp (datetime)
- value (float)
- confidence (float 0-1)

## AuditEvent
- id (uuid)
- incident_id (uuid fk)
- timestamp (datetime)
- actor (enum: AI, DISPATCHER, SYSTEM)
- event_type (string)
- details (json)

---

# Real-time Incident State (WebSocket payload)
Backend should stream updates using this JSON schema:

{
  "type": "incident_update",
  "incident_id": "...",
  "now": "ISO8601",
  "transcript_segment": {
    "t_offset_sec": 12,
    "text": "He has a knife! We are near Clementi MRT exit B"
  },
  "extraction": {
    "location_candidates": [
      {"text":"Clementi MRT Exit B","lat":1.315, "lng":103.765, "confidence":0.78}
    ],
    "incident_type":"VIOLENCE",
    "priority":"P1",
    "suspects": {"count":1,"description":"male, black hoodie","direction":"towards taxi stand"},
    "victims": {"count":1,"injuries":"bleeding"},
    "weapons_mentioned": true,
    "safety_hazards": ["crowd","weapon"]
  },
  "dispatch_recommendation": {
    "units":["Police Patrol x2","Ambulance x1"],
    "reasoning":[ "Weapon mentioned", "Active violence", "Injury reported" ]
  },
  "authenticity": {
    "risk_score": 22,
    "reasons":[ "Caller location consistent", "No caller history issues", "Corroborating sensor: motion spike nearby" ]
  },
  "cctv": {
    "triggered": true,
    "time_window": {"start":"ISO", "end":"ISO"},
    "nearby_cameras":[ {"camera_id":"CAM-12","name":"Clementi Exit B","distance_m":120} ]
  }
}

---

# AI / Logic Requirements (Must implement)

## A) Transcription (Hackathon)
We are not doing real ASR. Simulate streaming:
- Load a scenario transcript from `backend/data/scenarios/*.json`
- Emit segments every 1–2 seconds over WebSocket
- Append to transcript_full
Frontend renders it as if live.

(OPTIONAL) Support real microphone audio later, but not required.

## B) Entity extraction (location/time/weapons/etc.)
Implement incremental extraction:
- Use a deterministic regex+keyword extractor as baseline.
- Also provide an LLM adapter that can output JSON, but keep it optional.
- Always produce:
  - location candidates (text + optional geocode from a local gazetteer)
  - incident type
  - priority
  - suspects/victims/weapons/direction/vehicle

### Local Gazetteer
Create `backend/data/gazetteer.json` containing 20–50 known places for demo (e.g., "Clementi MRT", "NTU North Spine", "Jurong East", etc.) with lat/lng.
Matching:
- string contains or fuzzy match (simple)
- produce location confidence

## C) Priority & Units Recommendation
Rules-based (clear & explainable):
- If weapons_mentioned OR "stab" OR "gun" -> P1, police x2 + ambulance if injury
- If "unconscious" OR "not breathing" -> P1, ambulance + police if unsafe
- If "smoke" OR "fire" -> P1/P2, fire + ambulance
- If mental health keywords ("suicidal","self-harm") -> mental health unit + ambulance; police only if immediate violence risk
Return reasoning list.

## D) Signal Integrity / Authenticity Risk (0–100)
This is NOT a lie detector. It scores authenticity risk using:
1) Caller metadata:
   - caller_id_attestation UNKNOWN increases risk
   - repeat suspicious caller history increases risk
2) Content consistency:
   - location changes often or contradicts itself increases risk
   - implausible combos: "huge fire" + "nothing visible/smoke" is weak (small bump only)
3) Audio integrity (simulated):
   - if scenario marks as "replay_signature": increase risk
   - if repeated background signature across calls: increase risk
4) Cross-signal corroboration:
   - if incident claims FIRE but no sensor anomaly nearby -> increase risk
   - if we have supporting sensor events -> reduce risk
5) Burst/coordinated patterns (simulated):
   - many calls with similar text from different numbers -> risk boost OR credibility boost depending on corroboration

Output:
- risk_score int 0–100
- reasons: 3–6 short bullets

## E) CCTV Retrieval (Simulated) while call is ongoing
When location_confidence > 0.70:
- Compute time window:
  - default start = now - 120s
  - end = now
  - if transcript says “X minutes ago”, shift window accordingly
- Select cameras:
  - nearest N cameras within radius 300m
  - sort by distance + tag relevance (e.g., road cams for traffic)
- Return list to frontend; allow dispatcher to pin one.
- Show video in the UI using the local mp4 file path served by backend static route.

## F) Suggested Questions
Given missing fields, suggest 2–3 questions:
- If no location confirmed: “Nearest landmark / cross street?”
- If suspect info missing: “Can you describe clothing / direction?”
- If weapon unknown: “Any weapons involved?”
- If victims unknown: “Anyone injured / unconscious?”
Return as list; update dynamically.

## G) Audit Log
Log every:
- AI update (extraction change, risk score change)
- Dispatcher click (acknowledge/dispatch/mark suspicious)
- CCTV trigger/pin action
Store in AuditEvent and show on UI.

---

# API Design (FastAPI)

## REST
GET /api/incidents
GET /api/incidents/{id}
POST /api/incidents/{id}/action
  body: { "action": "ACKNOWLEDGE|DISPATCH|MARK_VERIFIED|MARK_SUSPICIOUS|RESOLVE", "payload": {...} }

GET /api/cameras/nearby?lat=...&lng=...&radius_m=300
GET /api/media/{path}  # serve static mp4 safely (whitelist to media folder)

## WebSocket
WS /ws/call/{call_session_id}
- backend streams incident_update messages
- frontend can send control messages:
  - {"type":"pin_camera","camera_id":"CAM-12"}
  - {"type":"dispatcher_note","text":"Caller reports 1 male suspect"}
  - {"type":"request_verification"}  # triggers question suggestions + increases scrutiny

---

# Scenario Data Files (must create)
Create in `backend/data/scenarios/` three JSON files:
- real.json
- prank.json
- spoof.json

Each includes:
{
 "scenario":"REAL",
 "caller_number":"+6591234567",
 "caller_id_attestation":"VERIFIED",
 "segments":[
   {"t_offset_sec":0,"text":"Help, my friend is bleeding... we are at Clementi MRT exit B"},
   ...
 ],
 "markers":{
   "replay_signature": false,
   "coordinated_burst": false
 },
 "sensor_feed":[
   {"sensor_type":"MOTION_SPIKE","t_offset_sec":15,"value":0.8,"confidence":0.7}
 ]
}

For PRANK scenario, include:
- caller history shows previous suspicious calls
- inconsistent location phrases
- no corroborating sensors

For SPOOF scenario, include:
- caller_id_attestation UNKNOWN
- replay_signature true
- content is dramatic but inconsistent
- weak corroboration

---

# Frontend Components (must implement)
- TranscriptPanel
- IncidentCard
- SearchCard
- SafetyCard
- DispatchRecommendationCard
- AuthenticityRiskPanel (score + reasons)
- CCTVPanel (camera list + video player + time window)
- CorroborationPanel (sensor events)
- SuggestedQuestionsPanel
- AuditTimeline
- SimulatorControls (scenario pick, start/stop)

Use Zustand or simple React state; keep it clean.

---

# Acceptance Criteria
1) Running `docker compose up` OR two commands (backend + frontend) starts the app.
2) Clicking “Start Scenario: REAL” begins streaming transcript and updates all cards live.
3) When location confidence crosses threshold, CCTV panel auto-populates nearby cameras and shows a playable mp4.
4) Authenticity risk score updates live with explainability reasons.
5) Dispatcher actions change incident status and write to audit log.
6) Incidents list shows created incidents and their final statuses.

---

# Repo Structure
/SignalSanctum/
  /backend/
    main.py
    db.py
    models.py
    schemas.py
    services/
      simulator.py
      extraction.py
      scoring.py
      cctv.py
      questions.py
    data/
      gazetteer.json
      scenarios/
    media/
      cctv/
        cam1.mp4
        cam2.mp4
  /frontend/
    src/
      pages/
      components/
      api/
      types/
    vite.config.ts
  docker-compose.yml (optional but preferred)
  README.md with setup + demo steps

---

# Implementation Notes
- Keep everything deterministic and demo-friendly.
- Provide mock data so it runs offline.
- Keep the AI explainable and human-in-the-loop.
- Do not claim “lie detection”; label it “Authenticity Risk / Signal Integrity Risk”.
- Ensure privacy: no face recognition, no personal content inspection; only metadata and patterns.

Now implement this full system.