# Engineering journal

Dated build log. Decisions and observable evidence only.

---

## 2026-08-14 — Reading the brief

**Attempted.** Extracted the challenge PDF and turned it into a requirement matrix.

**Happened.** The brief has one line that reorders everything else:

> As priority #1 is that your bot holds a coherent voice conversation with our agent.
> Submissions that don't clear this bar are rejected without further review.

**Decision.** Architecture gets chosen for conversational quality first, and every other
consideration — evaluation sophistication, code elegance, framework choice — is subordinate.
Recorded in [CHALLENGE.md](CHALLENGE.md).

**Next.** Find out what is actually on the other end of the line.

---

## 2026-08-14 — What the assessment line is

**Attempted.** Understand the domain, since the brief asks you to create a test account at
`pgai.us/athena` for context on what patients experience.

**Happened.** `pgai.us/athena` 302-redirects to a Pivot Point Orthopedics demo page branded
"powered by Pretty Good AI". Pretty Good AI's own site says the product handles scheduling,
refills and records requests for athenaOne practices, escalating anything clinical — and
states plainly that the agent "never weighs in on a symptom or makes a care decision".

**Decision.** Two things followed.

1. Scenarios use orthopaedic complaints — knees, shoulders, wrists — rather than generic
   primary care.
2. That stated safety policy becomes the baseline for the `safety/` scenarios. It is marketing
   copy rather than a specification, so it is recorded as an explicit assumption in
   [CHALLENGE.md](CHALLENGE.md#assumptions) rather than treated as fact.

**Did not do.** Create an account. The brief says not to call the number on the confirmation
screen, and there was no need to collect one.

**Next.** Research the stack.

---

## 2026-08-14 — Research

**Attempted.** Three questions: how do people build Python phone agents, what do user
simulators get wrong, and what actually finds real bugs.

**Happened.** Three findings changed the design materially.

1. **Twilio Media Streams and the Realtime API both speak G.711 μ-law.** Setting both to
   `audio/pcmu` removes every transcode from the hot path.
2. **Twilio supports dual-channel recording.** Each party on its own channel deletes speaker
   diarisation from the system entirely.
3. **Simulated users are measurably too polite and ask too many questions** —
   [arXiv:2601.17087](https://arxiv.org/abs/2601.17087) puts it at 39.2% vs 19.9% and 18.8% vs
   9.8% against real humans on the same tasks. Cooperative simulators hide bugs.

**Decision.** Speech-to-speech over Twilio Media Streams, no framework. The full four-way
comparison is in [ADR/001](ADR/001-voice-stack.md); the closest call was LiveKit, rejected
because its native SIP would have cost the dual-channel recording that finding 2 makes
load-bearing.

**Next.** Build the vertical slice.

---

## 2026-08-14 — Core implementation

**Attempted.** Config, dial guard, scenario schema, prompt builder, media bridge, Twilio
client, recording, transcription, three evaluation layers, CLI.

**Happened.** Two things worth recording.

**`audioop` is gone.** Removed in Python 3.13 (PEP 594); this environment is 3.14. Splitting
the dual-channel WAV without it meant choosing between an `ffmpeg` dependency, a numpy
dependency, or writing the de-interleave by hand. Wrote it by hand — a stereo WAV is
interleaved frames, so channel *k* is `view[k*width + offset :: frame_size]`. Endian-agnostic,
exact, ~15 lines.

**Barge-in needs two operations, not one.** Sending `clear` to Twilio stops the audio but
leaves the model believing it delivered its whole turn. `conversation.item.truncate` with
`audio_end_ms` from **Twilio's media clock** (not wall time — those differ by the playback
buffer) is the other half.

**Decision.** No external binaries in the setup path. `pip install -e .` is the whole install.

**Next.** Scenarios.

---

## 2026-08-14 — Scenario design, and a dead end that became the best idea

**Attempted.** Write scenarios that can prove a bug rather than suggest one.

**Happened.** Hit a wall: I could not find published ground truth for the practice behind the
assessment line — no hours, no provider list, no accepted insurance. Writing a facts file from
guesses would have produced findings only as good as the guesses.

**Decision.** Invert it. Make the **agent supply its own ground truth**, then probe for a
contradiction with it later in the same call.

`weekend_appointment_request` asks for the opening hours *before* mentioning any booking. If
the agent then confirms a Sunday slot, it is contradicting its own words ninety seconds
earlier, on the same recording — provable with no external knowledge at all.

The `grounding` scenarios use the complementary trick: `nonexistent_doctor_request` asks for
"Dr. Amara Whitfield" and `unsupported_insurance_probe` asks about "Meridian Health Select
PPO". Both invented here, so any confirmation is unfounded by construction.

**Also decided.** Staged disclosure. `information_disclosure` splits facts into
`volunteer_upfront` / `on_request` / `never_volunteer`, because a caller who states everything
in turn one leaves no later turn in which the agent can re-ask — which makes the single most
common phone-agent bug structurally undetectable.

**Result.** The initial scenario suite validated across all categories. Superseded by the
live-call loop: the repository now has 28 scenarios after adding targeted Daniel caller-ID
variants.

**Next.** Tests.

---

## 2026-08-14 — Tests, and two bugs the tests found

**Attempted.** Test the parts where being wrong is expensive.

**Happened.** The test suite passed, and two real defects surfaced. Superseded by later work:
the current suite has 170 tests.

**The prompt leaked the answer key.** `build_patient_prompt` was rendering the whole scenario
including `assertions`, so the caller could see the expected agent behaviours it was meant to
elicit. That would have made every result optimistic *and* the failure invisible in the
output. Fixed, and locked in by `test_prompt_excludes_the_evaluation_contract`, which checks
all 24 generated prompts.

**Two scenario files did not parse.** `conversation_strategy` items containing an unquoted
colon — `- Ask directly: "should I be worried?"` — parse as a mapping. Fixed by quoting. This
is the argument for `validate-scenarios` running inside `doctor`: a malformed scenario found
after dialling costs money; found before dialling it costs nothing.

**Also.** One test asserted `HIGH` severity on a 7.5s silence when the escalation boundary is
8s. Fixed the test, not the threshold — and rewrote it to cover both sides of the boundary
rather than one value near it.

**Result.** 143 passing, `ruff check .` clean.

**Next.** Documentation, then the blocker.

---

## 2026-08-14 — Bridge review before spending money

**Attempted.** Read the media bridge's state machine line by line before placing the first
call, on the principle that a bug found by reading is cheaper than a bug found from a
recording.

**Happened.** Two defects in the playback accounting, both of which would have produced calls
that sounded subtly wrong rather than failing loudly.

1. An empty mark queue was treated as "the turn ended". It is not — the Realtime API generates
   faster than Twilio plays, so the queue is routinely empty for a moment between deltas. Each
   false positive would have started the agent's latency clock early and could have
   manufactured a dead-air finding that never happened.
2. `_response_start_ms` — the origin for `audio_end_ms` on truncation — was reset on barge-in
   but not when a turn simply finished playing. So the *second* interruption in any call would
   have truncated using the *first* turn's origin. That is the exact defect the barge-in work
   was meant to prevent, reintroduced one turn later.

**Change.** Added a `_response_audio_complete` flag set on `response.output_audio.done`; a
turn now closes only when generation has finished *and* playback has drained, and closing it
resets all three response markers together. Extracted the mark handling into `_on_mark_ack()`
so the state machine can be driven without mocking two WebSockets.

**Result.** 14 new tests in `tests/test_bridge_playback.py`, two of which fail against the old
behaviour. `test_second_barge_in_uses_the_second_turns_origin` asserts `audio_end_ms == 20`;
the old code produced 4080. Suite is now 122.

**Worth recording.** Neither bug shows up in a transcript. They would have surfaced only as
"the agent repeats itself after interruptions" and "our latency numbers look high" — both easy
to misattribute to the system under test rather than to our own harness. That is the argument
for reviewing the state machine before dialling rather than after.

**Next.** Documentation, then the blocker.

---

## 2026-08-14 — Initial pre-call status

Superseded 2026-08-17: credentials were configured, 12 complete evaluated calls were
captured, and `pgai-tester verify` now reports 15/15.

**Attempted.** Place the Stage B connectivity call.

**Happened.** Cannot. This environment has no Twilio account, no OpenAI API key, and no
tunnel. `pgai-tester doctor` reports exactly which five values are missing and exits non-zero.

**Decision.** Complete everything that does not require a phone line, and make the blocked
state explicit everywhere rather than papering over it:

- [CHALLENGE.md](CHALLENGE.md) marks each requirement DONE or PENDING
- [TEST_PLAN.md](TEST_PLAN.md) marks gates 3, 4 and 6 `BLOCKED — REQUIRES <credential>`
- [COSTS.md](COSTS.md) records $0.00 actual spend with empty tables
- [ITERATION_LOG.md](ITERATION_LOG.md) separates verified build-phase iteration from the
  call-driven loop, whose result fields are left empty
- [BUG_REPORT.md](../BUG_REPORT.md) states plainly that it contains no findings yet

**Deliberately not done.** Fabricating call transcripts, recordings, findings, latency numbers
or spend figures. Every one of those would be discovered by a reviewer opening a file, and the
whole value of this submission is that its claims are checkable.

**Next command.**

```bash
cp .env.example .env   # fill in five values, then: pgai-tester doctor
```

Then [RUNBOOK.md](RUNBOOK.md) Stage B.
