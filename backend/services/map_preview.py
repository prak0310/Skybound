from __future__ import annotations

import json
import math
import os
import re
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from services.extraction import Gazetteer

_PIN_RE = re.compile(r"\b\d{5,6}\b")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _norm(text: str) -> str:
    return _NON_ALNUM_RE.sub(" ", text.lower()).strip()


def _token_set(text: str) -> set[str]:
    n = _norm(text)
    return {t for t in n.split() if t}


def _best_gazetteer_match(location_text: str, gazetteer: Gazetteer) -> tuple[float, float] | None:
    target = _norm(location_text)
    if not target:
        return None

    target_tokens = _token_set(location_text)
    best_score = 0.0
    best_coords: tuple[float, float] | None = None

    for place in gazetteer.places:
        p = _norm(place.text)
        if not p:
            continue
        if p == target or p in target or target in p:
            return place.lat, place.lng

        overlap = 0.0
        place_tokens = _token_set(place.text)
        if target_tokens and place_tokens:
            overlap = len(target_tokens & place_tokens) / max(len(target_tokens), 1)
        sim = SequenceMatcher(a=target, b=p).ratio()
        score = max(sim, overlap)
        if score > best_score:
            best_score = score
            best_coords = (place.lat, place.lng)

    if best_score >= 0.52:
        return best_coords
    return None


def _geocode_text_nominatim(query: str) -> tuple[float, float] | None:
    q = query.strip()
    if not q:
        return None

    params = urlencode({"format": "jsonv2", "limit": 1, "q": q})
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    req = Request(url, headers={"User-Agent": "signalsanctum/1.0"})
    with urlopen(req, timeout=5) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, list) or not payload:
        return None
    top = payload[0]
    lat = float(top.get("lat"))
    lng = float(top.get("lon"))
    return lat, lng


def resolve_active_event_coords(
    *,
    location_text: str,
    lat: float | None,
    lng: float | None,
    gazetteer: Gazetteer,
) -> dict[str, Any]:
    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
        return {"lat": float(lat), "lng": float(lng), "source": "extraction"}

    text = (location_text or "").strip()
    if text:
        match = _best_gazetteer_match(text, gazetteer)
        if match:
            return {"lat": match[0], "lng": match[1], "source": "gazetteer"}

        pin = _PIN_RE.search(text)
        query = pin.group(0) if pin else text
        try:
            geo = _geocode_text_nominatim(query)
            if geo:
                return {"lat": geo[0], "lng": geo[1], "source": "nominatim"}
        except Exception:
            pass

    # Stable fallback center (Singapore) so the map section is never blank.
    return {"lat": 1.3521, "lng": 103.8198, "source": "default"}


def build_map_image_url(*, lat: float, lng: float, width: int = 960, height: int = 560, zoom: int = 14) -> str:
    """
    Build a static map image URL for the Active Event Map.

    If GOOGLE_MAPS_API_KEY is configured, use Google Static Maps; otherwise
    fall back to OpenStreetMap tiles so the app still works without a key.
    """
    center = f"{lat},{lng}"
    api_key = os.getenv("GOOGLE_MAPS_API_KEY") or ""
    if api_key:
        return (
            "https://maps.googleapis.com/maps/api/staticmap"
            f"?center={center}&zoom={zoom}&size={width}x{height}&maptype=roadmap&key={api_key}"
        )

    return (
        "https://staticmap.openstreetmap.de/staticmap.php"
        f"?center={center}&zoom={zoom}&size={width}x{height}&maptype=mapnik"
    )


def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def build_nearby_landmarks(
    *,
    center_lat: float,
    center_lng: float,
    gazetteer: Gazetteer,
    limit: int = 6,
) -> list[dict[str, Any]]:
    ranked: list[dict[str, Any]] = []
    for p in gazetteer.places:
        d_m = _haversine_m(center_lat, center_lng, p.lat, p.lng)
        if d_m > 3200:
            continue
        ranked.append(
            {
                "name": p.text,
                "lat": p.lat,
                "lng": p.lng,
                "distance_m": float(round(d_m, 1)),
            }
        )

    ranked.sort(key=lambda x: x["distance_m"])
    filtered: list[dict[str, Any]] = []
    seen = set()
    for item in ranked:
        name = str(item["name"]).strip()
        key = _norm(name)
        if not key or key in seen:
            continue
        seen.add(key)
        filtered.append(item)
        if len(filtered) >= limit:
            break
    return filtered
