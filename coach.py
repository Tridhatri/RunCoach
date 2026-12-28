import asyncio
import io
import logging
import time
from sarvamai import SarvamAI

log = logging.getLogger("runcoach")

# Avatar → (name, en-IN speaker, personality addition to system prompt)
AVATAR_CONFIG = {
    "maya": (
        "Maya",
        "neha",
        "Your name is Maya. You are warm, encouraging, and celebratory. You cheer every small win.",
    ),
    "priya": (
        "Priya",
        "ishita",
        "Your name is Priya. You are direct, no-nonsense, and push the runner to be their best. You don't sugarcoat.",
    ),
    "zara": (
        "Zara",
        "roopa",
        "Your name is Zara. You are calm, mindful, and focused on the runner's feel over numbers. You use breathing cues.",
    ),
}

# Language → (tts_speaker, tts_model, display_name)
LANGUAGE_CONFIG = {
    "en-IN": ("neha",                    "bulbul:v3",       "English"),
    "hi-IN": ("ritu_hi_conversation",    "bulbul:v4-flash", "Hindi"),
    "ta-IN": ("kavitha",                 "bulbul:v3",       "Tamil"),
    "te-IN": ("kavitha_te_conversation", "bulbul:v4-flash", "Telugu"),
    "kn-IN": ("chaitra_kn_conversation", "bulbul:v4-flash", "Kannada"),
    "ml-IN": ("roopa",                   "bulbul:v3",       "Malayalam"),
    "bn-IN": ("roopa_bn_conversational", "bulbul:v4-flash", "Bengali"),
    "mr-IN": ("ishita_mr_conversational","bulbul:v4-flash", "Marathi"),
    "gu-IN": ("pooja_gu_conversational", "bulbul:v4-flash", "Gujarati"),
    "pa-IN": ("harpreet_pa_narration",   "bulbul:v4-flash", "Punjabi"),
    "od-IN": ("roopa",                   "bulbul:v3",       "Odia"),
}

ZONE2_MIN_PACE = 6.0   # min/km — faster than this = too fast for zone 2
ZONE2_MAX_PACE = 7.5   # min/km — slower than this = too easy

CHECK_IN_INTERVAL = 120  # seconds

SYSTEM_PROMPT_TEMPLATE = """You are an encouraging running coach specializing in zone 2 training.
Zone 2 is an easy, conversational pace — the runner should be able to speak in full sentences without gasping.
STRICT RULE: Maximum 2 sentences. Never more. You are talking to someone actively running.
Be direct, warm, and adapt to what the runner tells you.
You will receive pace data AND breathlessness analysis from their voice. Use BOTH to assess zone 2.
If they sound breathless (short words, long pauses, slow speech), tell them to ease off even if pace looks OK.
If they're speaking in full sentences smoothly, affirm they're in zone 2.
IMPORTANT: Respond ONLY in {language_name}. Do not use any other language.
"""


def analyze_breathlessness(words: list, recording_duration_s: float) -> dict:
    """
    Analyze word-level timestamps to compute breathlessness metrics.
    Returns a dict with score (0–10), zone, and human-readable summary.
    0 = not breathless (zone 2), 10 = very breathless (anaerobic).
    """
    # Filter words that have valid timestamps
    timed = [w for w in words if w.start is not None and w.end is not None]

    if not timed:
        return {
            "score": 5,
            "zone": "unknown",
            "summary": "No timing data available.",
            "wpm": 0,
            "avg_pause_s": 0,
            "silence_ratio": 0,
        }

    word_count = len(timed)
    speech_start = timed[0].start
    speech_end = timed[-1].end
    total_speech_span = speech_end - speech_start  # seconds from first to last word

    # Words per minute within the speech window
    wpm = (word_count / total_speech_span) * 60 if total_speech_span > 0 else 0

    # Inter-word pauses
    pauses = []
    for i in range(1, len(timed)):
        gap = timed[i].start - timed[i - 1].end
        if gap > 0:
            pauses.append(gap)
    avg_pause = sum(pauses) / len(pauses) if pauses else 0
    max_pause = max(pauses) if pauses else 0

    # Silence ratio: how much of the total recording was silent
    total_spoken_time = sum(w.end - w.start for w in timed)
    silence_ratio = 1.0 - (total_spoken_time / recording_duration_s) if recording_duration_s > 0 else 0

    # Score 0–10 (higher = more breathless)
    score = 0

    # WPM contribution (normal conversational: ~130 wpm, breathless: <80)
    if wpm < 60:    score += 4
    elif wpm < 90:  score += 3
    elif wpm < 110: score += 2
    elif wpm < 130: score += 1

    # Avg pause contribution (normal: <0.3s between words)
    if avg_pause > 1.5:   score += 3
    elif avg_pause > 0.8: score += 2
    elif avg_pause > 0.4: score += 1

    # Silence ratio contribution
    if silence_ratio > 0.75:   score += 3
    elif silence_ratio > 0.55: score += 2
    elif silence_ratio > 0.35: score += 1

    score = min(10, score)

    if score <= 2:
        zone = "zone2"
        label = "breathing easily"
    elif score <= 5:
        zone = "borderline"
        label = "slightly breathless"
    elif score <= 7:
        zone = "above_zone2"
        label = "noticeably breathless"
    else:
        zone = "anaerobic"
        label = "very breathless"

    summary = (
        f"Speech analysis: {word_count} words at {wpm:.0f} wpm, "
        f"avg {avg_pause:.2f}s pause between words, "
        f"{silence_ratio*100:.0f}% silence in recording. "
        f"Breathlessness score: {score}/10 ({label})."
    )

    log.info(f"[BREATH] {summary}")

    return {
        "score": score,
        "zone": zone,
        "label": label,
        "summary": summary,
        "wpm": round(wpm),
        "avg_pause_s": round(avg_pause, 2),
        "silence_ratio": round(silence_ratio, 2),
        "word_count": word_count,
    }


class RunningCoach:
    def __init__(self, api_subscription_key: str, language_code: str = "en-IN", avatar: str = "maya"):
        self.client = SarvamAI(api_subscription_key=api_subscription_key)
        self.conversation_history = []
        self.last_checkin_elapsed = -CHECK_IN_INTERVAL
        self.last_breath = None
        self.avatar = avatar
        self.set_language(language_code)

    def set_language(self, language_code: str):
        self.language_code = language_code
        cfg = LANGUAGE_CONFIG.get(language_code, LANGUAGE_CONFIG["en-IN"])
        self.tts_model = cfg[1]
        self.language_name = cfg[2]

        # For English, speaker is determined by avatar; for other languages, use regional speaker
        if language_code == "en-IN":
            avatar_cfg = AVATAR_CONFIG.get(self.avatar, AVATAR_CONFIG["maya"])
            self.tts_speaker = avatar_cfg[1]
        else:
            self.tts_speaker = cfg[0]

        avatar_cfg = AVATAR_CONFIG.get(self.avatar, AVATAR_CONFIG["maya"])
        self.system_prompt = SYSTEM_PROMPT_TEMPLATE.format(language_name=self.language_name)
        self.system_prompt = avatar_cfg[2] + "\n" + self.system_prompt
        log.info(f"[LANG] {self.language_name} ({language_code}), avatar={self.avatar}, speaker={self.tts_speaker}, model={self.tts_model}")

    async def check_in(self, pace: float, elapsed: int) -> dict:
        if elapsed - self.last_checkin_elapsed < CHECK_IN_INTERVAL:
            return {"text": "", "audio": "", "breath": None}

        self.last_checkin_elapsed = elapsed
        elapsed_min = elapsed // 60
        pace_note = self._pace_note(pace)

        breath_context = ""
        if self.last_breath:
            breath_context = f" Last voice check: {self.last_breath['summary']}"

        message = (
            f"Runner is {elapsed_min} min into the run. Pace: {pace:.1f} min/km. "
            f"{pace_note}{breath_context} Give a brief check-in and ask them to say something so you can gauge breathing."
        )
        result = await self._get_response(message)
        return result

    async def respond_to_runner(self, transcript: str, pace: float, breath: dict) -> dict:
        pace_note = self._pace_note(pace)
        self.last_breath = breath

        message = (
            f"Runner said: \"{transcript}\". "
            f"Pace: {pace:.1f} min/km. {pace_note} "
            f"{breath['summary']} "
            f"Based on BOTH pace and breathing, assess if they're in zone 2 and respond accordingly."
        )
        return await self._get_response(message)

    async def pace_alert(self, pace: float) -> dict:
        pace_note = self._pace_note(pace)
        message = f"Pace is {pace:.1f} min/km. {pace_note} Give a brief alert."
        return await self._get_response(message)

    async def post_run_summary(self, stats: dict) -> dict:
        distance = stats.get("distance", 0)
        duration = stats.get("duration", 0)
        avg_pace = stats.get("avg_pace", 0)
        breath_checks = stats.get("breath_checks", [])

        zone2_checks = sum(1 for b in breath_checks if b.get("zone") == "zone2")
        compliance = int(zone2_checks / len(breath_checks) * 100) if breath_checks else None
        compliance_str = f" Zone 2 compliance from voice analysis: {compliance}%." if compliance is not None else ""

        message = (
            f"Run complete. {distance:.2f} km in {duration // 60} min, "
            f"avg pace {avg_pace:.1f} min/km.{compliance_str} Give a motivating post-run summary."
        )
        return await self._get_response(message)

    async def transcribe_and_analyze(self, audio_bytes: bytes, recording_duration_s: float) -> tuple[str, dict]:
        """STT with word timestamps → transcript + breathlessness analysis."""
        log.info(f"[STT] Transcribing {len(audio_bytes)} bytes ({recording_duration_s:.1f}s recording)")

        def _transcribe():
            audio_file = io.BytesIO(audio_bytes)
            audio_file.name = "audio.webm"
            return self.client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4",
                language_code=self.language_code,
                input_audio_codec="webm",
                with_timestamps=True,
                timestamp_granularity="word",
            )

        response = await asyncio.to_thread(_transcribe)
        transcript = response.transcript
        log.info(f"[STT] Transcript: '{transcript}'")

        words = response.words or []
        breath = analyze_breathlessness(words, recording_duration_s)

        return transcript, breath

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
                messages=[{"role": "system", "content": self.system_prompt}] + self.conversation_history,
                model="sarvam-105b-conversations",
                max_tokens=60,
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
        log.info(f"[TTS] Converting: {text[:60]}…")

        def _tts_call():
            return self.client.text_to_speech.convert(
                text=text,
                language_code=self.language_code,
                speaker=self.tts_speaker,
                model=self.tts_model,
                pace=1.3,
            )

        t0 = time.time()
        response = await asyncio.to_thread(_tts_call)
        log.info(f"[TTS] Done ({time.time()-t0:.1f}s), audio {len(response.audios[0])} chars")
        return response.audios[0]
