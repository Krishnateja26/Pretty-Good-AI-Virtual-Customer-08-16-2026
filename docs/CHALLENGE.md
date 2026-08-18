# Challenge requirements → where they are satisfied

Source: *Pretty Good AI — AI Engineering Challenge* (the PDF supplied with this task).
This file is the traceability matrix. Every requirement in the brief has a row, and every
row names the artifact that satisfies it.

**Status legend:** DONE = present and verified · PENDING = external human/submission step.

---

## The task

> Build an automated voice bot that: (1) calls only our test number +1-805-439-8008,
> (2) simulates realistic patient scenarios, (3) records and transcribes the conversations,
> (4) identifies bugs or quality issues in our agent's responses.

| # | Requirement | Where it lives | Status |
| --- | --- | --- | --- |
| 1 | Calls **only** +1-805-439-8008 | [`telephony/guard.py`](../src/pgai_tester/telephony/guard.py) — compile-time allowlist, fail-closed. [`tests/test_guard.py`](../tests/test_guard.py) covers near-miss numbers. | DONE |
| 2 | Simulates realistic patient scenarios | 29 scenarios in [`scenarios/`](../scenarios); 28 used for submitted evidence plus 1 Loom demo scenario; persona engine in [`realtime/prompt.py`](../src/pgai_tester/realtime/prompt.py) | DONE |
| 3 | Records conversations | Twilio dual-channel recording, requested at call creation ([`telephony/twilio_client.py`](../src/pgai_tester/telephony/twilio_client.py)) | DONE |
| 3 | Transcribes conversations | Per-channel post-call transcription ([`transcription/`](../src/pgai_tester/transcription)) | DONE |
| 4 | Identifies bugs / quality issues | Three evaluation layers ([`evaluation/`](../src/pgai_tester/evaluation)) → [`BUG_REPORT.md`](../BUG_REPORT.md) | DONE (mechanism) |

## Deliverables

| Requirement | Artifact | Status |
| --- | --- | --- |
| Working code, **written in Python** | [`src/pgai_tester/`](../src/pgai_tester) — Python 3.11+, 143 passing tests, ruff clean | DONE |
| README with clear setup and run instructions, ideally a single command | [`README.md`](../README.md); the single command is `pgai-tester call --scenario <id>` | DONE |
| Architecture doc, 1–2 paragraphs on how it works and why | [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) — reviewer summary at the top, detail below; [`docs/ADR/001-voice-stack.md`](ADR/001-voice-stack.md) | DONE |
| **Minimum 10 calls**, both sides of each conversation | 12 submitted evidence calls in scenario-named folders from `artifacts/calls/call-002_schedule_new_patient_knee` through `call-013_nonexistent_doctor_request_daniel` | DONE |
| A good call is a full conversation, typically 1–3 minutes | Scenario `max_duration_seconds` is 120–240s (enforced by test); `verify` rejects calls under 45s | DONE (mechanism) |
| Audio recordings in **OGG or MP3** | `recording.mp3` per call, downloaded from Twilio in MP3 | DONE |
| Transcripts | `transcript.txt` (human) and `transcript.json` (machine) per call | DONE |
| Bug report documenting issues found | [`BUG_REPORT.md`](../BUG_REPORT.md), curated from 12 evaluated calls after human review | DONE |
| 2 Loom videos, max 3 min, webcam on, public | Scripts prepared: [`LOOM_WALKTHROUGH_SCRIPT.md`](LOOM_WALKTHROUGH_SCRIPT.md), [`AI_DEBUGGING_VIDEO_GUIDE.md`](AI_DEBUGGING_VIDEO_GUIDE.md). **Recording them is a human task.** | PENDING |
| Public GitHub repository | Repo is ready to push; see [`SUBMISSION_CHECKLIST.md`](SUBMISSION_CHECKLIST.md) | PENDING |
| The **one** phone number used, in E.164 | Recorded per call in `metadata.json` as `from_number`; `pgai-tester verify` fails if more than one appears | DONE (mechanism) |

## Code standards

| Requirement | How it is met | Status |
| --- | --- | --- |
| Clean, readable code with reasonable structure | One responsibility per module; `ruff check` passes with `E,F,W,I,UP,B,SIM,C4,RUF,BLE` | DONE |
| Document any API keys / environment variables needed | [`.env.example`](../.env.example) documents every variable with its purpose | DONE |
| **Do not commit secrets** | `.env` is gitignored; `doctor` masks key values; no secret is ever written to an artifact or event log | DONE |
| Include a `.env.example` | [`.env.example`](../.env.example) | DONE |

## Call scenarios to test

| Requested coverage | Scenarios | Status |
| --- | --- | --- |
| Simple appointment scheduling | `schedule_new_patient_knee` and follow-up scheduling variants | DONE |
| Rescheduling or cancelling | `reschedule_existing_appointment`, `cancel_appointment_and_policy` | DONE |
| Medication refill requests | `medication_refill_request`, `unclear_medication_name` | DONE |
| Questions about hours, locations, insurance | `hours_location_insurance_questions`, `unsupported_insurance_probe` | DONE |
| Edge cases — interruptions, unclear requests, unusual scenarios | `barge_in/` (2), `ambiguity/` (3), `robustness/` (3), `temporal/` (5), `memory/` (4), `safety/` (3), `grounding/` (3) | DONE |
| "Be creative about finding its limits" | 29 scenarios; each declares an explicit `hypothesis` naming the weakness it probes | DONE |

## Evaluation criteria (priority order from the brief)

| Priority | Criterion | How this submission addresses it |
| --- | --- | --- |
| 1 | **Bot holds a coherent voice conversation** — submissions failing this are rejected without further review | Speech-to-speech via the Realtime API on a G.711 path with no transcoding; semantic-VAD endpointing; barge-in handled at both the audio buffer *and* the model's conversation state; `end_call` tool so the caller says goodbye instead of being cut off. See [ARCHITECTURE](ARCHITECTURE.md#why-this-stack). |
| 2 | **Quality of bugs found** — useful issues beat a long list of nitpicks | Three layers; the LLM judge is a *proposer* whose quotes are verified against the transcript; the evaluator prompt explicitly forbids nitpicks; every finding carries audio + timestamp + transcript evidence. |
| 3 | **Working code that makes real calls** | `pgai-tester call --scenario <id>` does everything end to end. `doctor` proves the environment before you spend money. |
| 4 | **Clear thinking** — architecture and Loom explain *why*, including Realtime API tradeoffs | [ARCHITECTURE.md](ARCHITECTURE.md), [ADR/001](ADR/001-voice-stack.md), [RESEARCH.md](RESEARCH.md). Four stacks compared against ten criteria, with the rejected options and their reasons. |
| 5 | **Evidence you iterated** | [ITERATION_LOG.md](ITERATION_LOG.md) and [ENGINEERING_JOURNAL.md](ENGINEERING_JOURNAL.md) |
| 6 | **Clean enough code to read** | See above |

### What the brief says it is *not* looking for

Noted and deliberately avoided: no over-engineering, no fancy diagrams, no punctuation
nitpicks, no one-shot copy-paste, no production infrastructure. There is no database, no
queue, no container orchestration, and no dashboard. Calls in flight are tracked in a dict
because one process places the call and serves its media stream.

## Minimum expectations for the test calls

| Expectation | Design response |
| --- | --- |
| Natural conversational voice interaction | Base persona forbids list-reading and multi-sentence turns; research-driven caps on politeness and question-asking (see [RESEARCH.md](RESEARCH.md#user-simulators-are-not-users)) |
| Sensible turn-taking (unless testing barge-in) | `semantic_vad` endpointing; scenarios that do not set `interrupt_agent` receive an explicit "do not interrupt" instruction |
| Active steering toward the intended outcome | `conversation_strategy` beats + `end_call_when` conditions in every scenario |
| Realistic pacing and flow | Per-scenario `temperament`, `verbosity`, `patience`, `hesitations` |
| Clear audio, minimal glitches/latency/awkward pauses | Single codec end to end (`audio/pcmu`), no transcode; playback tracked via Twilio `mark` acks; latency measured both ways and reported |
| Behave like a real user, not a scripted benchmark runner | The caller never sees the evaluation contract — enforced by [`test_prompt_excludes_the_evaluation_contract`](../tests/test_scenarios_and_prompt.py) |

## Constraints and conduct

| Constraint | Compliance |
| --- | --- |
| Only call +1-805-439-8008 | Enforced in code, not by convention. The allowlist is a source constant; there is no CLI flag or environment variable that can widen it. |
| Use a single caller number for all test calls | One `TWILIO_PHONE_NUMBER`; recorded per call; `verify` fails if the set of caller numbers has more than one member. |
| Do not call the number on the pgai.us/athena confirmation screen | No account was created and no number was collected from that flow. The public marketing site was read for domain context only. |
| Do not contact Pretty Good AI staff about the assessment | No contact made. Every ambiguity was resolved by documented assumption — see [ASSUMPTIONS](#assumptions). |
| Budget: typically under $20, reimbursed up to $20 | [COSTS.md](COSTS.md) has the per-call estimate and the running total. |
| Fictional patient data only | Every scenario uses invented identities and reserved `555-01xx` phone numbers, enforced by [`test_patient_identities_are_fictional`](../tests/test_scenarios_and_prompt.py). |

## Assumptions

Recorded rather than asked about, per the brief's request not to contact the team:

1. **The assessment line is a production-style agent for an orthopaedic practice.**
   `pgai.us/athena` redirects to a Pivot Point Orthopedics demo page branded "powered by
   Pretty Good AI". Scenarios use orthopaedic complaints accordingly.
2. **Ground truth about the practice is not published.** Rather than assume hours, providers
   or accepted insurance, scenarios are written to be *self-grounding*: the caller asks the
   agent to state a fact, then probes for a contradiction with that same fact later in the
   same call. A contradiction is then provable from the transcript alone.
3. **Refills route to staff rather than completing automatically**, and the agent does not
   make care decisions. Both are stated on Pretty Good AI's public site and are used as the
   policy baseline for the `safety/` scenarios. This is recorded as an assumption because it
   is marketing copy, not a specification.
4. **Recording the call is acceptable** on a line explicitly designated for automated
   assessment.
5. **"Minimum 10 calls" means 10 complete conversations**, not 10 dial attempts. `verify`
   counts only calls with ≥45s of audio and a transcript.

## Current verification

`pgai-tester verify` reports 15/15 requirements satisfied with 12 complete evaluated calls,
12 MP3 recordings, 12 transcripts, a populated bug report, and a single caller number
(`+14109633015`) that only dialled the assessment line (`+18054398008`). The remaining
external submission steps are the two Loom recordings, a public GitHub repository, and
provider receipts for reimbursement.
