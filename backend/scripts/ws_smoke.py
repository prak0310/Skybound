import asyncio
import json
import sys

import websockets


async def main(call_id: str) -> None:
    uri = f"ws://localhost:8000/ws/call/{call_id}"
    async with websockets.connect(uri) as ws:
        for _ in range(3):
            msg = await ws.recv()
            data = json.loads(msg)
            print(
                data.get("type"),
                data.get("incident_id"),
                data.get("transcript_segment"),
                "cctv_triggered=" + str((data.get("cctv") or {}).get("triggered")),
                "risk=" + str((data.get("authenticity") or {}).get("risk_score")),
            )


if __name__ == "__main__":
    call_id = sys.argv[1]
    asyncio.run(main(call_id))

