# Architecture

## The short version

**A Python process places a real phone call to the assessment line and plays the part of a
patient.** Twilio dials out and connects the answered call to a bidirectional Media Stream —
a WebSocket carrying G.711 μ-law audio. A FastAPI app accepts that socket and bridges it to
an OpenAI Realtime speech-to-speech session whose system prompt is a specific patient with a
specific problem. Audio flows straight through in both directions: Twilio's frames are
already `audio/pcmu` and so is the Realtime session, so nothing is transcoded and the only
latency in the loop is network plus model. Twilio records the call in **dual channel** and
hangs up when the simulated patient calls its `end_call` tool after saying goodbye.

**Afterwards, the recording is the evidence.** The MP3 is the submission artifact; the WAV is
split into its two channels — the agent on one, our caller on the other — and each is
transcribed separately. Because the speakers were never mixed, speaker attribution is a
property of the audio rather than the output of a diarisation model, and overlapping speech
is a measurable fact rather than an inference. That transcript then runs through three
evaluation layers: deterministic rules on the transcript, the scenario's own pass/fail
contract, and an LLM judge whose every quote is verified back against the transcript before
it is accepted. Findings are bug *candidates* until a person confirms them against the audio.

```mermaid
flowchart LR
    CLI["pgai-tester call<br/>--scenario X"] --> RUN[runner]
    RUN --> TW["Twilio Calls API<br/>record: dual"]
    TW -->|"dials"| PG["+1-805-439-8008<br/>Pretty Good AI agent"]
    TW <-->|"Media Stream<br/>G.711 μ-law"| BR[MediaBridge]
    BR <-->|"Realtime WS<br/>G.711 μ-law"| OA["OpenAI Realtime<br/>simulated patient"]
    SC[("scenarios/*.yaml")] --> BR

    TW -.->|"after hangup"| REC["recording.mp3<br/>recording.wav"]
    REC --> SPLIT["split channels<br/>ch1 agent · ch2 patient"]
    SPLIT --> TR[transcribe each channel]
    TR --> MERGE["merge → transcript.json<br/>+ overlap detection"]
    MERGE --> EV["L1 rules · L2 contract · L3 judge"]
    EV --> BUG["BUG_REPORT.md<br/>(candidates → human verified)"]
```

---

## Why this stack

Four options were compared. The full comparison and the reasons for rejecting each is in
[ADR/001-voice-stack.md](ADR/001-voice-stack.md); the summary:

| Option | Verdict |
| --- | --- |
| **A. Realtime speech-to-speech over Twilio Media Streams** | **Chosen.** Lowest latency, fewest moving parts, full control of the caller's policy loop. |
| B. Cascaded STT → LLM → TTS over Twilio | Rejected. Three network hops per turn instead of one; latency compounds and naturalness suffers. Priority #1 in the brief is a coherent voice conversation. |
| C. Pipecat | Rejected. Its value is swappable STT/TTS stages, which a speech-to-speech design does not use. Every stage would be a pass-through. |
| D. LiveKit Agents (native SIP, no Twilio) | Rejected, and it was close. Warm worker pools and concurrency solve problems we do not have — we place one call at a time — and dropping Twilio would cost us provider-side dual-channel recording, which is load-bearing for the whole evaluation pipeline. |

Three decisions carry most of the weight:

**One codec, end to end.** Twilio Media Streams and the Realtime API both speak G.711 μ-law,
so `audio.input.format` and `audio.output.format` are set to `audio/pcmu` and base64 frames
are relayed untouched. No resampling, no conversion, no sample-rate bugs, and nothing in the
hot path but a JSON parse and a socket write.

**Provider-side dual-channel recording.** `recording_channels="dual"` at call creation puts
each party on its own channel. This removes speaker diarisation from the system entirely.
Every claim in the bug report is anchored to which channel the words were on, which is why
"the agent said X at 01:23" is checkable in under a minute rather than arguable.

**Barge-in updates model state, not just the audio buffer.** When the agent starts speaking
over our caller, we send `clear` to Twilio *and* `conversation.item.truncate` to OpenAI with
`audio_end_ms` derived from Twilio's own media clock. Doing only the first is the classic
bug: the model believes it delivered a turn nobody heard, and repeats itself afterwards.

## What is deliberately not here

The brief says it is not looking for production infrastructure or over-engineering, so:
no database (artifacts are directories on disk), no queue (calls run one at a time), no
container orchestration, no dashboard, no auth layer. Calls in flight live in a dict, because
one process places the call and serves its media stream — their lifetimes are identical.

---

## Components

| Module | Responsibility |
| --- | --- |
| [`cli.py`](../src/pgai_tester/cli.py) | Commands, in the order a reviewer needs them |
| [`config.py`](../src/pgai_tester/config.py) | Settings; **the destination allowlist is a source constant, not configuration** |
| [`runner.py`](../src/pgai_tester/runner.py) | Orchestration: start server → verify tunnel → place call → wait → post-process |
| [`server.py`](../src/pgai_tester/server.py) | FastAPI: media WebSocket, Twilio status and recording callbacks |
| [`realtime/bridge.py`](../src/pgai_tester/realtime/bridge.py) | The hot path: audio relay, barge-in, playback accounting, metrics, `end_call` |
| [`realtime/prompt.py`](../src/pgai_tester/realtime/prompt.py) | Renders a scenario into the caller's system prompt |
| [`realtime/session.py`](../src/pgai_tester/realtime/session.py) | Realtime session config and the `end_call` tool |
| [`telephony/guard.py`](../src/pgai_tester/telephony/guard.py) | E.164 normalisation and fail-closed allowlist |
| [`telephony/twilio_client.py`](../src/pgai_tester/telephony/twilio_client.py) | Place, hang up, fetch and download recordings |
| [`recording/wav_tools.py`](../src/pgai_tester/recording/wav_tools.py) | Stdlib channel de-interleave and loudness stats |
| [`transcription/`](../src/pgai_tester/transcription) | Per-channel transcription, merge, overlap detection, rendering |
| [`evaluation/`](../src/pgai_tester/evaluation) | The three layers plus the pipeline that runs them |
| [`reporting.py`](../src/pgai_tester/reporting.py) | `BUG_REPORT.md` and submission readiness |

## Data flow, in detail

### Placing the call

1. `runner.run_call` allocates `call-NNN`, writes a snapshot of the scenario into the artifact
   directory (so the call is reproducible even if the scenario file later changes), and opens
   a JSONL event log.
2. A uvicorn server starts **inside the same process**. `check_tunnel` then does
   `GET {PUBLIC_BASE_URL}/health` and refuses to proceed unless it comes back 200. Failing
   here gives a clear error; failing later gives a call that connects, hears silence, and
   hangs up — much harder to diagnose.
3. `guard.resolve_destination` normalises the destination and asserts it is the allowlisted
   assessment number. This is the only path to `calls.create`.
4. The call is created with inline TwiML — `<Connect><Stream>` pointing at
   `wss://…/media/call-NNN`, with `call_id`, `scenario_id` and `run_id` as `<Parameter>`
   elements — plus `record=true` and `recording_channels="dual"`.

### During the call

The bridge runs three coroutines concurrently:

- **Twilio → OpenAI.** `media` frames become `input_audio_buffer.append`. Each frame's
  `timestamp` advances our playback clock. `mark` acknowledgements pop the mark queue; when it
  empties, our caller's audio has genuinely finished playing on the line, which is the moment
  the agent's response-latency clock starts.
- **OpenAI → Twilio.** `response.output_audio.delta` frames are relayed and a `mark` is sent
  after each. `input_audio_buffer.speech_started` means the agent began talking: if our caller
  was mid-utterance, that is a barge-in and both halves of the interrupt handling fire.
  Transcript events from both sides are recorded as they arrive.
- **Watchdog.** Enforces the duration cap, and if the line is silent for 4 seconds after
  connecting, nudges the caller to open the conversation — long enough not to talk over the
  agent's own greeting.

The call ends when the model calls `end_call` (after saying goodbye out loud — the prompt is
explicit about the ordering), when Twilio reports the call complete, or at the watchdog limit.

### After the call

`fetch_recording` polls until Twilio reports the recording `completed`, then downloads both
`.mp3` (submission) and `.wav` (analysis). `wav_tools.split_channels` de-interleaves the WAV
in pure Python — deliberately, because `ffmpeg` is a setup step that can fail on a reviewer's
machine and `audioop` was removed from the standard library in Python 3.13. `channel_stats`
then measures RMS and silence ratio per channel, which is how the pipeline knows whether both
sides were actually captured before it spends money transcribing.

Each channel is transcribed separately with segment timestamps, then `merge_channels`
interleaves them by time, coalesces same-speaker fragments split on breath pauses, and flags
overlaps beyond 350 ms as genuine simultaneous speech.

### Evaluation

| Layer | What it does | Can it hallucinate? |
| --- | --- | --- |
| 1 — deterministic | Repeated identity questions, dead air, monologues, verbatim repetition, post-interruption restarts, unverified-action confirmations, talk ratio | No |
| 2 — scenario contract | `failure_signals` and `required_information` from the scenario YAML | No |
| 3 — LLM judge | Task success, eight dimensions, a verdict per expected/forbidden behaviour, and bug candidates | Yes — which is why every quote is verified |
| 4 — human | `human_verified` set only after listening to the audio | — |

The judge is given the findings layers 1 and 2 already established and told not to repeat
them, so one defect is not counted three times. Its quotes are string-matched against the
transcript in `_verify_quote`; a quote found nowhere is **kept but flagged** rather than
silently dropped, so a reviewer can see the judge invented it.

## Failure modes and how they surface

| Failure | Where it is caught | What you see |
| --- | --- | --- |
| Tunnel not running | `check_tunnel`, before dialling | Named error naming the port and the fix |
| Wrong caller ID | `doctor` → `owns_caller_id` | "Twilio will reject this caller ID" |
| Media stream never connects | 75s timeout in `runner` | Hangs up, explains WebSocket upgrade forwarding |
| Realtime session rejected | `error` events → `realtime.error` in events.jsonl and console | Full error object, exit before charges accumulate |
| Recording came back mono | `analyse_recording` | Warning in metadata; transcript falls back to the realtime record |
| One channel silent | `channel_stats.is_audible` | "this call is not usable as evidence" |
| Judge unavailable | `evaluate_call` catches it | Layers 1 and 2 still produce a full evaluation |
| Judge fabricates a quote | `_verify_quote` | `quote_verified: false`, excluded under `--verified-only` |

## Cost and safety posture

Calls are capped by both a global `MAX_CALL_SECONDS` and a per-scenario
`max_duration_seconds` (120–240s, enforced by a test), so a stuck call cannot run up a bill.
The post-call pipeline is entirely offline and idempotent, so the evaluator can be improved
and re-run over existing recordings without placing another call — which is what keeps the
budget in [COSTS.md](COSTS.md) small. Every patient identity is fictional and every phone
number in a scenario is in the reserved `555-01xx` range, checked by a test.
