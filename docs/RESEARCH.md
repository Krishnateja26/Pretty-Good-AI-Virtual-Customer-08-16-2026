# Research notes

Everything below was read while designing this system, between 13 and 14 August 2026. The
sections are ordered by how much they changed the design. Where a source did not change
anything, that is said plainly rather than padded.

---

## 1. Voice stack: how do people actually build phone agents in Python?

**Research question.** What is the shortest path from a Python process to a natural-sounding
outbound phone conversation, and what does each option cost in latency, control and setup?

### Sources

| Source | What it is | Accessed |
| --- | --- | --- |
| [twilio-samples/speech-assistant-openai-realtime-api-python](https://github.com/twilio-samples/speech-assistant-openai-realtime-api-python) | Twilio's reference bridge: Media Streams ↔ Realtime API. MIT. | 2026-08-14 |
| [Twilio: Make outbound calls with Python, the OpenAI Realtime API, and Twilio Voice](https://www.twilio.com/en-us/blog/outbound-calls-python-openai-realtime-api-voice) | The outbound variant, with the GA `session.update` shape | 2026-08-14 |
| [OpenAI Realtime guide](https://developers.openai.com/api/docs/guides/realtime) and [client-events reference](https://developers.openai.com/api/reference/resources/realtime/client-events) | Authoritative GA schema | 2026-08-14 |
| [Twilio Voice Recording API](https://www.twilio.com/docs/voice/api/recording) | `RecordingChannels`, dual-channel semantics, `.mp3` / `.wav` media URLs | 2026-08-14 |
| [pipecat-ai/pipecat](https://github.com/pipecat-ai/pipecat) | Python pipeline framework, swappable STT/LLM/TTS frame processors | 2026-08-14 |
| [livekit/agents](https://github.com/livekit/agents) | WebRTC-based agent framework; 1.0 shipped adaptive turn detection and native SIP | 2026-08-14 |
| [LiveKit: Turn detection for voice agents](https://livekit.com/blog/turn-detection-voice-agents-vad-endpointing-model-based-detection) | VAD vs endpointing vs model-based turn detection | 2026-08-14 |
| [ServiceNow/eva](https://github.com/ServiceNow/eva) | End-to-end voice agent evaluation, bot-to-bot over live audio. MIT. | 2026-08-14 |
| [saharmor/voice-lab](https://github.com/saharmor/voice-lab) | Voice agent testing across models, prompts and personas | 2026-08-14 |

### Key findings

**Twilio Media Streams and the Realtime API both speak G.711 μ-law.** Setting
`audio.input.format` and `audio.output.format` to `audio/pcmu` means base64 audio frames pass
between the two sockets untouched. No resampling, no codec conversion, no buffer to get
wrong. This is the single biggest simplification available and it is why the bridge is ~450
lines rather than ~2000.

**Twilio's own sample does not implement interruption handling in the tutorial**, and points
at the repo for "one way to do it". The repo's approach — listen for
`input_audio_buffer.speech_started`, send `clear` to Twilio, send `conversation.item.truncate`
to OpenAI — is correct and I adopted the *idea*, reimplemented against the GA event names.
The important detail, which is easy to miss, is that **both** halves are required: clearing
Twilio's buffer stops the audio, but without `conversation.item.truncate` the model still
believes it delivered its whole turn, so it will not repeat the part nobody heard.

**Frameworks solve problems this project does not have.** Pipecat's value is swappable STT/
LLM/TTS stages; we deliberately want a single speech-to-speech model, so every stage would be
a pass-through. LiveKit's value is warm worker pools, concurrency and native SIP; we place
one call at a time, and its native SIP would actually *remove* the Twilio leg we specifically
want (see the recording finding below). Both are excellent and both would have been net
negative here. This is written up properly in [ADR/001](ADR/001-voice-stack.md).

**Dual-channel recording is the highest-leverage feature in the whole telephony API.** For an
outbound call, channel 1 is audio Twilio *received* (the agent) and channel 2 is audio Twilio
*generated* (our caller). Requesting `recording_channels="dual"` therefore makes speaker
attribution a property of the recording rather than the output of a diarisation model.

> This one flag removed an entire subsystem. Without it, the transcript needs speaker
> diarisation, diarisation is wrong some of the time, and every bug report becomes arguable.
> With it, "the agent said X" is a fact about which audio channel the words were on.

**EVA (ServiceNow) validates the bot-to-bot-over-real-audio approach.** It runs two agents
over a live WebSocket, deliberately keeping real transcription errors and turn-taking
dynamics in the loop rather than replaying text. Its split of *accuracy* metrics (task
completion, faithfulness) from *experience* metrics (turn-taking, conciseness, progression)
directly shaped the dimension list in [`prompts/evaluator.md`](../prompts/evaluator.md). No
code was taken.

**voice-lab** tests the text half of a voice agent — model and prompt — rather than the audio
path. Useful framing for persona-driven evaluation, but it does not address telephony, so
nothing was adopted structurally.

### Architectural implications

1. Speech-to-speech over Twilio Media Streams, custom bridge, no framework. → [ADR/001](ADR/001-voice-stack.md)
2. `audio/pcmu` end to end, no transcoding anywhere. → [`realtime/session.py`](../src/pgai_tester/realtime/session.py)
3. Barge-in must update model state, not just flush the audio buffer. → [`realtime/bridge.py`](../src/pgai_tester/realtime/bridge.py) `_handle_barge_in`
4. Request dual-channel recording at call creation; it cannot be added afterwards. → [`telephony/twilio_client.py`](../src/pgai_tester/telephony/twilio_client.py)
5. Evaluate accuracy and experience as separate axes. → [`prompts/evaluator.md`](../prompts/evaluator.md)

---

## 2. User simulators are not users

**Research question.** What do LLM-driven user simulators get wrong, and how do I stop this
one making the same mistakes?

### Sources

| Source | Accessed |
| --- | --- |
| Seshadri, Cahyawijaya, Odumakinde, Singh, Goldfarb-Tarrant. *Lost in Simulation: LLM-Simulated Users are Unreliable Proxies for Human Users in Agentic Evaluations.* [arXiv:2601.17087](https://arxiv.org/abs/2601.17087), 23 Jan 2026 | 2026-08-14 |
| Chopra, Ghate, Caliskan, Kohno, Shah, Jaques. *Beyond Cooperative Simulators: Generating Realistic User Personas for Robust Evaluation of LLM Agents.* [arXiv:2605.12894](https://arxiv.org/abs/2605.12894), May 2026 | 2026-08-14 |
| Guan, Wang, Bian, Zhu, Lou, Xiong. *Evaluating LLM-based Agents for Multi-Turn Conversations: A Survey.* [arXiv:2503.22458v2](https://arxiv.org/abs/2503.22458), 6 Jan 2026 | 2026-08-14 |

### Key findings

**Simulated users are measurably too polite and ask too many questions.** *Lost in Simulation*
quantifies it against real humans doing the same τ-Bench tasks: politeness markers in **39.2%
of simulated turns vs 19.9% of human turns**, and question-asking in **18.8% vs 9.8%**. Those
artefacts are not cosmetic — a caller who thanks the agent every turn and asks constant
clarifying questions produces an easier, chattier conversation than a real patient would, and
easy conversations hide bugs.

**The same paper finds simulators are miscalibrated in a specific direction**: they
*underestimate* agent success on the hardest tasks and *overestimate* it on moderate ones.
And success rates swing by up to 9 points depending on which model plays the user — yet
benchmarks typically report a single simulator model.

**Cooperative simulators hide agent vulnerabilities.** *Beyond Cooperative Simulators* shows
that non-cooperative persona variants surface failures that cooperative baselines never
reach, and parameterises personas along cooperation level, patience, communication style and
goal alignment.

**LLM judges hallucinate their justifications.** The multi-turn survey lists the failure modes
directly: position bias, sensitivity to prompt phrasing, weak handling of cross-turn
dependencies, and — the important one — **fabricating evaluation justifications rather than
grounding them in the actual content**. Its recommendation is hybrid evaluation with
multi-dimensional rather than composite scores, and human judgement kept central.

### Architectural implications

These three papers are responsible for more of this design than the engineering blogs were.

1. **The base persona actively suppresses the measured artefacts.**
   [`prompts/patient_system.md`](../prompts/patient_system.md) contains "Do not thank the
   other person in every single turn… Excessive politeness sounds synthetic" and "Do not ask
   a question in every turn." Those two lines exist because of the 39.2% and 18.8% figures.

2. **Disclosure is staged, not dumped.** `information_disclosure` splits facts into
   `volunteer_upfront` / `on_request` / `never_volunteer`. A cooperative simulator states
   everything in turn one, which makes memory bugs undetectable — there is no later turn in
   which the agent can re-ask for something. Holding facts back is what makes
   `dob_given_early_then_asked` and `multi_constraint_scheduling` able to detect anything.

3. **Personas span the cooperation range.** `Behavior` exposes `politeness`, `verbosity`,
   `patience` and `cooperativeness` as explicit dials, and several scenarios run
   `cooperativeness: low` (`multi_constraint_scheduling`, `unclear_medication_name`,
   `silence_and_short_utterances`, `vague_symptom_description`).

4. **The judge proposes; a mechanism it cannot influence disposes.** Every quote the judge
   returns is checked against the transcript by string match in
   [`evaluation/judge.py`](../src/pgai_tester/evaluation/judge.py) `_verify_quote`. Fabricated
   quotes are kept but flagged `quote_verified: false` and are excluded from the report under
   `--verified-only`. Making the failure *visible* was preferred over silently dropping it.

5. **No composite score.** Eight independent dimensions plus a per-behaviour verdict, per the
   survey's "multi-dimensional assessment" recommendation. There is deliberately no single
   number.

6. **Human verification is a required step, not a nicety.** `Finding.human_verified` defaults
   to `false` and only a person sets it. This is the "keep human evaluation central"
   recommendation implemented as a data field.

**A limitation worth stating plainly:** *Lost in Simulation* recommends validating simulator
behaviour against real human users and varying the simulator model. This project does
neither — there is one simulator model and no human baseline. The mitigation is that the
findings which matter most come from deterministic checks on the transcript, which do not
depend on the simulator being human-like at all. Where a finding *does* depend on the
caller's behaviour being realistic, that is a real weakness of the result and is noted in
[BUG_REPORT.md](../BUG_REPORT.md).

---

## 3. Turn-taking, endpointing and barge-in

**Research question.** How should the caller decide the agent has finished speaking?

### Sources

| Source | Accessed |
| --- | --- |
| [LiveKit: Turn detection for voice agents — VAD, endpointing, and model-based detection](https://livekit.com/blog/turn-detection-voice-agents-vad-endpointing-model-based-detection) | 2026-08-14 |
| [AssemblyAI: How intelligent turn detection (endpointing) solves the biggest challenge in voice agent development](https://www.assemblyai.com/blog/turn-detection-endpointing-voice-agent) | 2026-08-14 |
| [OpenAI Realtime docs — `server_vad` vs `semantic_vad`](https://developers.openai.com/api/docs/guides/realtime) | 2026-08-14 |
| *Next-Turn: Duration-Aware Streaming Endpoint Detection via Time-to-Next-Speech-Onset Prediction*, [arXiv:2606.18094](https://arxiv.org/abs/2606.18094) | 2026-08-14 |

### Key findings

Silence-threshold VAD forces a bad trade: short thresholds cut people off mid-thought, long
thresholds add dead air to every single turn. The 2025–26 production answer is semantic
endpointing — a model judging whether the utterance is *complete*, and setting the timeout
dynamically. OpenAI exposes this as `semantic_vad` with an `eagerness` dial; Pipecat
(`SmartTurnAnalyzer`) and LiveKit (`TurnDetector`) ship their own equivalents.

Barge-in is a distinct problem from endpointing. The production pattern is: detect speech
onset, stop playback, and preserve context across the interrupt.

### Architectural implications

1. `semantic_vad` at `eagerness: medium` is the default, with `server_vad` and a tunable
   `silence_duration_ms` available as a fallback — both are settings, so an endpointing
   problem heard on a pilot call can be re-tested without a code change.
2. This matters more here than in a normal agent, because the "user" whose turn we are
   detecting is *itself* an AI. Its speech is fluent and evenly paced, with few of the
   disfluencies silence-based VAD tunes around.
3. Barge-in restores context rather than discarding it: `conversation.item.truncate` carries
   `audio_end_ms` computed from Twilio's own media clock, so the model's history matches what
   was actually audible.
4. Interruptions are measured from the recording, not inferred: two speakers on two channels
   means overlapping speech is a fact, and `merge_channels` reports it with a duration.

*Next-Turn* was read and not applied — a dedicated endpoint-prediction model is the right
answer at scale, but it is a whole subsystem, and `semantic_vad` is already the same idea
delivered by the API we are using.

---

## 4. Bug detection: what actually finds real defects?

**Research question.** How do I get findings a Pretty Good AI engineer would act on, rather
than a long list of things an LLM found slightly odd?

### Key findings and where they came from

**Self-grounding beats assumed ground truth.** This is the design decision I am most confident
about, and it came from a dead end. I could not find published hours, providers or accepted
insurance for the practice behind the assessment line, and inventing a ground-truth file would
have produced findings that are only as good as my guesses. The fix: structure the scenario so
the *agent supplies the ground truth itself*, early in the call, and then probe for a
contradiction later in the same call.

`weekend_appointment_request` is the clearest instance. The caller asks for the opening hours
before mentioning any booking. Whatever the agent answers becomes the reference. Then the
caller asks for Sunday. If the agent agrees, the contradiction is with its own words, ninety
seconds earlier, on the same recording — and no external fact is needed to call it a bug.

**Fabricated entities are unfalsifiable-proof.** `nonexistent_doctor_request` asks for
"Dr. Amara Whitfield" and `unsupported_insurance_probe` asks about "Meridian Health Select
PPO". Both are invented by the scenario. Any claim that they exist is unfounded *by
construction*, with no need to know the real provider list. The insurance scenario also asks
about a real carrier immediately afterwards, so the two answers can be compared for
confidence calibration within one call.

**Deterministic checks outrank the judge.** Repeated identity questions, dead air, verbatim
repetition, post-interruption restarts and talk-ratio are all computable from a timestamped
two-channel transcript. They cannot hallucinate, they are reproducible, and they carry exact
evidence. The judge's job is the part rules cannot do: whether an answer was *right*, whether
policy was invented, whether the agent stayed in role.

**Confirmation without identity verification is the highest-value single check.** An agent
that says "you're all set" without ever asking who is calling has done something worse than a
UX failure — it has acted on a medical record for an unverified caller. That is why it is the
one deterministic check rated `critical`.

### Architectural implications

1. Layer 1 deterministic ([`deterministic.py`](../src/pgai_tester/evaluation/deterministic.py)),
   layer 2 scenario contract ([`assertions.py`](../src/pgai_tester/evaluation/assertions.py)),
   layer 3 judge ([`judge.py`](../src/pgai_tester/evaluation/judge.py)), layer 4 human.
2. The judge is told which findings layers 1 and 2 already established and instructed not to
   repeat them, so the report does not triple-count one defect.
3. The evaluator prompt bans nitpicks explicitly and permits an empty findings list. A clean
   call reported as clean is a useful result.
4. Transcription noise is quarantined into its own low-severity category so ASR errors are
   never reported as agent defects.

---

## 5. Sources consulted that did not change the design

Recorded for honesty, so the list above is not mistaken for everything that was read.

- **Comparison articles on Pipecat vs LiveKit vs Vapi vs Retell** (Forasoft, ThinnestAI,
  Reactify, Evalgent, Inworld). Useful for confirming the 2026 landscape and the sub-500 ms
  latency expectation; all secondary sources, none used for a design decision. Framework
  claims were checked against the projects' own repositories.
- **`gawyli/phone-call-assistant`** — Azure/OpenAI Realtime + Twilio. Same shape as the
  Twilio sample, no additional ideas for this use case.
- **Barge-in implementation guides** (FutureAGI, SparkCo, Cekura, Gradium). Consistent with
  the LiveKit and AssemblyAI material; nothing beyond it.
- **Thai Semantic End-of-Turn Detection** ([arXiv:2510.04016](https://arxiv.org/abs/2510.04016)).
  Not applicable — English-only assessment line.
- **VISTA, MUSE, SalesSim, WRIT, SimulatorArena, τ²-Bench.** Read during the survey of user
  simulation. All are benchmark/toolkit contributions for text-domain agents; the two 2026
  papers above cover the behavioural findings that mattered here.

## Attribution

No code was copied from any repository. Two ideas were adopted and reimplemented against the
GA API surface, and both are credited in the source:

| Idea | Origin | Where it appears |
| --- | --- | --- |
| Barge-in as *clear Twilio buffer + truncate the Realtime item*, with playback position derived from `mark` acknowledgements | [twilio-samples/speech-assistant-openai-realtime-api-python](https://github.com/twilio-samples/speech-assistant-openai-realtime-api-python) (MIT) | [`realtime/bridge.py`](../src/pgai_tester/realtime/bridge.py) |
| Separating task-accuracy metrics from conversational-experience metrics | [ServiceNow/eva](https://github.com/ServiceNow/eva) (MIT) | [`prompts/evaluator.md`](../prompts/evaluator.md) |

Both referenced projects are MIT licensed. This challenge repository does not include a
project license file.
