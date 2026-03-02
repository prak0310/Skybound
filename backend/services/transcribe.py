import asyncio
import base64
import json
import os

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import websockets

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_WS_URL = "wss://api.openai.com/v1/realtime?intent=transcription"
OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
RATE = 24000

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


speaker_cache: dict[str, str | None] = {"mic1": None, "mic2": None}

async def classify_speaker(text: str, mic_id: str) -> str:
    """
    Uses GPT to decide if this chunk is from the Caller or Receiver.
    After the first successful classification per mic, caches the result
    so we don't call the API again for that mic.
    """
    if speaker_cache[mic_id] is not None:
        return speaker_cache[mic_id]

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                OPENAI_CHAT_URL,
                headers={
                    "Authorization": f"Bearer {OPENAI_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "gpt-4o-mini",
                    "max_tokens": 10,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are analyzing an emergency call transcript.\n"
                                "A CALLER is the person in distress: they report the emergency, "
                                "describe what is happening, give their location, express fear or urgency.\n"
                                "A RECEIVER is the emergency dispatcher: they ask questions, "
                                "confirm details, give instructions, stay calm and professional.\n"
                                "Reply with exactly one word: caller or receiver."
                            ),
                        },
                        {
                            "role": "user",
                            "content": f'Transcript: "{text}"',
                        },
                    ],
                },
            )
            data = response.json()
            label = data["choices"][0]["message"]["content"].strip().lower()

            if label not in ("caller", "receiver"):
                label = "caller" if mic_id == "mic1" else "receiver"

    except Exception:
        # Fallback: assume mic1=caller, mic2=receiver
        label = "caller" if mic_id == "mic1" else "receiver"

    speaker_cache[mic_id] = label
    return label


async def handle_mic(client_ws: WebSocket, mic_id: str):
    """
    Opens one OpenAI Realtime transcription session for a single mic.
    - Streams audio from browser → OpenAI
    - On delta: forwards live text to frontend immediately
    - On completed: classifies speaker via GPT, sends labeled result to frontend
    """
    headers = {"Authorization": f"Bearer {OPENAI_API_KEY}"}

    try:
        async with websockets.connect(OPENAI_WS_URL, additional_headers=headers) as openai_ws:

           
            await openai_ws.send(json.dumps({
                "type": "session.update",
                "session": {
                    "type": "transcription",
                    "audio": {
                        "input": {
                            "format": {"type": "audio/pcm", "rate": RATE},
                            "transcription": {"model": "gpt-4o-transcribe"},
                            "turn_detection": {
                                "type": "server_vad",
                                "threshold": 0.5,
                                "prefix_padding_ms": 200,
                                "silence_duration_ms": 250,
                            },
                        }
                    },
                },
            }))

            async def forward_audio():
                """Stream raw PCM bytes from browser → OpenAI."""
                async for chunk in client_ws.iter_bytes():
                    b64 = base64.b64encode(chunk).decode("ascii")
                    await openai_ws.send(json.dumps({
                        "type": "input_audio_buffer.append",
                        "audio": b64,
                    }))

            async def receive_transcript():
                """Handle OpenAI transcript events and send labeled results to frontend."""
                async for raw in openai_ws:
                    event = json.loads(raw)
                    t = event.get("type", "")

                    if t == "conversation.item.input_audio_transcription.delta":
                        # Live typing — no classification needed yet
                        await client_ws.send_json({
                            "type": "delta",
                            "mic": mic_id,
                            "delta": event.get("delta", ""),
                        })

                    elif t == "conversation.item.input_audio_transcription.completed":
                        text = event.get("transcript", "").strip()
                        if text:
                            speaker = await classify_speaker(text, mic_id)
                            await client_ws.send_json({
                                "type": "completed",
                                "mic": mic_id,
                                "speaker": speaker,   # "caller" or "receiver"
                                "text": text,
                            })

                    elif t == "error":
                        await client_ws.send_json({
                            "type": "error",
                            "message": str(event),
                        })

            await asyncio.gather(forward_audio(), receive_transcript())

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await client_ws.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass


@app.websocket("/ws/mic1")
async def mic1_endpoint(ws: WebSocket):
    await ws.accept()
    await handle_mic(ws, "mic1")


@app.websocket("/ws/mic2")
async def mic2_endpoint(ws: WebSocket):
    await ws.accept()
    await handle_mic(ws, "mic2")


@app.post("/reset")
async def reset_cache():
    """Call this between calls to clear the speaker classification cache."""
    speaker_cache["mic1"] = None
    speaker_cache["mic2"] = None
    return {"status": "reset"}