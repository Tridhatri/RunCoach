import json
import os
import base64
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from coach import RunningCoach

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("runcoach")

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="frontend"), name="static")


@app.get("/")
async def root():
    with open("frontend/index.html") as f:
        return HTMLResponse(f.read())


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    log.info("[WS] Client connected")
    coach = RunningCoach(api_subscription_key=os.getenv("SARVAM_API_KEY"))
    last_pace = 7.0
    pending_recording_duration = 0.0  # set by recording_meta message before audio bytes
    breath_history = []

    try:
        while True:
            # Receive either text (JSON) or bytes (audio)
            message = await websocket.receive()

            if message["type"] == "websocket.receive":
                try:
                    if message.get("bytes"):
                        audio_bytes = message["bytes"]
                        transcript, breath = await coach.transcribe_and_analyze(
                            audio_bytes, pending_recording_duration
                        )
                        if transcript.strip():
                            breath_history.append(breath)
                            response = await coach.respond_to_runner(transcript, last_pace, breath)
                            await websocket.send_json({
                                "type": "coach_message",
                                "text": response["text"],
                                "audio": response["audio"],
                                "transcript": transcript,
                                "breath": {
                                    "score": breath["score"],
                                    "label": breath["label"],
                                    "zone": breath["zone"],
                                    "wpm": breath["wpm"],
                                },
                            })
                        else:
                            await websocket.send_json({"type": "status", "text": "Didn't catch that — try again"})

                    elif message.get("text"):
                        data = json.loads(message["text"])
                        msg_type = data.get("type")

                        if msg_type == "start":
                            lang = data.get("language", "en-IN")
                            coach.avatar = data.get("avatar", "maya")
                            coach.set_language(lang)

                        elif msg_type == "recording_meta":
                            pending_recording_duration = data.get("duration_s", 0.0)

                        elif msg_type == "run_data":
                            pace = data.get("pace", last_pace)
                            elapsed = data.get("elapsed", 0)
                            if pace > 0:
                                last_pace = pace
                            log.info(f"[RUN] elapsed={elapsed}s pace={last_pace:.2f} min/km")

                            response = await coach.check_in(last_pace, elapsed)
                            if response["text"]:
                                await websocket.send_json({
                                    "type": "coach_message",
                                    "text": response["text"],
                                    "audio": response["audio"],
                                })

                        elif msg_type == "pace_alert":
                            pace = data.get("pace", last_pace)
                            last_pace = pace
                            response = await coach.pace_alert(pace)
                            if response["text"]:
                                await websocket.send_json({
                                    "type": "coach_message",
                                    "text": response["text"],
                                    "audio": response["audio"],
                                })

                        elif msg_type == "run_end":
                            stats = data.get("stats", {})
                            stats["breath_checks"] = breath_history
                            summary = await coach.post_run_summary(stats)
                            await websocket.send_json({
                                "type": "run_summary",
                                "text": summary["text"],
                                "audio": summary["audio"],
                            })

                except Exception as e:
                    log.error(f"[ERR] {e}")
                    await websocket.send_json({"type": "status", "text": f"Error: {str(e)[:80]}"})

    except (WebSocketDisconnect, RuntimeError):
        log.info("[WS] Client disconnected")
