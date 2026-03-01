from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from models import Camera, IncidentType
from services.extraction import parse_minutes_ago


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlng / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def compute_time_window(now: datetime, transcript_full: str) -> tuple[datetime, datetime]:
    mins_ago = parse_minutes_ago(transcript_full)
    if mins_ago is None:
        end = now
        start = now - timedelta(seconds=120)
        return start, end
    end = now - timedelta(minutes=mins_ago)
    start = end - timedelta(seconds=120)
    return start, end


def _tag_relevance_score(incident_type: IncidentType, tags: list[str]) -> float:
    tags_l = [t.lower() for t in tags]
    if incident_type == IncidentType.TRAFFIC:
        return 1.0 if any("road" in t or "junction" in t for t in tags_l) else 0.4
    if incident_type == IncidentType.FIRE:
        return 1.0 if any("mall" in t or "residential" in t for t in tags_l) else 0.6
    if incident_type in {IncidentType.VIOLENCE, IncidentType.THEFT}:
        return 1.0 if any("mrt" in t or "mall" in t or "entrance" in t for t in tags_l) else 0.6
    return 0.5


def select_nearby_cameras(
    *,
    incident_type: IncidentType,
    lat: float,
    lng: float,
    cameras: list[Camera],
    radius_m: float = 300.0,
    limit: int = 6,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for cam in cameras:
        dist = haversine_m(lat, lng, cam.lat, cam.lng)
        if dist > radius_m:
            continue
        rel = _tag_relevance_score(incident_type, cam.tags or [])
        score = (1.0 / (1.0 + dist)) * 0.7 + rel * 0.3
        rows.append(
            {
                "camera_id": cam.camera_id,
                "name": cam.name,
                "distance_m": float(round(dist, 1)),
                "video_path": cam.sample_video_path,
                "_score": float(score),
            }
        )
    rows.sort(key=lambda r: r["_score"], reverse=True)
    for r in rows:
        r.pop("_score", None)
    return rows[:limit]

