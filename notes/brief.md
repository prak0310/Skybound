# SignalSanctum Dispatch Copilot (Hackathon MVP)

Goal: Full-stack web app to assist emergency dispatchers during live calls.
Simulate telephony, CCTV, and sensors offline; architecture like a real system.

## Stack
Frontend: React + TS + Vite
Backend: FastAPI (Python)
DB: SQLite (SQLModel/SQLAlchemy)
Realtime: WebSocket streaming transcript + incremental extraction
AI: deterministic rules + optional sklearn IsolationForest; optional LLM adapter with mock fallback

## Key features
- Simulator: stream transcript segments every 1–2s from JSON scenarios
- Live extraction: location (with local gazetteer), type, priority, suspects/victims/weapons
- Dispatch recommendation: units + reasoning (rules-based)
- Authenticity risk score 0–100 with explainability (NOT lie detection)
- CCTV retrieval (mock): if location_confidence > 0.70, show nearby cameras + local mp4
- Suggested next questions based on missing fields
- Audit log for AI updates + dispatcher actions

## Pages
1) Dispatcher Console (3 columns + bottom audit timeline)
2) Incidents List
3) Settings/Simulator

## Repo structure target
/backend (services: simulator, extraction, scoring, cctv, questions; data: gazetteer + scenarios; media: cctv mp4)
 /frontend (components + pages)
Optional docker-compose