from __future__ import annotations

import asyncio
import base64
from pathlib import Path
from typing import Any

from openai import OpenAI

from services.llm import get_effective_api_key


def _build_prompt(*, location_text: str, lat: float, lng: float, landmarks: list[str]) -> str:
    lm = ", ".join(landmarks[:5]) if landmarks else "nearby roads and landmarks"
    return (
        "Generate a highly detailed top-down city navigation map image in a clean modern cartographic style. "
        "Use dense realistic road geometry (major/minor roads), blocks, parks, waterways, and transit hints. "
        "Use muted light-gray base roads, soft green parks, light blue water, and readable subtle labels. "
        "Look like a real modern navigation map screenshot, but do not copy any logos/UI from branded providers. "
        "Add one clear red pin exactly at the center location. "
        "No fantasy content, no stylized illustration, no perspective view, no 3D tilt.\n"
        f"Center location label: {location_text}\n"
        f"Approximate coordinates: {lat:.5f}, {lng:.5f}\n"
        f"Nearby landmarks to include when possible: {lm}"
    )


def _extract_image_url_or_data(image_result: Any) -> str | None:
    data = getattr(image_result, "data", None)
    if not data or len(data) == 0:
        return None
    first = data[0]
    url = getattr(first, "url", None)
    if isinstance(url, str) and url:
        return url
    b64 = getattr(first, "b64_json", None)
    if isinstance(b64, str) and b64:
        return f"data:image/png;base64,{b64}"
    return None


def _reference_image_paths() -> list[Path]:
    base = Path(__file__).resolve().parents[1]  # backend/
    ref_dir = base / "data" / "map_style_refs"
    if not ref_dir.exists():
        return []
    paths: list[Path] = []
    for name in sorted(ref_dir.iterdir()):
        if not name.is_file():
            continue
        if name.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            continue
        paths.append(name)
    return paths[:3]


def load_primary_style_reference_data_url() -> str:
    """
    Return map_ref_1 as a data URL if present.
    """
    refs = _reference_image_paths()
    if not refs:
        return ""
    primary = refs[0]
    suffix = primary.suffix.lower()
    mime = "image/jpeg" if suffix in {".jpg", ".jpeg"} else "image/png"
    try:
        raw = primary.read_bytes()
    except Exception:
        return ""
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


async def generate_openai_map_image(
    *,
    location_text: str,
    lat: float,
    lng: float,
    landmarks: list[str],
) -> dict[str, str]:
    api_key = get_effective_api_key()
    if not api_key:
        return {"image_url": "", "error": "OPENAI_API_KEY is not configured."}

    prompt = _build_prompt(
        location_text=location_text,
        lat=lat,
        lng=lng,
        landmarks=landmarks,
    )
    client = OpenAI(api_key=api_key)
    loop = asyncio.get_running_loop()

    def _run() -> dict[str, str]:
        fallback_error = ""
        refs = _reference_image_paths()
        if refs:
            files = []
            try:
                for p in refs:
                    files.append(open(p, "rb"))
                # Use image editing with references to borrow style/layout characteristics.
                edited = client.images.edit(
                    model="gpt-image-1",
                    image=files,
                    prompt=prompt,
                    size="1536x1024",
                    quality="high",
                )
                image_url = _extract_image_url_or_data(edited)
                if image_url:
                    return {"image_url": image_url, "error": ""}
            except Exception as exc:
                # Fall back to generation if edits with references fail in this SDK/runtime.
                fallback_error = str(exc)
            finally:
                for f in files:
                    try:
                        f.close()
                    except Exception:
                        pass
        else:
            fallback_error = ""

        try:
            result = client.images.generate(
                model="gpt-image-1",
                prompt=prompt,
                size="1536x1024",
                quality="high",
            )
            image_url = _extract_image_url_or_data(result)
            if image_url:
                return {"image_url": image_url, "error": ""}
            return {"image_url": "", "error": "OpenAI returned no image payload."}
        except Exception as exc:
            msg = str(exc)
            if fallback_error:
                msg = f"{fallback_error} | fallback_generate: {msg}"
            return {"image_url": "", "error": msg}

    return await loop.run_in_executor(None, _run)
