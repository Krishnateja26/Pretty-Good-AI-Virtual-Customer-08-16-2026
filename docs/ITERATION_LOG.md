# Iteration log

The challenge asks for evidence that the bot improved after hearing early results. This is
that record.

It is split into two parts. **Part 1** is build-phase iteration — problems found while
developing and testing offline, all of which happened and are verifiable in the repository.
**Part 2** is the call-driven loop, which is prepared but **not yet executed**, because no
real calls have been placed (no telephony credentials in this environment). Its entries are
templates with empty result fields.

Nothing in Part 2 is filled in speculatively. An iteration log with invented "results" would
be worse than an empty one.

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
old code produced 4080). Suite is now 122 tests.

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

**Result.** ✅ 122 passing. A reminder that a test asserting a severity band should test the
band, not a value that happens to be near it.

---

## Part 2 — call-driven loop (prepared, not yet run)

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
