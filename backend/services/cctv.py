from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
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
    explicit = _extract_window_from_text(now=now, text=transcript_full)
    if explicit is not None:
        return explicit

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


def _minutes_from_token(raw: str) -> Optional[int]:
    s = raw.strip().lower().replace(".", ":")
    compact = re.fullmatch(r"(\d{3,4})", s)
    if compact:
        digits = compact.group(1)
        hh = int(digits[:-2])
        mm = int(digits[-2:])
        if hh >= 24 or mm >= 60:
            return None
        return hh * 60 + mm

    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", s)
    if not m:
        return None

    hh = int(m.group(1))
    mm = int(m.group(2) or "0")
    ampm = m.group(3)
    if mm >= 60:
        return None

    if ampm:
        if hh < 1 or hh > 12:
            return None
        if ampm == "am":
            hh = 0 if hh == 12 else hh
        else:
            hh = 12 if hh == 12 else hh + 12
    elif hh >= 24:
        return None
    return hh * 60 + mm


def _extract_window_from_text(now: datetime, text: str) -> Optional[tuple[datetime, datetime]]:
    # Examples:
    # - "1230 1330"
    # - "12:30-13:30"
    # - "12:30pm to 1:30pm"
    for pat in [
        r"(\d{1,2}(?::|\.)?\d{0,2}\s*(?:am|pm)?)\s*(?:-|to|until)\s*(\d{1,2}(?::|\.)?\d{0,2}\s*(?:am|pm)?)",
        r"\b(\d{3,4})\s+(\d{3,4})\b",
    ]:
        m = re.search(pat, text, re.IGNORECASE)
        if not m:
            continue
        start_m = _minutes_from_token(m.group(1))
        end_m = _minutes_from_token(m.group(2))
        if start_m is None or end_m is None:
            continue
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = day + timedelta(minutes=start_m)
        end = day + timedelta(minutes=end_m)
        if end <= start:
            end += timedelta(days=1)
        return start, end

    single = re.search(r"\b(\d{1,2}(?::|\.)\d{2}\s*(?:am|pm)?|\d{3,4})\b", text, re.IGNORECASE)
    if single:
        center_m = _minutes_from_token(single.group(1))
        if center_m is not None:
            day = now.replace(hour=0, minute=0, second=0, microsecond=0)
            center = day + timedelta(minutes=center_m)
            return center - timedelta(minutes=10), center + timedelta(minutes=10)

    return None


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", s.lower()) if len(t) > 2}


def _location_tokens(s: str) -> set[str]:
    """Tokens useful for matching location names (allow 2-letter like MRT)."""
    return {t for t in re.findall(r"[a-z0-9]+", s.lower()) if len(t) >= 2}


def _parse_media_stem(stem: str) -> tuple[str, Optional[int], Optional[int]]:
    """
    Parse a stem like "Clementi MRT Station - 1230 1330" into
    (location_part, start_minutes_since_midnight, end_minutes_since_midnight).
    """
    # Match " - 1230 1330" or " - 12:30 13:30" at the end.
    time_part = re.search(r"\s*-\s*(\d{3,4})\s+(\d{3,4})\s*$", stem)
    if time_part:
        try:
            s1, s2 = time_part.group(1), time_part.group(2)
            start_m = int(s1[:-2]) * 60 + int(s1[-2:])
            end_m = int(s2[:-2]) * 60 + int(s2[-2:])
            if 0 <= start_m < 24 * 60 and 0 <= end_m < 24 * 60:
                location_part = stem[: time_part.start()].strip()
                return location_part, start_m, end_m
        except (ValueError, IndexError):
            pass
    location_part = stem.strip()
    return location_part, None, None


def select_cctv_media_by_location_and_time(
    media_dir: Path,
    location_text: str,
    time_reference: dict[str, Any],
    now: datetime,
) -> list[dict[str, Any]]:
    """
    Scan media_dir/cctv for MP4 files whose filename matches location and time.
    Filenames expected like: "Clementi MRT Station - 1230 1330.mp4".
    Returns list of { camera_id, name, distance_m, video_path, time_window }.
    """
    cctv_dir = media_dir / "cctv"
    if not cctv_dir.is_dir():
        return []

    loc_tokens = _location_tokens((location_text or "").strip())
    if not loc_tokens:
        return []

    # Target time: for CCTV we want the moment of the incident.
    tref_type = str(time_reference.get("type") or "UNKNOWN").upper()
    minutes_ago = time_reference.get("minutes_ago")
    if tref_type == "MINUTES_AGO" and isinstance(minutes_ago, (int, float)) and minutes_ago >= 0:
        target = now - timedelta(minutes=int(minutes_ago))
    else:
        target = now

    target_minutes = target.hour * 60 + target.minute

    candidates: list[tuple[float, Path, str, Optional[int], Optional[int]]] = []  # (score, path, location_part, start_m, end_m)  # score, path, location_part, start_m, end_m
    for ext in ("*.mp4", "*.MP4", "*.mov", "*.MOV"):
        for path in cctv_dir.glob(ext):
            if not path.is_file():
                continue
            stem = path.stem
            location_part, start_m, end_m = _parse_media_stem(stem)
            file_loc_tokens = _location_tokens(location_part)
            overlap = len(loc_tokens & file_loc_tokens) / max(1, len(loc_tokens))
            if overlap < 0.3:
                continue

            # Prefer clips whose time window contains target (time-of-day).
            time_score = 0.0
            if start_m is not None and end_m is not None:
                if end_m <= start_m:
                    end_m = end_m + 24 * 60
                target_m = target_minutes
                if target_m < start_m:
                    target_m += 24 * 60
                if start_m <= target_m < end_m:
                    time_score = 2.0
                else:
                    # Distance from target to window (minutes)
                    dist = min(abs(target_m - start_m), abs(target_m - end_m))
                    time_score = max(0.0, 1.0 - dist / 120.0)

            score = overlap + time_score
            candidates.append((score, path, location_part, start_m, end_m))

    candidates.sort(key=lambda x: (-x[0], x[1].name))
    out: list[dict[str, Any]] = []
    seen_stems: set[str] = set()
    for score, path, location_part, start_m, end_m in candidates[:12]:
        stem = path.stem
        if stem in seen_stems:
            continue
        seen_stems.add(stem)
        rel = path.relative_to(media_dir)
        video_path = rel.as_posix()
        time_window: dict[str, str] = {}
        if start_m is not None and end_m is not None:
            day = now.replace(hour=0, minute=0, second=0, microsecond=0)
            start_dt = day + timedelta(minutes=start_m)
            end_dt = day + timedelta(minutes=end_m)
            if end_dt <= start_dt:
                end_dt += timedelta(days=1)
            time_window = {"start": start_dt.isoformat(), "end": end_dt.isoformat()}
        out.append({
            "camera_id": stem,
            "name": location_part,
            "distance_m": 0.0,
            "video_path": video_path,
            "time_window": time_window,
        })
    return out


def _extract_clip_window(path: Path) -> Optional[tuple[int, int]]:
    stem = path.stem
    explicit = _extract_window_from_text(datetime.utcnow(), stem)
    if explicit is None:
        return None
    start, end = explicit
    return start.hour * 60 + start.minute, end.hour * 60 + end.minute


def _window_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    # Normalize potential overnight windows.
    if a_end <= a_start:
        a_end += 24 * 60
    if b_end <= b_start:
        b_end += 24 * 60
    return max(a_start, b_start) < min(a_end, b_end)


def _choose_video_path_for_camera(
    *,
    cam: Camera,
    media_dir: Optional[Path],
    window_start: Optional[datetime],
    window_end: Optional[datetime],
) -> Optional[str]:
    if media_dir is None:
        return None
    if not media_dir.exists() or not media_dir.is_dir():
        return None

    files: list[Path] = []
    for ext in ("*.mp4", "*.mov", "*.mkv", "*.webm", "*.MP4", "*.MOV", "*.MKV", "*.WEBM"):
        files.extend(media_dir.rglob(ext))
    if not files:
        return None

    cam_tokens = _tokens(" ".join([cam.name, cam.street, *(cam.tags or [])]))
    req_start = req_end = None
    if window_start and window_end:
        req_start = window_start.hour * 60 + window_start.minute
        req_end = window_end.hour * 60 + window_end.minute

    best: tuple[float, Path] | None = None
    best_location_only: tuple[float, Path] | None = None
    for f in files:
        file_tokens = _tokens(f.stem)
        overlap = len(cam_tokens & file_tokens)
        if overlap == 0:
            continue

        clip_window = _extract_clip_window(f)
        score = float(overlap)
        if clip_window is not None and req_start is not None and req_end is not None:
            if _window_overlap(req_start, req_end, clip_window[0], clip_window[1]):
                score += 2.0
                if best is None or score > best[0]:
                    best = (score, f)
            else:
                # Keep a location-only fallback in case no clip matches time window.
                if best_location_only is None or score > best_location_only[0]:
                    best_location_only = (score, f)
            continue

        if req_start is not None and req_end is not None and clip_window is not None:
            score += 2.0
        if best is None or score > best[0]:
            best = (score, f)

    if best is None:
        best = best_location_only
    if best is None:
        return None

    rel = best[1].resolve().relative_to(media_dir.resolve())
    return rel.as_posix()


def select_nearby_cameras(
    *,
    incident_type: IncidentType,
    lat: float,
    lng: float,
    cameras: list[Camera],
    window_start: Optional[datetime] = None,
    window_end: Optional[datetime] = None,
    media_dir: Optional[Path] = None,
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
                "video_path": _choose_video_path_for_camera(
                    cam=cam,
                    media_dir=media_dir,
                    window_start=window_start,
                    window_end=window_end,
                )
                or (
                    cam.sample_video_path
                    if media_dir and (media_dir / cam.sample_video_path).exists()
                    else None
                ),
                "_score": float(score),
            }
        )
    rows.sort(key=lambda r: r["_score"], reverse=True)
    for r in rows:
        r.pop("_score", None)
    return rows[:limit]

