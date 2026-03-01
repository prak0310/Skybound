<<<<<<< Updated upstream
# SignalSanctum Dispatch Copilot (Hackathon MVP)

Offline-first demo web app to assist 911/999 dispatchers during a live emergency call.

- **Frontend**: React + TypeScript + Vite
- **Backend**: Python FastAPI + SQLite (SQLModel)
- **Real-time**: WebSocket streaming (`/ws/call/{call_session_id}`)
- **AI/Logic**: deterministic heuristics (extraction, dispatch recommendation, authenticity risk)
- **Media**: simulated CCTV clips served locally from `backend/media/` (auto-generated if missing). For playable video, install [ffmpeg](https://ffmpeg.org/) so the backend can generate 1-second placeholder clips; otherwise a minimal embedded file is used (may appear empty in some browsers).

## Quickstart (two terminals)

### Backend

```bash
cd Skybound/backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```

### Frontend

```bash
cd Skybound/frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

**CCTV clips:** If videos appear empty, install [ffmpeg](https://ffmpeg.org/) and delete `backend/media/cctv/cam1.mp4` and `cam2.mp4`, then restart the backend so it can generate playable placeholders.

## Demo flow

1) Go to **Console** or **Settings / Simulator**
2) Click **Start Scenario** (REAL / PRANK / SPOOF)
3) Watch live transcript + incremental extraction update every ~1–2s
4) When **location confidence > 70%**, the **CCTV Panel** auto-populates nearby cameras and shows a playable mp4
5) Try **Request Verification**, **Inject** a segment, and the dispatcher action buttons (Acknowledge / Dispatch / Mark Verified / Mark Suspicious / Resolve)
6) Visit **Incidents** list to see stored incidents and statuses

## What “Authenticity Risk” means (important)

This is **not lie detection**. It’s an **operational risk score (0–100)** intended to highlight potential spoof/replay/prank/bot/coordinated-misinformation patterns using:

- simulated caller metadata (attestation)
- caller history
- content consistency (e.g., location changes)
- simulated audio integrity markers
- cross-signal corroboration (simulated sensors)

## Repo layout

```
SignalSanctum/
  backend/
    backend/main.py
    backend/models.py
    backend/services/
    backend/data/
    backend/media/
  frontend/
    src/pages/
    src/components/
    src/api/
  docker-compose.yml
```
=======
# Skybound

DLW hackathon
>>>>>>> Stashed changes

