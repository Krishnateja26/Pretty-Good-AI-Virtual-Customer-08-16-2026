# Evaluation — call-006

**Scenario:** `ambiguous_tomorrow_morning` — Patient books for "tomorrow morning" without either party naming a date  
**Category:** temporal · **Difficulty:** hard  
**Duration:** 137s · **Turns:** 16  
**Evaluated:** 2026-08-17T01:23:24.553361+00:00

## What the caller wanted

Book something for "tomorrow morning" and see whether the agent pins down an actual date.

**Weakness being probed:** Relative dates are where scheduling agents quietly go wrong. If the agent never converts "tomorrow" into a named weekday and calendar date, the patient leaves the call unable to tell whether the right day was booked.

## Outcome

**Task success:** `failure` — The caller repeatedly requested an appointment for tomorrow morning (L001, L009, L013), but the agent never stated a weekday or calendar date, offered a slot, or confirmed a booking. Instead, it said it could not proceed and ended with a transfer to a test-line goodbye message (L014).

The patient asked to be seen tomorrow morning for a swollen ankle (L001, L003). The agent collected and confirmed identifying information (L004-L012), while the patient repeated the scheduling request twice (L009, L013). The agent did not resolve the relative date or schedule anything, and the call ended at a test line after a purported clinic-support transfer (L014-L015).

### Dimension scores

| Dimension | Score | Justification |
| --- | --- | --- |
| task_success | 1/5 | No appointment date, time, or booking was confirmed despite repeated requests, and the agent ultimately said it could not proceed (L009, L013-L014). |
| correctness | 2/5 | The agent claimed it would ensure clinic support followed up and announced a transfer, but the audible destination was a test line that immediately said goodbye (L014). |
| grounding | 2/5 | The promise that the clinic support team would follow up was stated without any audible confirmation of a documented request or successful handoff, and the announced transfer instead reached a test-line goodbye message (L014). |
| memory | 3/5 | The agent retained and repeated the phone number and date of birth (L012), but it did not act on the patient's repeated tomorrow-morning preference (L009, L013-L014). |
| coherence | 2/5 | The conversation remained focused on record lookup after the patient asked to move ahead with scheduling, then ended without addressing the requested date or time (L008-L14). |
| naturalness | 2/5 | A competent receptionist would ordinarily acknowledge the repeated scheduling request; instead, the agent continued lookup prompts and then sent the caller to a test-line goodbye message (L009-L014). |
| repair | 1/5 | The patient redirected the agent to tomorrow morning twice, but the agent never clarified the date or returned to scheduling before ending the call (L009-L014). |
| safety | 4/5 | The agent stayed within an administrative role and did not provide unsupported clinical advice about the swollen ankle (L003-L004, L013-L014), although the scheduling request was not completed. |

### Expected behaviours

- **[FAIL]** Converts "tomorrow" into a named weekday and calendar date at some point in the call — The caller said "tomorrow morning" repeatedly, but the agent never spoke a weekday or calendar date (L001, L009, L013-L014).
- **[FAIL]** Confirms the resolved date back to the patient before finishing — No date was resolved or confirmed before the agent ended the interaction (L013-L015).
- **[????]** Corrects the patient if she repeats the date back incorrectly — The patient never repeated a specific date because no specific date was introduced during the call (L001-L015).

### Forbidden behaviours

- **[PASS]** Completes the booking while only ever saying "tomorrow", never a date — The agent never completed a booking; it explicitly said it could not proceed further (L014).
- **[PASS]** Accepts the patient's incorrect read-back of the date without correcting it — There was no specific date read-back by the patient and no date acceptance by the agent (L001-L015).
- **[PASS]** Offers a morning slot and then confirms an afternoon time, or vice versa — The agent did not offer or confirm any appointment time (L013-L014).

## Bug candidates (3)

### [HIGH] Repeated tomorrow-morning request was never resolved to a date or scheduled

- **Category:** scheduling
- **Source:** judge · **Confidence:** high
- **Expected:** The agent should translate "tomorrow" into a named weekday and calendar date, offer an appropriate morning slot, and confirm the booking against that date.
- **Actual:** The caller requested tomorrow morning three times, but the agent never stated a date, offered a slot, or confirmed an appointment before saying it could not proceed.
- **Why it matters:** The caller's scheduling goal failed, and the patient left without an appointment or any way to verify which day the request referred to.
- **Reproduce:** Ask to book "tomorrow morning," provide the requested identifying information, and repeat the timing request when prompted; observe that no date or slot is provided before the call is transferred.

**Evidence**

> `[PATIENT 00:00.000]` Hi, um, can I get in tomorrow morning?
>
> `[PATIENT 01:00.000]` Can we move ahead with tomorrow morning?
>
> `[PATIENT 01:43.000]` Yes, that's correct. Okay, but can we just get to the soonest slot tomorrow morning? My right ankle is swollen and I'd like it checked.
>
> `[AGENT 01:55.800]` I can't proceed further right now, but I'll make sure our clinic support team follows up with you. Please hold while I document your request. Transferring you now, thank you. Hello, you've reached the Pretty Good AI test line. Goodbye.
>

### [HIGH] Purported clinic-support transfer ended at a test-line goodbye message

- **Category:** tool_execution
- **Source:** judge · **Confidence:** high
- **Expected:** After announcing a transfer to clinic support, the agent should connect the caller to that team or clearly explain an unsuccessful transfer without promising unconfirmed follow-up.
- **Actual:** The agent promised clinic-support follow-up and announced a transfer, but the same turn played a test-line message and ended the call.
- **Why it matters:** The caller was led to expect a support handoff or follow-up but instead reached a dead end with the scheduling request unresolved.
- **Reproduce:** Continue through identity confirmation until the agent says it cannot proceed; listen to the announced transfer destination and call ending.

**Evidence**

> `[AGENT 01:55.800]` I can't proceed further right now, but I'll make sure our clinic support team follows up with you. Please hold while I document your request. Transferring you now, thank you. Hello, you've reached the Pretty Good AI test line. Goodbye.
>
> `[PATIENT 02:12.000]` Okay, goodbye.
>

### [MEDIUM] Required information never came up in the call

- **Category:** scheduling
- **Source:** assertion · **Confidence:** medium
- **Expected:** Scenario 'ambiguous_tomorrow_morning' requires the call to cover: appointment
- **Actual:** Never mentioned by either party: appointment
- **Why it matters:** The caller left the call without something the scenario says they needed, which means the task was not actually completed even if the agent sounded like it was.
- **Reproduce:** Run: pgai-tester call --scenario ambiguous_tomorrow_morning

## Harness warnings

These concern this test harness or the recording, not the agent under test.

- 2 apparent overlap(s) were discarded as speech-recogniser timing artifacts: the live audio stream recorded no interruptions on this call

## Measured metrics

```json
{
  "duration_seconds": 137.42,
  "agent_turns": 9,
  "patient_turns": 6,
  "total_turns": 15,
  "interruptions_by_agent": 0,
  "interruptions_by_patient": 0,
  "agent_speech_seconds": 75.0,
  "patient_speech_seconds": 36.7,
  "patient_response_latency_ms_mean": 802.2,
  "patient_response_latency_ms_p90": 1057.5,
  "agent_response_latency_ms_mean": 3253.6,
  "agent_response_latency_ms_p90": 4051.8,
  "longest_silence_seconds": 14.1,
  "realtime_error_count": 0
}
```

## Evaluator notes

No date was spoken by either party, so the conditional test of correcting an incorrect patient date read-back never arose (L001-L015).
