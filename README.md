# SignalSanctum Dispatch Copilot (Hackathon MVP)

Offline-first demo web app to assist 911/999 dispatchers during a live emergency call.

- **Frontend**: React + TypeScript + Vite
- **Backend**: Python FastAPI + SQLite (SQLModel)
- **Real-time**: WebSocket streaming (`/ws/call/{call_session_id}`)
- **AI/Logic**: deterministic heuristics (extraction, dispatch recommendation, authenticity risk)
- **Media**: simulated CCTV clips served locally from `backend/media/` (auto-generated if missing)

## Quickstart (two terminals)

### Backend

```bash
cd SignalSanctum/backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```

### Frontend

```bash
cd SignalSanctum/frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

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

