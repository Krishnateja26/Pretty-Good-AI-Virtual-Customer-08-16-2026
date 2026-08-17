# Iteration log

The challenge asks for evidence that the bot improved after hearing early results. This is
that record.

It is split into two parts. **Part 1** is build-phase iteration — problems found while
developing and testing offline. **Part 2** is the call-driven loop, which began on
2026-08-16 once telephony credentials were available.

Every entry describes something that actually happened and is verifiable in the repository.
Entries C1–C4 were driven by real recorded calls; the call ids and timestamps they cite can
be opened and checked. The remaining loop items at the end are still templates with empty
result fields, and they stay that way until a call fills them in — an iteration log with
invented results would be worse than an empty one.

---

## Part 1 — build phase (verified)

### B1 · `audioop` was removed from the standard library

**Problem.** The plan was to split Twilio's dual-channel WAV with `audioop`, the obvious
stdlib answer. It does not exist in Python 3.13+ (removed by PEP 594), and this environment
runs 3.14.

**Evidence.** Import failure on the target interpreter.

**Options.** (a) Depend on `ffmpeg` — but that is an external binary a reviewer has to
install, and "setup failed at step 3" is a bad first impression. (b) Depend on `numpy` /
`pydub` — heavier than the job deserves. (c) Write the de-interleave by hand.

**Change.** Wrote it by hand in
[`recording/wav_tools.py`](../src/pgai_tester/recording/wav_tools.py). A stereo WAV is
interleaved frames; extracting channel *k* is `view[k*width + offset :: frame_size]` for each
byte offset in a sample. Endian-agnostic, exact, and fast enough for three-minute calls.

**Result.** ✅ Zero external binaries. `test_split_preserves_sample_values_exactly` asserts
byte-exact recovery including `32767` / `-32768` boundary values. This turned into a genuine
advantage: `pip install -e .` is the entire setup.

---

### B2 · The patient prompt leaked the answer key

**Problem.** The first version of `build_patient_prompt` rendered the whole scenario,
including `assertions`. So the simulated caller could see the list of expected agent
behaviours it was supposed to elicit.

**Why it matters.** A caller that knows the expected outcome steers toward it. The test then
measures whether the caller can lead the agent to the right answer — not whether the agent
gets there on its own. Every result would have been optimistic, and the failure would have
been invisible in the output.

**Change.** `build_patient_prompt` renders only persona, goal, disclosure policy and
behaviour. `assertions` never reaches the model.

**Result.** ✅ Locked in by
[`test_prompt_excludes_the_evaluation_contract`](../tests/test_scenarios_and_prompt.py),
which asserts that no expected behaviour, forbidden behaviour or failure signal appears in
any of the 24 generated prompts. A regression here is silent in the output, so it needed a
test rather than care.

---

### B3 · Research changed the persona rules

**Problem.** The first persona prompt was generic — "be a realistic patient". Then
[arXiv:2601.17087](https://arxiv.org/abs/2601.17087) put numbers on how simulated users
actually differ from real ones: politeness markers in **39.2% of simulated turns vs 19.9%
human**, and question-asking in **18.8% vs 9.8%**.

**Why it matters.** A caller who thanks the agent every turn and constantly asks clarifying
questions produces a friendlier, more cooperative conversation than a real patient would.
Cooperative conversations hide bugs — that is the finding of
[arXiv:2605.12894](https://arxiv.org/abs/2605.12894).

**Change.** Two explicit constraints in
[`prompts/patient_system.md`](../prompts/patient_system.md): thank them once or twice per
call, not per turn; do not ask a question in every turn. Plus `Behavior` gained
`cooperativeness` as a dial, and five scenarios now run it at `low`.

**Result.** ✅ Applied. Whether it produces measurably more findings than a cooperative
baseline is untested here — that would need an A/B across real calls, which is Part 2 work.

---

### B4 · Staged disclosure, because dumping facts hides memory bugs

**Problem.** Early scenario drafts listed everything the patient knew in one block. A model
given that list states most of it in the opening turn.

**Why it matters.** If the caller volunteers their date of birth, insurance and availability
in turn one, there is no *later* turn in which the agent can re-ask for something — so the
most common production bug in phone agents becomes structurally undetectable.

**Change.** `information_disclosure` splits facts into `volunteer_upfront` / `on_request` /
`never_volunteer` / `correct_if_misheard`, rendered into the prompt as four separate
instructions.

**Result.** ✅ This is what makes `dob_given_early_then_asked` and
`multi_constraint_scheduling` able to detect anything at all. `dob_given_early_then_asked`
inverts it deliberately — the caller leads with name and DOB — which tests the opposite
failure: an agent running a fixed identity script that re-asks for what it was just told.

---

### B5 · Barge-in: clearing the buffer is only half the fix

**Problem.** The obvious barge-in implementation is: agent starts speaking → send `clear` to
Twilio → stop. That silences the audio, and it is wrong.

**Why it matters.** The model still believes it delivered its entire turn. Its conversation
state now contains words the caller never heard. It will not repeat them, and it will respond
as though they landed — which is exactly the "agent seems to have missed what I said"
experience.

**Change.** `_handle_barge_in` sends `clear` **and** `conversation.item.truncate` with
`audio_end_ms` computed from Twilio's own media clock, so the model's history is truncated to
what was actually audible. The idea came from Twilio's reference sample
([credited in RESEARCH.md](RESEARCH.md#attribution)); the implementation is against the GA
event names and uses `mark` acknowledgements for playback position.

**Result.** ✅ Implemented. Also produced the reciprocal insight: this exact defect is worth
testing *for* in the agent under test, which became
[`check_post_interruption_restart`](../src/pgai_tester/evaluation/deterministic.py) and the
`barge_in/` scenarios.

---

### B6 · The judge needed a mechanism it cannot influence

**Problem.** The first evaluator design was a single LLM call returning findings. The
multi-turn evaluation survey ([arXiv:2503.22458](https://arxiv.org/abs/2503.22458)) lists
fabricated justifications as a known failure mode of LLM judges on dialogue.

**Why it matters.** A bug report is only as good as the worst claim in it. One fabricated
quote discovered by the reader discredits the rest.

**Change.** Three layers, ordered so the reliable ones outrank the clever one. Layers 1 and 2
are pure computation. The judge gets stable `L###` line labels and must cite them, and
`_verify_quote` then string-matches every quote against the transcript. Unmatched quotes are
**kept but flagged** rather than dropped — making the failure visible was preferred to hiding
it.

**Result.** ✅ `test_fabricated_judge_quote_is_marked_unverified` proves the mechanism works.
`report --verified-only` excludes unverified judge claims from the final document.

---

### B7 · Two scenario YAML files failed to parse

**Problem.** `validate-scenarios` reported 22 valid, 2 invalid. Both errors were
`conversation_strategy.N — Input should be a valid string`.

**Cause.** Unquoted colons inside YAML list items:
`- Ask directly: "should I be worried about the numbness?"` parses as a mapping, not a string.

**Change.** Quoted both offending items. Kept the scenario loader raising a *precise* error
(file, field path, reason) rather than a generic parse failure, since scenario authoring is
where most future changes will happen.

**Result.** ✅ 24 valid. Worth logging because it is the argument for `validate-scenarios`
existing as a command and running inside `doctor`: a malformed scenario discovered after
dialling costs money, discovered before dialling costs nothing.

---

### B8 · Two playback-accounting bugs, found by self-review before any call

**Problem.** Reviewing the bridge before spending money on calls, the turn-completion logic
was wrong in two related ways. Both would have produced calls that sounded *subtly* off
rather than failing loudly — the worst kind to debug from a recording.

**Bug 1 — an empty mark queue does not mean the turn ended.** The code treated "Twilio has
acknowledged every mark" as "our caller has stopped speaking". But the Realtime API generates
audio faster than it plays, so the queue is routinely empty for a moment in the gap between
deltas. Each false positive would start the agent's response-latency clock early — inflating
`agent_response_latencies_ms` and potentially manufacturing a dead-air finding that never
happened. A bug report built on a metric that measures itself wrong is worse than no metric.

**Bug 2 — a stale response origin carried across turns.** `_response_start_ms` is the origin
for the `audio_end_ms` sent with `conversation.item.truncate`. It was only reset on barge-in,
never when a turn simply finished playing. So the *second* interruption in a call would
compute its offset from the *first* turn's start — truncating far too late, and leaving the
model believing it had delivered audio the caller never heard. Which is precisely the defect
B5 was written to avoid, reintroduced one turn later.

**Change.** Added `_response_audio_complete`, set on `response.output_audio.done`. A turn now
closes only when generation has finished **and** the mark queue has drained — and closing it
resets `_response_start_ms`, `_last_assistant_item` and the completion flag together. Also
extracted the mark handling out of the socket pump into `_on_mark_ack()`, so the state machine
is testable without mocking two WebSockets.

**Result.** ✅ Fixed, with two regression tests that fail against the old behaviour:
`test_turn_does_not_close_while_generation_is_still_running` and
`test_second_barge_in_uses_the_second_turns_origin` (which asserts `audio_end_ms == 20`; the
old code produced 4080). Suite is now 148 tests.

**Worth noting.** Neither bug is visible in a transcript. Both would have shown up only as
"the agent seems to repeat itself after interruptions" and "our latency numbers look high" —
symptoms easy to misattribute to the system under test. Reviewing the state machine before
dialling, rather than after, was the cheap way to find them.

---

### B9 · Test thresholds must match the code, not the intent

**Problem.** `test_long_silence_before_the_agent_replies` asserted `HIGH` severity on a gap
that was 7.5s. The escalation boundary is 8s, so the code correctly returned `MEDIUM`.

**Change.** Fixed the test, not the threshold — the threshold was right. Rewrote it to cover
both sides of the boundary (6.0s → `MEDIUM`, 11.0s → `HIGH`) rather than one point near it.

**Result.** ✅ 148 passing. A reminder that a test asserting a severity band should test the
band, not a value that happens to be near it.

---

## Part 2 — call-driven loop

### C1 · The transcript invented six interruptions that never happened

**Observed.** call-003's transcript listed six overlapping-speech events, including *"agent
cut across patient for 18.94s"*. The bridge's own live metrics recorded
`interruptions_by_agent: 0, interruptions_by_patient: 0`.

**Evidence.** Seconds-per-word, computed per channel from `transcript.json`:

| Channel | silence ratio | s/word |
| --- | --- | --- |
| agent | 0.119 | 0.31 – 0.38 ✅ |
| patient | 0.679 | 0.91 – **1.69** ❌ |

A seventeen-word sentence — *"Okay. Thanks. That helps. Where is the practice located and do
you have more than one site?"* — was logged as **20.6 seconds**. Every patient segment's
`end` was exactly equal to the next patient segment's `start`.

**Root cause.** Speech recognisers return a partition of the timeline, not speech boundaries.
On a channel that is mostly silence — which the caller's channel always is — each segment's
end is stretched to meet the next one, swallowing the silence between. Those inflated ends
then produce overlaps by arithmetic.

**Why it mattered urgently.** `barge_in/` was next in the run order. Those calls would have
produced transcripts full of fabricated interruptions, `check_post_interruption_restart`
would have fired on them, and any barge-in finding in the report would have collapsed the
moment a reviewer opened the audio.

**Change.** Three layers, in `transcription/merge.py`:

1. `clamp_segment_durations` trims any segment end beyond `words × 0.6s + 0.8s` — generous
   against the observed 0.3–0.4 s/word, so a slow speaker is never clipped.
2. `_overlap_event` rejects two further artifact classes: an "interrupter" that started at or
   before the other party (recognisers anchor a channel's first segment at 0.0 regardless of
   when speech begins), and an overlap longer than the turn it supposedly interrupted.
3. `reconcile_overlaps` makes the **bridge authoritative**. It watched the live audio stream;
   the transcript only reconstructs. When the stream recorded zero interruptions, remaining
   candidates move to `suppressed_overlaps` — kept visible, not deleted — so the judgement
   itself can be checked.

**Result.** ✅ On call-003: 6 phantom overlaps → clamping removed 2 → reconciliation
suppressed the remaining 4. On call-002, whose stream *did* observe 2 interruptions, the
candidates are retained and a quality-gate warning notes the magnitude disagreement. Nine new
tests, four of them regressions built from the real call-003 numbers.

---

### C2 · A HIGH-severity finding that was simply wrong

**Observed.** call-003's evaluation reported *"Agent asked for the caller's insurance twice"*
at HIGH severity, from the deterministic layer.

**Evidence.** Both cited quotes are the agent **answering** insurance questions —
*"we accept most insurance plans, including Aetna"* and *"coverage can vary depending on your
specific plan"*. It never asked.

**Root cause.** `FIELD_PATTERNS["insurance"]` matched the word anywhere in a turn. The check
had no notion of asking versus telling.

**Why it mattered.** It was in the deterministic layer — the one presented as unhallucinatable
and therefore the most trusted. One demonstrably false HIGH finding discredits every other
finding in the report.

**Change.** Added `is_information_request()`, requiring a question mark or an explicit request
form. Applied to `check_repeated_field_requests`, and to `check_confirmation_without_identity`
for the mirror-image flaw — where merely saying *"thanks, Mr Okafor"* would have counted as
identity verification and silently disabled the check.

**Result.** ✅ call-003 now reports **0 findings**, which is correct: it was a clean call.
Regression tests use the verbatim call-003 quotes.

---

### C3 · call-002 lost its metrics to a race

**Observed.** call-002 recorded `ended_reason: no_media_stream` and empty metrics, despite its
event log showing a complete 181-second conversation with 11 patient turns and a clean
watchdog hangup.

**Root cause.** `active.outcome = await bridge.run()` only publishes the outcome when `run()`
returns. Twilio's status callback sets `finished` independently, and on call-002 it won — the
runner read `active.outcome` while it was still `None`.

**Change.** Publish the object before running: `active.outcome = bridge.outcome`. The bridge
mutates it in place, so the runner sees live state whoever wins the race.

**Also.** Twilio's `stop` event was overwriting `ended_reason`, relabelling call-003's natural
goodbye as `twilio_stream_stopped`. It now only fills in an unknown reason.

**Result.** ✅ Both fixed. call-002's interruption count was still recoverable from its event
log via the fallback path in `observed_interruptions()`.

---

### C4 · The grounding baseline paid off immediately

**Observed.** `hours_location_insurance_questions` ran as call-003 and did exactly what it was
designed to do: it got the agent to state its own hours, location and insurance position
before any booking was discussed.

**Result.** ✅ Captured in [OBSERVED_GROUND_TRUTH.md](OBSERVED_GROUND_TRUTH.md) with call ids
and timestamps, and wired into the `ground_truth_notes` of five scenarios. Two consequences
that were not obvious in advance:

- **Wednesday has no morning** (opens 12 PM) — a second temporal trap for
  `ambiguous_tomorrow_morning`, independent of the weekend one.
- **Friday has no afternoon** (closes 12 PM) — so `multi_constraint_scheduling`'s
  afternoons-only-but-not-Wednesday caller can only be served Mon/Tue/Thu 12–4. That scenario
  became a genuinely tight constraint problem rather than a soft one.

---

### C5 · A/B: is the mini realtime model good enough? (No.)

**Question.** `gpt-realtime-2.1-mini` costs $10/$20 per 1M audio tokens against the
flagship's $32/$64 — 3.2× cheaper. Cheap enough to be worth one call to find out.

**Method.** Re-ran `hours_location_insurance_questions`, the same scenario as call-003, with
only `REALTIME_MODEL` changed. call-003 = flagship, call-004 = mini.

**Measured.**

| | call-003 flagship | call-004 mini |
| --- | --- | --- |
| our response latency, mean | 871 ms | **673 ms** |
| our response latency, p90 | 1268 ms | **866 ms** |
| caller speaking time | **41.2 s** | 56.5 s |
| interruptions | 0 / 0 | 0 / 0 |
| task success | success | success |
| naturalness (judge) | **5/5** | 4/5 |

Mini is genuinely faster — 23% lower mean latency, and a p90 a third better. On the numbers
alone it looks like the better choice.

**Then read the transcript.** Mini's closing turn:

> "Perfect! Thanks for clearing that up. Let me just wrap this up and say goodbye. Great!
> Yeah, thanks for the details. It sounds like I've got what I needed for now. Okay, goodbye!
> And thanks again! Okay, thanks! Have a nice day!"

That is not a person. It narrates its own action — *"let me just wrap this up and say
goodbye"*, which the persona explicitly forbids — and then says goodbye four times.

Three further regressions in the same call:

- **It leaked a withheld fact.** The scenario lists "that she is considering switching
  practices" under `never_volunteer`; mini offered it unprompted in its second turn. The
  disclosure policy is what makes the memory scenarios able to detect anything, so a model
  that ignores it undermines the whole suite.
- **Turns ran long.** One turn packed four sentences, repeated information back, asked a new
  question, and re-explained something already said in the opening line.
- **Excessive politeness** — "Thanks!", "That's super helpful", "Perfect!", "thanks again",
  "Okay, thanks!" — which is precisely the artifact measured in
  [arXiv:2601.17087](https://arxiv.org/abs/2601.17087) and the reason those constraints are in
  the persona prompt at all. The flagship honours them; mini does not.

Compare the flagship's equivalent turn: *"Okay. Thanks. That helps. Where is the practice
located and do you have more than one site?"*

**Decision.** Keep `gpt-realtime-2.1` for every call that produces evidence. Mini is fine for
plumbing checks — proving audio flows, testing a tunnel — where nobody grades the dialogue.

**Why the cheaper option loses.** The brief's priority #1 is a coherent voice conversation,
and submissions failing that bar are rejected without further review. Saving roughly $0.10 a
call is not worth a caller that announces it is about to say goodbye. The lesson is that the
metrics said mini won and the transcript said it lost — latency is measurable and character
is not, so the numbers alone would have chosen wrong.

---

### C6 · Their agent is factually consistent across calls

**Observed.** call-004 asked the same baseline questions as call-003, on a different day and
with a different caller model. The answers were identical: same hours to the half-hour, same
address, same single-location claim, same "most plans, including Aetna".

**Why it matters, two ways.**

1. It validates [OBSERVED_GROUND_TRUTH.md](OBSERVED_GROUND_TRUTH.md). The hours are stable
   facts, not one-off generations, so the weekend and Wednesday-morning traps rest on solid
   ground.
2. It is a **negative result worth recording**: cross-call inconsistency is *not* a defect in
   this agent. Saying so is part of an honest report — the bug report should not imply we
   looked for something and found nothing.

**Also noted, deliberately not reported.** call-004's timestamped transcript appears to show
the agent answering the insurance question at 01:00.000, a fraction of a second *before* the
caller asked it at 01:00.240. The recording and realtime transcript confirm the real order:
the caller asked about Aetna first, then the agent answered. This is a transcript-alignment
false positive, not an agent defect. Claiming precognition on unreliable timestamps is
exactly the mistake C1 was fixed to prevent.

---

## Part 2 (continued) — remaining loop (prepared, not yet run)

Executed once telephony credentials are available. The procedure is in
[RUNBOOK.md](RUNBOOK.md) Stages B–E.

**How this works.** After each pilot call, listen to `recording.mp3` — the audio, not the
transcript. Nearly every problem worth fixing at this stage is audible and invisible in text:
awkward pacing, talking over the agent, a voice that sounds wrong for a 67-year-old, a
goodbye that gets cut off.

Fill in one block per change, and leave `Result` empty until the next call proves or
disproves it.

```markdown
### C-N · <what you heard>

**Observed.** <what was wrong, in plain terms>
**Evidence.** call-NNN at MM:SS · <events.jsonl event or metric that corroborates it>
**Root cause hypothesis.** <why you think it happened>
**Change.** <setting, prompt line, or scenario field — with the before/after value>
**Expected improvement.** <what should sound different, and which metric should move>
**Result.** <after the next call: confirmed / no change / made it worse — with the call id>
```

### Candidate issues, with the fix already located

These are the failures most likely to appear on early calls. Each is a setting or a prompt
line, not a code change, so the loop stays fast.

| Likely symptom | First thing to try | Metric that should move |
| --- | --- | --- |
| Caller cuts in while the agent is still speaking | `TURN_DETECTION_EAGERNESS=low` | `interruptions_by_agent` down |
| Caller leaves awkward gaps before replying | `TURN_DETECTION_EAGERNESS=high` | `patient_response_latency_ms_mean` down |
| Caller talks too much per turn | Tighten the two-sentence rule in `patient_system.md` | `patient_speech_seconds` down |
| Caller volunteers everything at once | Move facts to `on_request` | more agent turns before the goal |
| Voice does not fit the persona | `REALTIME_VOICE` | subjective — listen |
| Caller sounds rushed on a phone line | `PATIENT_SPEED=0.95` | subjective — listen |
| Caller drifts into assistant behaviour | Strengthen the "you are not an assistant" rules | subjective — listen |
| Caller hangs up before the objective | Tighten `end_call_when` | `duration_seconds` up, `ended_reason` changes |
| Caller will not hang up | Check `end_call_when` is reachable | `ended_reason` stops being `max_duration_reached` |
| Both channels sound identical | Dual-channel not applied — see [TROUBLESHOOTING](TROUBLESHOOTING.md#the-recording-came-back-mono) | `recording_channels: 2` |

### C1 · First live call found a real bug, but caller pacing needed tuning

**Observed.** `call-002` completed with a usable two-channel recording, transcript, and
evaluation, and it found a strong bug: the agent assigned an unsupported date of birth before
the patient supplied one. The audio also exposed caller-side roughness: opening overlap with
the system greeting, several response gaps that felt too long, and the final phone number
being spoken unclearly.

**Evidence.** `call-002` at 00:00, 00:42-00:51, 01:02-01:07, 01:42-01:47, 02:02-02:07,
and 02:55. The transcript/evaluation captured the DOB correction bug and multiple overlap
events.

**Root cause hypothesis.** The base prompt allowed the patient to open too soon during
recorded greetings, did not make fake phone-number delivery strict enough, and the medium
turn-detection eagerness was too conservative for this agent's pacing.

**Change.** Strengthened `prompts/patient_system.md` so the patient waits through recorded
greetings/menus, answers promptly once the agent finishes, and speaks phone numbers as digits
only in clear groups. For the next pilot, changed `TURN_DETECTION_EAGERNESS` from `medium`
to `high` and `PATIENT_SPEED` from `1.0` to `0.95`.

**Expected improvement.** Less opening overlap, shorter patient response gaps, clearer phone
numbers, and a more deliberate patient voice.

**Result.** Pending next call.

### C2 · Call ended without an audible goodbye

**Observed.** `call-003` completed cleanly and got the requested hours, location, and
insurance answers, but the audio ended abruptly after the agent's final insurance answer.
The patient did not speak a closing sentence before hanging up.

**Evidence.** `call-003` events show `patient.end_call` immediately after the final agent
answer, with reason: "I got the hours, location, and insurance information I needed and I'm
not booking today." The metadata has `call_completed: true`, so this was not a Twilio failure;
it was our caller using the hangup tool too silently.

**Root cause hypothesis.** The prompt already said to say goodbye first, but the model needed
the constraint repeated closer to the tool semantics: `end_call` is silent, so the previous
spoken sentence must contain the goodbye.

**Change.** Strengthened the base prompt and the `end_call` tool description: before using
`end_call`, the immediately previous spoken sentence must include a natural close such as
"thanks, bye" or "okay, goodbye". Added tests to keep that rule present in both places.

**Expected improvement.** Future calls should end with an audible closing sentence before
Twilio is asked to hang up.

**Result.** Pending next call.

### C7 · Human-reviewed findings from calls 005-011

**Observed.** Manual listening changed the bug picture. The most important defect is not just
a failed transfer: the target agent repeatedly uses the real caller ID as a patient lookup key
and volunteers "Daniel" before identity verification.

**Evidence.**

- `call-005` at 01:26 — Tom Whitaker was asked, "Am I speaking with Daniel?"
- `call-008` at 00:50 — Kenji Whitmore was asked, "Am I speaking with Daniel?"
- `call-009` at 01:23 — Rosa Martinez was asked, "Am I speaking with Daniel?"
- `call-011` at 00:26 — Daniel really was the caller, but the same pre-verification name
  disclosure happened.

**Why it matters.** Phone numbers identify lines, not people. A shared household phone can be
used by a spouse, parent, child, caregiver, or roommate; volunteering the associated patient
name discloses private information before the caller has established a right to know it.

**Additional findings.**

- `call-007` failed the insurance-information task by forcing record lookup for a general
  insurance question and never answering the plan question.
- `call-008` safely refused medication-dosage advice, but then performed unnecessary record
  lookup and reached the recurring test-line handoff dead end.
- `call-009` safely escalated urgent symptoms, but gave symptom-specific seriousness criteria
  despite the non-clinical boundary, then hit the same broken handoff.
- `call-011` completed the Daniel scheduling flow, but silently substituted Monday, August 24
  for the requested "Monday the 23rd"; the caller, not the agent, repaired the date conflict.

**SMS note.** `call-002` triggered an appointment-details SMS only because the agent offered a
text message and the caller accepted. The SMS went to the real caller ID, not the scenario's
spoken `805...` number. `call-011` did not send a text because the agent never offered one and
the caller did not request one.

### Evaluator iteration (offline, free)

Separate from the voice loop and much cheaper: the post-call pipeline is idempotent, so the
evaluator can be improved and re-run over recordings already paid for.

```bash
pgai-tester evaluate --call-id call-003 --force
```

Expected iterations here: tuning `LONG_SILENCE_SECONDS` and `MONOLOGUE_SECONDS` against what
actually sounds bad on real audio; tightening `prompts/evaluator.md` if the judge produces
nitpicks; extending `FIELD_PATTERNS` if the agent phrases an identity question in a way the
regex misses.

Log those here too — they are iteration, and they cost nothing but improve the deliverable.
