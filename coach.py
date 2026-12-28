import asyncio
import base64
import io
import logging
import time
from sarvamai import SarvamAI

log = logging.getLogger("runcoach")

ZONE2_MIN_PACE = 6.0   # min/km — faster than this = too fast for zone 2
ZONE2_MAX_PACE = 7.5   # min/km — slower than this = too easy

CHECK_IN_INTERVAL = 120  # seconds

SYSTEM_PROMPT = """You are an encouraging running coach specializing in zone 2 training.
Zone 2 is an easy, conversational pace — the runner should be able to speak in full sentences.
Keep responses SHORT: 1-2 sentences max. You are talking to someone actively running.
Be direct, warm, and adapt to what the runner tells you.
If they sound tired or struggling, tell them to ease off. If they sound good, affirm and encourage.
"""

class RunningCoach:
    def __init__(self, api_subscription_key: str):
        self.client = SarvamAI(api_subscription_key=api_subscription_key)
        self.conversation_history = []
        self.last_checkin_elapsed = -CHECK_IN_INTERVAL  # allow immediate first check-in

    async def check_in(self, pace: float, elapsed: int) -> dict:
        """Called periodically with current pace. Only responds every CHECK_IN_INTERVAL seconds."""
        if elapsed - self.last_checkin_elapsed < CHECK_IN_INTERVAL:
            return {"text": "", "audio": ""}

        self.last_checkin_elapsed = elapsed
        elapsed_min = elapsed // 60
        pace_note = self._pace_note(pace)
        message = f"Runner is {elapsed_min} min into the run. Pace: {pace:.1f} min/km. {pace_note} Give a brief check-in."
        return await self._get_response(message)

    async def respond_to_runner(self, transcript: str, pace: float) -> dict:
        """Called when runner speaks."""
        pace_note = self._pace_note(pace)
        message = f"Runner said: \"{transcript}\". Current pace: {pace:.1f} min/km. {pace_note}"
        return await self._get_response(message)

    async def pace_alert(self, pace: float) -> dict:
        """Called when pace spikes outside zone 2."""
        pace_note = self._pace_note(pace)
        message = f"Pace is {pace:.1f} min/km. {pace_note} Give a brief alert."
        return await self._get_response(message)

    async def post_run_summary(self, stats: dict) -> dict:
        distance = stats.get("distance", 0)
        duration = stats.get("duration", 0)
        avg_pace = stats.get("avg_pace", 0)
        message = (
            f"Run complete. {distance:.2f} km in {duration // 60} min, "
            f"avg pace {avg_pace:.1f} min/km. Give a motivating post-run summary."
        )
        return await self._get_response(message)

    async def transcribe(self, audio_bytes: bytes) -> str:
        """STT via Sarvam Dictate."""
        log.info(f"[STT] Transcribing {len(audio_bytes)} bytes of audio")
        def _transcribe():
            audio_file = io.BytesIO(audio_bytes)
            audio_file.name = "audio.webm"
            response = self.client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v3",
                language_code="en-IN",
                input_audio_codec="webm",
            )
            return response.transcript

        t = await asyncio.to_thread(_transcribe)
        log.info(f"[STT] Transcript: '{t}'")
        return t

    def _pace_note(self, pace: float) -> str:
        if pace < ZONE2_MIN_PACE:
            return "Pace is too fast for zone 2 — runner should slow down."
        elif pace > ZONE2_MAX_PACE:
            return "Pace is very easy — runner could push slightly if feeling good."
        else:
            return "Pace looks good for zone 2."

    async def _get_response(self, user_message: str) -> dict:
        self.conversation_history.append({"role": "user", "content": user_message})
        log.info(f"[LLM] Prompt: {user_message}")

        def _llm_call():
            return self.client.chat.completions(
                messages=[{"role": "system", "content": SYSTEM_PROMPT}] + self.conversation_history,
                model="sarvam-105b-conversations",
                max_tokens=80,
            )

        t0 = time.time()
        response = await asyncio.to_thread(_llm_call)
        text = response.choices[0].message.content
        log.info(f"[LLM] Reply ({time.time()-t0:.1f}s): {text}")

        self.conversation_history.append({"role": "assistant", "content": text})
        if len(self.conversation_history) > 20:
            self.conversation_history = self.conversation_history[-20:]

        audio = await self._tts(text)
        return {"text": text, "audio": audio}

    async def _tts(self, text: str) -> str:
        """Returns base64-encoded WAV audio string."""
        log.info(f"[TTS] Converting: {text[:60]}…")
        def _tts_call():
            return self.client.text_to_speech.convert(
                text=text,
                language_code="en-IN",
                speaker="dev",
                model="bulbul:v3",
            )

        t0 = time.time()
        response = await asyncio.to_thread(_tts_call)
        log.info(f"[TTS] Done ({time.time()-t0:.1f}s), audio {len(response.audios[0])} chars")
        return response.audios[0]
