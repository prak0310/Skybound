from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from openai import OpenAI

from services.llm import get_effective_api_key

SYSTEM_PROMPT_PASS1 = """
You are an emergency-call transcript annotator.

Task:
1) For each utterance, classify speaker_role as exactly one of: "victim" or "dispatcher".
2) Add persona:
   - victim: "Distressed caller reporting danger/injury and requesting help"
   - dispatcher: "Calm emergency operator gathering details and giving safety instructions"
3) Clean transcript text into clear, report-ready English that makes real-world sense:
   - fix grammar and broken ASR fragments
   - infer likely intended words from local context
   - do not invent new facts
   - if uncertain, still give best guess but mark uncertain phrase as [uncertain]
4) Also produce a short global context_summary (1-3 sentences) from the full call.

Return ONLY valid JSON:
{
  "context_summary": "...",
  "items": [
    {
      "id": 1,
      "speaker_role": "victim",
      "persona": "...",
      "cleaned_text": "...",
      "confidence": 0.0
    }
  ]
}
""".strip()

SYSTEM_PROMPT_PASS2 = """
You are refining an emergency-call transcript after seeing full-call context.

Goal:
- Improve each cleaned_text so the transcript is coherent and realistic.
- Use context_summary + neighboring turns to fix probable ASR errors.
- Prefer meaningful phrasing over literal nonsense fragments.
- Keep facts faithful to source; do not add new events.
- If a term is still unclear, keep the best guess and tag only that fragment as [uncertain].

Return ONLY valid JSON:
{
  "items": [
    {
      "id": 1,
      "speaker_role": "victim",
      "persona": "...",
      "cleaned_text": "...",
      "confidence": 0.0
    }
  ]
}
""".strip()

_MULTI_SPACE_RE = re.compile(r"\s+")


def _cheap_cleanup(text: str) -> str:
    cleaned = _MULTI_SPACE_RE.sub(" ", text.strip())
    if not cleaned:
        return ""
    if cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def _fallback(rows: list[dict[str, Any]]) -> dict[str, Any]:
    items = []
    for row in rows:
        text = str(row.get("raw_text") or "")
        cleaned = _cheap_cleanup(text)
        items.append(
            {
                "id": row["id"],
                "speaker_role": "victim",
                "persona": "Distressed caller reporting danger/injury and requesting help",
                "cleaned_text": cleaned or text,
                "confidence": 0.2,
            }
        )
    return {"context_summary": "", "items": items}


def _call_json(
    *,
    client: OpenAI,
    model: str,
    system_prompt: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    # Match the user's reference implementation: Responses API with input_text blocks.
    response = client.responses.create(
        model=model,
        temperature=0.1,
        input=[
            {"role": "system", "content": [{"type": "input_text", "text": system_prompt}]},
            {"role": "user", "content": [{"type": "input_text", "text": json.dumps(payload, ensure_ascii=False)}]},
        ],
        timeout=25,
    )
    content = response.output_text or "{}"
    return json.loads(content)


async def postprocess_transcript_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Post-process transcript rows using a two-pass LLM cleanup.

    Rows shape:
    [{ "id": int, "offset_s": int, "time": str, "raw_text": str }]
    """
    api_key = get_effective_api_key()
    if not api_key:
        return _fallback(rows)

    # Match user script default model explicitly.
    model = "gpt-4.1-mini"
    client = OpenAI(api_key=api_key)
    loop = asyncio.get_running_loop()

    def _run() -> dict[str, Any]:
        pass1 = _call_json(
            client=client,
            model=model,
            system_prompt=SYSTEM_PROMPT_PASS1,
            payload={
                "conversation": rows,
                "rules": {"allowed_roles": ["victim", "dispatcher"], "keep_ids_exact": True},
            },
        )

        pass2 = _call_json(
            client=client,
            model=model,
            system_prompt=SYSTEM_PROMPT_PASS2,
            payload={
                "conversation": rows,
                "draft_items": pass1.get("items", []),
                "context_summary": pass1.get("context_summary", ""),
                "rules": {"allowed_roles": ["victim", "dispatcher"], "keep_ids_exact": True},
            },
        )

        by_id_1 = {int(x["id"]): x for x in pass1.get("items", []) if isinstance(x, dict) and "id" in x}
        by_id_2 = {int(x["id"]): x for x in pass2.get("items", []) if isinstance(x, dict) and "id" in x}

        merged = []
        for row in rows:
            ai = by_id_2.get(row["id"]) or by_id_1.get(row["id"]) or {}
            raw_text = str(row.get("raw_text") or "")
            merged.append(
                {
                    "id": row["id"],
                    "speaker_role": str(ai.get("speaker_role") or "victim"),
                    "persona": str(
                        ai.get("persona")
                        or "Distressed caller reporting danger/injury and requesting help"
                    ),
                    "cleaned_text": str(ai.get("cleaned_text") or raw_text),
                    "confidence": float(ai.get("confidence") or 0.0),
                }
            )

        return {
            "context_summary": str(pass1.get("context_summary") or ""),
            "items": merged,
        }

    try:
        return await loop.run_in_executor(None, _run)
    except Exception:
        return _fallback(rows)
