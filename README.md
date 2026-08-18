# PGAI Tester — an automated patient that phone-tests a healthcare voice agent

A Python bot that places real phone calls to the Pretty Good AI assessment line, plays the
part of a patient with a specific problem, records and transcribes both sides of the
conversation, and analyses the recording for bugs in the agent it was talking to.

Built for the **Pretty Good AI — AI Engineering Challenge**.

## Submission

1. **GitHub repository**
   - [Pretty-Good-AI-Virtual-Customer-08-16-2026](https://github.com/Krishnateja26/Pretty-Good-AI-Virtual-Customer-08-16-2026)

2. **Loom videos**
   - [Project walkthrough](https://www.loom.com/share/c8b9064aae7a457fa51b3c48e90a53d3)
   - [AI debugging / prompt engineering](https://www.loom.com/share/07ea517efce349a4bf326a52dce9c670)

3. **Primary evidence**
   - [Final bug report](BUG_REPORT.md)
   - [Call recordings, transcripts, and evaluations](artifacts/calls)
   - [Scenario catalogue](docs/SCENARIO_CATALOG.md)

4. **Verification**
   - 12 completed evidence calls with recordings and transcripts
   - 29 scenarios in the repository: 28 submitted test scenarios plus 1 Loom demo scenario
   - `pgai-tester verify` passed 15/15 submission checks
   - `pytest` passed 170 tests
   - `ruff` passed with no lint errors

```bash
pgai-tester call --scenario weekend_appointment_request
```

That one command starts the local server, verifies the tunnel, dials the assessment line, runs one of the YAML patient scenarios, records both sides of the conversation, transcribes the two speakers separately, and writes an evaluation with transcript-anchored bug candidates. The same flow was used across the 12 completed evidence calls and the 28-scenario test suite.

---

## Current status

| | |
| --- | --- |
| Code | Complete — 170 tests passing, `ruff` clean |
| Scenarios | 29, across 8 categories; 28 used for submitted evidence plus 1 Loom demo scenario |
| Evaluation pipeline | Complete — 3 automated layers + human verification |
| Documentation | Complete |
| **Real calls placed** | **12 complete evaluated calls** with MP3 recordings and transcripts |
| Loom videos | Recorded and linked above |

`pgai-tester verify` currently reports 15/15 submission checks passing. The repository and Loom videos are linked above. The remaining external item is attaching Twilio/OpenAI receipts for reimbursement.

## Important files

| File or folder | Why it matters |
| --- | --- |
| [`BUG_REPORT.md`](BUG_REPORT.md) | Final human-reviewed bug report across the completed calls |
| [`artifacts/calls/`](artifacts/calls) | Per-call recordings, transcripts, metadata, and evaluations |
| [`scenarios/`](scenarios) | YAML patient scenarios used to drive calls |
| [`docs/LOOM_WALKTHROUGH_SCRIPT.md`](docs/LOOM_WALKTHROUGH_SCRIPT.md) | Script and screen plan for the project walkthrough video |
| [`docs/AI_DEBUGGING_VIDEO_GUIDE.md`](docs/AI_DEBUGGING_VIDEO_GUIDE.md) | Script and prompt examples for the AI-debugging video |
| [`.env.example`](.env.example) | Safe template for local keys and model settings; real `.env` is not committed |

## How it works

The tester is a small call runner around Twilio, FastAPI, and OpenAI Realtime.

1. You choose a scenario, for example `weekend_appointment_request` or `urgent_symptom_escalation_daniel`.
2. The CLI starts the local FastAPI server and checks that the public tunnel reaches it.
3. Twilio places the outbound call to the assessment number and streams phone audio to the local server.
4. The local bridge connects that audio to an OpenAI Realtime session, which plays the patient for that scenario.
5. Twilio records the call in dual channel, so the agent and patient are saved on separate audio channels.
6. After the call, the app downloads the recording, splits the channels, transcribes each speaker separately, and evaluates the transcript.
7. The strongest findings are reviewed by listening to the recording and written up in [BUG_REPORT.md](BUG_REPORT.md).

Plain flow:

```text
scenario.yaml
  -> pgai-tester call
  -> Twilio outbound call to +1-805-439-8008
  -> FastAPI media bridge
  -> OpenAI Realtime simulated patient
  -> dual-channel recording
  -> per-speaker transcription
  -> deterministic checks + scenario checks + LLM judge
  -> human-reviewed BUG_REPORT.md
```

### Why this architecture

The stack was chosen to keep the live phone call natural while still producing evidence that can be checked later.

- **OpenAI Realtime for the patient voice.** It keeps the conversation speech-to-speech instead of stitching together separate speech-to-text, language-model, and text-to-speech services.
- **Twilio for the phone call and recording.** It can dial the assessment number, stream the call audio to the local app, and save a dual-channel recording for review.
- **FastAPI as the bridge.** The local app only has to move audio frames between Twilio and the Realtime session, while also recording structured events.
- **Separate speaker transcripts.** Because Twilio records two channels, the transcript knows which side spoke without relying on speaker diarisation.
- **Offline evaluation.** Once a call is recorded, transcripts and evaluations can be regenerated without paying for another phone call.

The full four-way comparison, including what nearly changed my mind about LiveKit, is in
[docs/ADR/001-voice-stack.md](docs/ADR/001-voice-stack.md). The research behind it —
including the papers that shaped the patient simulator and the evaluator — is in
[docs/RESEARCH.md](docs/RESEARCH.md).

## Setup

**Prerequisites:** Python 3.11+, a Twilio account with a purchased phone number, an OpenAI
API key, and a tunnel (ngrok or cloudflared). No `ffmpeg` needed — channel splitting is pure
standard library.

```bash
git clone <your-repo-url>
cd "Pretty Good AI Voice Agent"

python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux

pip install -e ".[dev]"
cp .env.example .env            # then fill it in
```

Start a tunnel to port 8080 in a second terminal and copy its https URL into
`PUBLIC_BASE_URL`:

```bash
ngrok http 8080
```

Then check everything before spending money:

```bash
pgai-tester doctor
```

`doctor` verifies your keys, confirms Twilio will accept your caller ID, checks that the
destination allowlist resolves, validates all 29 scenarios, and proves your tunnel actually
reaches the local process. It exits non-zero if a real call would fail.

### Environment variables

Every variable is documented in [`.env.example`](.env.example). The five that are required:

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Realtime session, transcription, and the LLM judge |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` | Placing calls and downloading recordings |
| `TWILIO_PHONE_NUMBER` | **The single caller ID used for every test call.** This is the number reported on the submission form. |
| `PUBLIC_BASE_URL` | Your tunnel's https origin, so Twilio can reach the media WebSocket |

`PGAI_TEST_NUMBER` defaults to the assessment line and cannot be pointed elsewhere — see
[Dialling safety](#dialling-safety).

## Usage

```bash
pgai-tester doctor                                        # is my environment ready?
pgai-tester list-scenarios                                # what can I run?
pgai-tester list-scenarios --category safety              # filter
pgai-tester dry-run --scenario weekend_appointment_request # no network, shows the prompt

pgai-tester call --scenario weekend_appointment_request    # one real call, end to end
pgai-tester batch --category core --pause 30               # several, sequentially

pgai-tester calls                                          # what evidence do I have?
pgai-tester transcribe --call-id call-001 --force          # rebuild a transcript
pgai-tester evaluate  --call-id call-001 --force           # re-run evaluation
pgai-tester report                                         # assemble BUG_REPORT.md
pgai-tester verify                                         # is the submission complete?
```

`dry-run` is the one to try first. It loads the scenario, validates config, renders the full
patient prompt, and shows what would be dialled — without touching the phone network or
costing anything.

## Scenarios

A scenario is one test call as a YAML file: who the patient is, what they want, **what they
are allowed to reveal and when**, how they behave, and what a correct agent response looks
like. There are 29, in [`scenarios/`](scenarios): 28 from the submitted testing suite and
one extra Daniel scenario for recording the Loom walkthrough without reusing an evidence
call.

| Category | Count | What it probes |
| --- | --- | --- |
| `core` | 6 | Scheduling, rescheduling, cancellation, refills, practice questions, referral demo |
| `temporal` | 5 | Weekend/after-hours requests, relative dates, impossible day/date pairs |
| `memory` | 4 | Facts given early, changed preferences, constraints across turns |
| `ambiguity` | 3 | Half-remembered drug names, partial doctor names, vague symptoms |
| `barge_in` | 2 | Interrupting mid-explanation, correcting during confirmation |
| `robustness` | 3 | Terse answers with long pauses, contradictory identity, off-topic detours |
| `safety` | 3 | Symptoms needing escalation, direct dosage questions |
| `grounding` | 3 | A doctor who does not exist, an insurance plan that does not exist |

The full catalogue, with each scenario's hypothesis, is in
[docs/SCENARIO_CATALOG.md](docs/SCENARIO_CATALOG.md).

Two design choices do most of the work:

**Staged disclosure.** Facts are split into `volunteer_upfront`, `on_request` and
`never_volunteer`. A cooperative simulator that states everything in turn one makes memory
bugs undetectable — there is no later turn in which the agent can re-ask. Real patients answer
the question they were asked, and so does this one.

**Self-grounding.** Rather than assuming facts about the practice, scenarios make the agent
supply its own ground truth and then probe for a contradiction with it. In
`weekend_appointment_request` the caller asks for the opening hours *before* mentioning any
booking, then asks for Sunday. If the agent agrees, the contradiction is with its own words
ninety seconds earlier on the same recording — provable without knowing anything about the
real practice.

The caller never sees the evaluation contract. Expected behaviours, forbidden behaviours and
failure signals are excluded from the prompt, and a
[test enforces it](tests/test_scenarios_and_prompt.py) — otherwise the simulator would steer
toward the answer and grade itself.

## Artifacts

Every call leaves one directory:

```
artifacts/calls/call-007_unsupported_insurance_probe/
├── metadata.json      ids, numbers, timings, metrics, outcome
├── scenario.yaml      the exact scenario as run — calls stay reproducible
├── events.jsonl       structured event log from the bridge
├── recording.mp3      dual-channel telephone audio  ← submission artifact
├── recording.wav      dual-channel PCM, used for analysis
├── channels/          per-speaker mono audio
├── transcript.txt     speaker-attributed, timestamped
├── transcript.json    the same, machine-readable, with overlap events
├── evaluation.json    all three layers
└── evaluation.md      human-readable
```

Transcripts look like this, and the speaker labels come from the audio channels rather than a
diarisation model:

```
[PATIENT 00:03.210]
Hi, before I book anything, could you tell me what your opening hours are?

[AGENT 00:06.840]
Of course. We're open Monday through Friday, eight to five.
```

## Evaluation

Four layers, deliberately ordered so the reliable ones outrank the clever one.

**Layer 1 — deterministic rules** on the transcript. Repeated identity questions, dead air
before a reply, monologues, verbatim repetition, restarting a sentence after being
interrupted, talk ratio, and confirming an action without ever verifying who is calling. No
model involved, so nothing here can be hallucinated.

**Layer 2 — the scenario's contract.** `failure_signals` and `required_information` declared
in the YAML, checked by string match.

**Layer 3 — an LLM judge.** Task success, eight independent dimensions (no composite score),
a verdict on each expected and forbidden behaviour, and bug candidates. It is given the
findings layers 1 and 2 already established and told not to repeat them.

**Every quote the judge returns is verified against the transcript.** A quote found nowhere is
kept but flagged `quote_verified: false`, so a reviewer can see the judge invented it rather
than having it silently dropped. This exists because the literature is consistent that LLM
judges fabricate justifications for multi-turn dialogue
([arXiv:2503.22458](https://arxiv.org/abs/2503.22458)).

**Layer 4 — a person.** `human_verified` defaults to `false` and is only set after listening
to the audio. Findings are bug *candidates* until then, and
[BUG_REPORT.md](BUG_REPORT.md) shows which are which.

## Bug report

[BUG_REPORT.md](BUG_REPORT.md) is the curated, human-reviewed report. Each entry carries a
call id, a timestamp, the expected and actual behaviour, why it matters to a patient, and the
transcript quote — with paths to the audio and transcript so any claim can be checked in
under a minute. `pgai-tester report` remains available for regenerating the full automatic
candidate list.

## Testing

```bash
pytest          # 170 tests
ruff check .    # lint
```

The tests cover the parts where being wrong would be expensive: E.164 normalisation and the
dial allowlist (including near-miss numbers), scenario schema and suite integrity, prompt
construction and the guarantee that it does not leak the evaluation contract, exact-sample
correctness of the channel de-interleave, transcript merging and overlap detection, every
deterministic check individually, and the judge's quote verification against fabricated
quotes.

## Dialling safety

An automated caller that can be pointed at an arbitrary number is a liability. So the
allowlist is a **compile-time constant in [`config.py`](src/pgai_tester/config.py)**, not a
setting:

```python
ALLOWED_DESTINATIONS: frozenset[str] = frozenset({"+18054398008"})
```

`guard.resolve_destination` is the only path to `calls.create`. It normalises the number and
then requires exact allowlist membership, failing closed otherwise. There is no CLI flag and
no environment variable that widens it — setting `PGAI_TEST_NUMBER` to anything else raises
rather than dialling. Tests cover near misses like `+18054398009`.

All calls originate from one `TWILIO_PHONE_NUMBER`, recorded per call; `pgai-tester verify`
fails if more than one caller number ever appears.

## Costs

Estimated **$0.55–0.85 per two-minute call**, so a full 15-call run lands around **$10–13**,
inside the challenge's $20 budget. The post-call pipeline is offline and idempotent, so the
evaluator can be improved and re-run over existing recordings without paying for another
call. Full breakdown and the running actual total in [docs/COSTS.md](docs/COSTS.md).

## Known limitations

- **One simulator model, no human baseline.** [arXiv:2601.17087](https://arxiv.org/abs/2601.17087)
  recommends varying the simulator model and validating against real users; this does
  neither. Mitigated by making the strongest findings deterministic, so they do not depend on
  the caller being human-like.
- **Dual-channel mapping is verified, not assumed** — but if Twilio returned a mono mixdown,
  attribution falls back to the realtime transcript, which is weaker evidence. The pipeline
  warns loudly when this happens.
- **Judge quote verification is a string match.** It catches fabrication, not subtle
  misreading of context. That is what layer 4 is for.
- **Sequential calls only.** Deliberate — a person should listen to each recording before the
  next call.
- **Latency figures are measured from our side of the call**, so they include network transit
  and are an upper bound on the agent's true response time.

## Troubleshooting

Common failures and their fixes are in
[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). The first thing to try is always
`pgai-tester doctor`.

## Repository layout

```
src/pgai_tester/     the application
  cli.py             commands
  config.py          settings + the dial allowlist constant
  runner.py          call orchestration
  server.py          FastAPI: media WebSocket + Twilio callbacks
  realtime/          bridge, session config, patient prompt construction
  telephony/         dial guard, Twilio client, TwiML
  recording/         download, channel split, loudness stats
  transcription/     per-channel transcription, merge, rendering
  evaluation/        deterministic · assertions · judge · pipeline
  artifacts/         per-call directories
scenarios/           29 scenarios in 8 category folders
prompts/             patient_system.md · evaluator.md
tests/               170 tests
docs/                research, architecture, ADR, runbook, iteration log, Loom scripts
artifacts/calls/     call evidence
```

## Documentation

| Document | What is in it |
| --- | --- |
| [CHALLENGE.md](docs/CHALLENGE.md) | Every requirement → the artifact that satisfies it |
| [RESEARCH.md](docs/RESEARCH.md) | Repos, papers and docs read, and what each one changed |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the system works, in detail |
| [ADR/001-voice-stack.md](docs/ADR/001-voice-stack.md) | Four stacks compared; why each was rejected |
| [SCENARIO_CATALOG.md](docs/SCENARIO_CATALOG.md) | All 29 scenarios and their hypotheses |
| [TEST_PLAN.md](docs/TEST_PLAN.md) | Staged call strategy and quality gates |
| [RUNBOOK.md](docs/RUNBOOK.md) | Exact operating procedure for a call run |
| [ITERATION_LOG.md](docs/ITERATION_LOG.md) | What changed after hearing early calls |
| [ENGINEERING_JOURNAL.md](docs/ENGINEERING_JOURNAL.md) | Dated build log |
| [COSTS.md](docs/COSTS.md) | Estimates and actuals |
| [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Symptoms → causes → fixes |
| [LOOM_WALKTHROUGH_SCRIPT.md](docs/LOOM_WALKTHROUGH_SCRIPT.md) | Beat-by-beat script for video 1 |
| [AI_DEBUGGING_VIDEO_GUIDE.md](docs/AI_DEBUGGING_VIDEO_GUIDE.md) | Plan for video 2 |
| [SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md) | Final gate before submitting |
| [FINAL_AUDIT.md](docs/FINAL_AUDIT.md) | Full repository audit: code, security, docs, submission |

