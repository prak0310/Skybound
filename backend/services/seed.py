from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from sqlmodel import Session, select

from models import Camera, CallerHistory, StreamType


def seed_cameras(session: Session, data_dir: Path) -> None:
    cams_path = data_dir / "cameras.json"
    raw = json.loads(cams_path.read_text(encoding="utf-8"))
    existing = {c.camera_id for c in session.exec(select(Camera)).all()}
    for item in raw:
        if item["camera_id"] in existing:
            continue
        cam = Camera(
            camera_id=item["camera_id"],
            name=item["name"],
            lat=float(item["lat"]),
            lng=float(item["lng"]),
            street=item["street"],
            tags=item.get("tags") or [],
            stream_type=StreamType(item.get("stream_type", "RECORDING")),
            sample_video_path=item["sample_video_path"],
        )
        session.add(cam)
    session.commit()


def upsert_caller_history(
    session: Session,
    *,
    caller_number: str,
    total_calls_add: int = 0,
    suspicious_calls_add: int = 0,
    notes: str | None = None,
) -> CallerHistory:
    ch = session.get(CallerHistory, caller_number)
    now = datetime.utcnow()
    if not ch:
        ch = CallerHistory(
            caller_number=caller_number,
            total_calls=max(0, total_calls_add),
            suspicious_calls=max(0, suspicious_calls_add),
            last_call_time=now,
            notes=notes,
        )
        session.add(ch)
        session.commit()
        return ch
    ch.total_calls = int(ch.total_calls) + int(total_calls_add)
    ch.suspicious_calls = int(ch.suspicious_calls) + int(suspicious_calls_add)
    ch.last_call_time = now
    if notes is not None:
        ch.notes = notes
    session.add(ch)
    session.commit()
    return ch

