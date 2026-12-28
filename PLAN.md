# RunCoach — Project Plan

## What We're Building
**An interactive voice running coach** that talks to you while you run.

- Tracks your pace via iPhone GPS (browser Geolocation API)
- Checks in every 2 minutes with coaching cues via voice
- You respond by speaking — the agent listens and adapts
- Conversation acts as zone 2 indicator (can you talk? = zone 2)
- Post-run voice debrief with Strava stats

**Track:** Hit the Gym (02)
**Differentiator:** No other running app has a real-time conversational AI coach. All existing apps (Strava, Garmin, Nike Run Club) are one-way audio cues.

---

## Sarvam Products Used (target 3 for 30 pts)

| Product | Use | Credits Impact |
|---------|-----|----------------|
| **Sarvam 105B** | Coaching intelligence — generates what to say | Medium |
| **Bulbul (TTS)** | Speaks coaching cues to runner via earbuds | Low–Medium |
| **Dictate (STT)** | Listens to runner's voice response | Low–Medium |

Using 3 products = 30 leaderboard points.

---

## Credit Budget: 1,097.75

Estimated usage per run session (~30 min):
- ~8 check-ins × LLM call (~200 tokens each) = ~1,600 tokens
- ~8 TTS calls (~50 chars each) = ~400 chars audio
- ~4 STT calls (runner responses ~5 sec each) = ~20 sec audio
- **Estimated per session: ~15–25 credits**

Total budget allows ~44–73 full run sessions.
Plan: Keep LLM responses short (1–2 sentences max), cache common phrases where possible.

---

## Architecture

```
iPhone Safari
├── Geolocation API        → real-time pace (GPS)
├── MediaRecorder API      → capture runner's voice
└── WebSocket              → talks to backend

FastAPI Backend (Python)
├── /ws  WebSocket handler
├── coach.py               → Sarvam 105B for coaching logic
├── tts.py                 → Sarvam Bulbul for voice output
└── stt.py                 → Sarvam Dictate for voice input

ngrok
└── Exposes localhost to iPhone over HTTPS (required for GPS + mic)
```

---

## User Flow (End to End)

1. Runner opens app on iPhone Safari via ngrok URL
2. Enters: goal (zone 2 / easy run / tempo), target duration
3. Taps **Start Run**
4. GPS begins tracking pace
5. Every 2 minutes → agent checks in via voice:
   - *"Two minutes in. Pace is 6:40. How's your breathing?"*
6. Runner responds via mic → STT transcribes
7. Coach responds based on pace + what they said
8. If pace spikes → immediate intervention: *"You've picked up pace, ease back"*
9. Runner taps **End Run**
10. Post-run voice summary: distance, avg pace, zone 2 compliance, one tip

---

## File Structure

```
RunCoach/
├── main.py               # FastAPI server + WebSocket
├── coach.py              # LLM coaching logic (Sarvam 105B)
├── tts.py                # Text-to-speech (Bulbul)
├── stt.py                # Speech-to-text (Dictate)
├── frontend/
│   └── index.html        # Full app UI (GPS + mic + audio)
├── .env                  # SARVAM_API_KEY (not committed)
├── .gitignore
├── requirements.txt
├── README.md
├── PLAN.md
└── hackathon_details.md
```

---

## 2-Day Build Timeline

### Day 1 — Core Working Loop
- [ ] FastAPI WebSocket server
- [ ] Sarvam 105B coaching logic
- [ ] Bulbul TTS → audio plays in browser
- [ ] Dictate STT → mic captures runner response
- [ ] GPS pace tracking in browser
- [ ] Basic UI: Start, Stop, pace display
- **Goal:** Full loop works — GPS → LLM → voice → mic → LLM → voice

### Day 2 — Polish + Ship
- [ ] Zone 2 logic (pace thresholds + conversation detection)
- [ ] Post-run summary
- [ ] UI polish (runner-friendly: big buttons, dark mode, stays awake)
- [ ] README with setup steps
- [ ] Demo video
- [ ] Deploy or keep ngrok link as live link
- [ ] Submit to leaderboard

---

## Points Strategy

| Category | Target | Points |
|----------|--------|--------|
| Shipped | Submit by Dec 30 | 50 |
| Sarvam products (3) | 105B + Bulbul + Dictate | 30 |
| Build streak (5 days) | Commit daily | 25 + 15 bonus |
| Live link | ngrok or deploy | 10 |
| Demo video | Screen record a run | 10 |
| README | Setup steps | 5 |
| Indian language (Hindi) | Add Hindi coaching mode | 2 |
| Product feedback | Fill form | 10 |
| Social posts (2/day × 5 days) | Post updates on X/LinkedIn | 40 |
| **Total target** | | **~197 pts** |

---

## Hackathon Rules Summary
- Repo must be public with commits every day
- Must use at least 1 Sarvam product (we use 3)
- README + demo video required for full Shipped points
- Tag @SarvamAI @SarvamForDevs with #SarvamYearEndHackathon on posts
- Submit leaderboard update form after each stage (3 hr approval window)

See `hackathon_details.md` for full details.
