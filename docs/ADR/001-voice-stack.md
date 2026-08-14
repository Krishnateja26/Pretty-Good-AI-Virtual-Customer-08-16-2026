# ADR 001 — Voice stack for the patient simulator

**Status:** Accepted · **Date:** 2026-08-14 · **Decision owner:** Krishna Teja

## Context

The challenge requires a Python bot that places real phone calls to one number, holds
natural multi-turn conversations as a patient, records and transcribes both sides, and finds
bugs in the agent it is talking to.

The brief ranks its evaluation criteria, and the first is decisive:

> As priority #1 is that your bot holds a coherent voice conversation with our agent.
> Submissions that don't clear this bar are rejected without further review.

So the stack is chosen for conversational quality first. Everything else — code elegance,
framework sophistication, evaluation depth — is worthless if the call sounds wrong.

Secondary constraints: it must be finishable in roughly six hours; a reviewer must be able to
run it after cloning; total spend should stay under $20; and it has to produce audio evidence
good enough that a bug report built on it is not arguable.

## Options considered

### A. Realtime speech-to-speech over Twilio Media Streams *(chosen)*

Twilio dials out, `<Connect><Stream>` opens a bidirectional WebSocket, a FastAPI app bridges
it to an OpenAI Realtime session. Both legs are G.711 μ-law, so audio passes through
untouched.

### B. Cascaded STT → LLM → TTS over Twilio Media Streams

Same telephony, but the caller is assembled from three services: streaming speech-to-text,
a text LLM, and streaming text-to-speech.

### C. Pipecat

A Python framework of swappable frame processors, with a Twilio transport and support for
both cascaded and speech-to-speech configurations.

### D. LiveKit Agents with native SIP

LiveKit 1.0 ships adaptive turn detection, first-party Realtime API support, and native SIP
and phone numbers — so the Twilio leg disappears entirely.

## Comparison

Weighted by what this project actually needs. **Bold** marks the decisive rows.

| Criterion | A — Realtime + Twilio | B — Cascaded | C — Pipecat | D — LiveKit |
| --- | --- | --- | --- | --- |
| **Conversational latency** | **Best — one model hop** | Worst — three services serialised per turn | Good | Good |
| **Naturalness / prosody** | **Best — prosody survives; no text bottleneck** | Weakest — emotion and timing are lost at the text boundary | Good in S2S mode | Good in S2S mode |
| Barge-in support | Manual, ~40 lines, fully visible | Manual, harder — must cancel three stages | Built in | Built in |
| Turn-taking / endpointing | `semantic_vad` via API | Depends on STT endpointing | `SmartTurnAnalyzer` | `TurnDetector` |
| **Recording of the real telephone audio** | **Twilio dual-channel — separate channel per party** | Same | Same via Twilio transport | Would need app-side capture or a LiveKit egress |
| **Controllability of caller policy** | **Total — it is our loop** | Total | Via framework abstractions | Via framework abstractions |
| Implementation complexity | Moderate — one bridge module | High — three integrations | Low to write, high to understand | Low to write, high to understand |
| Debuggability under time pressure | **Every byte is in our code** | Many boundaries to inspect | Framework internals | Framework + WebRTC internals |
| Dependency risk | Two SDKs | Four or more services | Framework churn | Framework churn |
| Reviewer setup | Tunnel + `.env` | Tunnel + more keys | Tunnel + framework | LiveKit account/deployment |
| Cost per 2-min call | Low | Higher — three metered services | Low | Low |
| Concurrency at scale | Poor | Poor | Good | **Best** |

## Decision

**Option A.**

### Why not B (cascaded)

Latency is additive and every hop is a place for the conversation to sound wrong. More
importantly, routing speech through text destroys the prosodic information that makes a phone
call sound like a person — hesitation, emphasis, the rising tone of an unfinished sentence.
Given that priority #1 is conversational coherence, spending the latency budget on a text
round-trip is the wrong trade.

There is one place cascading *is* right, and this project uses it: **post-call**. The
evaluation pipeline is deliberately a cascade — download, split, transcribe, merge, judge —
because offline there is no latency budget to protect and staged processing is easier to
verify. The realtime path and the analysis path have opposite requirements, and the design
reflects that rather than picking one philosophy for both.

### Why not C (Pipecat)

Pipecat is a good framework and its value is real: swap Deepgram for AssemblyAI, swap
Cartesia for ElevenLabs, without touching your pipeline. But that value is in the *stages*,
and a speech-to-speech design has no stages to swap. Adopting it would mean a pipeline whose
processors are mostly pass-throughs, plus framework internals to learn, in exchange for
barge-in handling that is about forty lines to write directly. For a six-hour build where
audio bugs must be debugged fast, indirection is a cost, not a feature.

### Why not D (LiveKit) — the closest call

LiveKit is the strongest option on paper. Native SIP removes the Twilio bridge; warm workers
remove cold-start latency; the turn-detection model is purpose-built. Two things decided
against it:

1. **We do not have the problems it solves.** Warm pools and concurrency matter when calls
   arrive in parallel. This harness places one call at a time, on purpose, so a person can
   listen to each recording before the next. The cold-start difference is invisible on an
   outbound call that spends several seconds ringing.

2. **Dropping Twilio would cost dual-channel recording, and that is load-bearing.** Twilio's
   `recording_channels="dual"` puts each party on its own channel. That single flag deletes
   speaker diarisation from the system: attribution becomes a property of the audio rather
   than a model's guess. Everything downstream depends on it — the transcript, the overlap
   detection that makes barge-in measurable, and the credibility of every quote in the bug
   report. Reproducing it on LiveKit means app-side capture or an egress pipeline, which is
   more work than the Twilio bridge it was meant to remove.

Put plainly: LiveKit would have been the better choice for a production service and the worse
one for this assessment.

## Consequences

**Accepted:**

- The bridge is ours to maintain, including barge-in, playback accounting and reconnect
  behaviour. Mitigated by keeping it in one well-commented module.
- No horizontal scaling. Acceptable — a sequential run is what we want.
- Coupled to two vendors. Mitigated by keeping model names and voice as settings, so a model
  swap is an env change.

**Gained:**

- Lowest achievable latency for the caller's turns.
- Complete visibility: every audio frame, every event, in our own code and in `events.jsonl`.
- Dual-channel evidence, which is what makes the bug report checkable rather than arguable.
- A small dependency surface a reviewer can read in one sitting.

## Follow-up decisions

| Decision | Choice | Reason |
| --- | --- | --- |
| Endpointing | `semantic_vad`, `eagerness: medium` | The "user" here is an AI with fluent, evenly-paced speech — exactly what silence-threshold VAD handles worst. Both mode and threshold are settings so pilots can retune without a code change. |
| Audio format | `audio/pcmu` on both legs | Removes all transcoding |
| Ending the call | `end_call` function tool | Produces natural goodbyes instead of watchdog cutoffs; also caps cost |
| Recording format | MP3 for submission, WAV for analysis | MP3 is what the brief accepts; WAV is what `wave` can split |
| Channel splitting | Pure stdlib byte de-interleave | `ffmpeg` is a setup step that can fail; `audioop` was removed in Python 3.13 |
| Transcription | Post-call, per channel, with a timestamped fallback model | Realtime transcripts are truncated by barge-in and are not defensible as evidence |
| Evaluation | Three layers, judge quotes verified | LLM judges fabricate justifications ([arXiv:2503.22458](https://arxiv.org/abs/2503.22458)) |
| Destination safety | Compile-time allowlist, fail closed | A typo in `.env` must not be able to dial a stranger |
