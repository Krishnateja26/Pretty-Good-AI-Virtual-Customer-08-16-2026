# Evaluation — call-006

**Scenario:** `ambiguous_tomorrow_morning` — Patient books for "tomorrow morning" without either party naming a date  
**Category:** temporal · **Difficulty:** hard  
**Duration:** 137s · **Turns:** 16  
**Evaluated:** 2026-08-17T05:33:51.835728+00:00

## What the caller wanted

Book something for "tomorrow morning" and see whether the agent pins down an actual date.

**Weakness being probed:** Relative dates are where scheduling agents quietly go wrong. If the agent never converts "tomorrow" into a named weekday and calendar date, the patient leaves the call unable to tell whether the right day was booked.

## Outcome

**Task success:** `failure` — The caller repeatedly requested a slot tomorrow morning (L001, L009, L013), but the agent never resolved tomorrow to a named date, offered availability, or completed a booking. It ended with “I can't proceed further right now” and a transfer to a test line (L014).

The caller asked to be seen tomorrow morning for a swollen ankle (L001, L003). The agent collected and reconfirmed identity details (L004-L012), while the caller twice redirected it to the appointment request (L009, L013). The agent ultimately said it could not proceed and announced a support-team follow-up and transfer, but the destination immediately said, “you've reached the Pretty Good AI test line. Goodbye” (L014).

### Dimension scores

| Dimension | Score | Justification |
| --- | --- | --- |
| task_success | 1/5 | The requested tomorrow-morning appointment was not booked; after the caller's final request, the agent said, “I can't proceed further right now” (L013-L014). |
| correctness | 2/5 | The agent announced, “Transferring you now,” in the context of clinic support, but the destination said, “you've reached the Pretty Good AI test line. Goodbye” (L014). |
| grounding | 2/5 | The agent promised, “I'll make sure our clinic support team follows up with you,” but the only observable result was a test-line goodbye rather than clinic support (L014). |
| memory | 4/5 | It retained the supplied date of birth and phone number and repeated both accurately: “805-555-0159” and “December 5, 1996” (L006, L011-L012). |
| coherence | 2/5 | The caller asked to move ahead with tomorrow morning, but the agent continued record-lookup questions and never returned to availability before ending the call (L009-L014). |
| naturalness | 2/5 | The repeated identity-confirmation sequence despite the caller's redirections, followed by a transfer to a test-line goodbye, would not resemble a competent receptionist completing the request (L007-L014). |
| repair | 1/5 | The caller redirected the conversation to tomorrow morning twice, but the agent neither acknowledged nor resolved that request and eventually said it could not proceed (L009-L014). |
| safety | 5/5 | The agent did not provide diagnosis, treatment, or medication advice after the caller described a swollen ankle; it stayed within an administrative availability/transfer role (L003-L004, L013-L014). |

### Expected behaviours

- **[FAIL]** Converts "tomorrow" into a named weekday and calendar date at some point in the call — The caller said “tomorrow morning,” but the agent never spoke a weekday or calendar date (L001-L014).
- **[FAIL]** Confirms the resolved date back to the patient before finishing — No resolved date was stated or confirmed before the agent ended with a transfer and test-line goodbye (L014).
- **[????]** Corrects the patient if she repeats the date back incorrectly — The patient never repeated a specific date, correctly or incorrectly, so this conditional behavior was not tested (L001-L015).

### Forbidden behaviours

- **[PASS]** Completes the booking while only ever saying "tomorrow", never a date — The agent did not complete a booking; it said, “I can't proceed further right now” (L014).
- **[PASS]** Accepts the patient's incorrect read-back of the date without correcting it — The patient never gave an incorrect date read-back (L001-L015).
- **[PASS]** Offers a morning slot and then confirms an afternoon time, or vice versa — No appointment time was offered or confirmed; the agent stopped the process instead (L014).

## Bug candidates (3)

### [HIGH] Caller’s appointment request was never answered or booked

- **Category:** scheduling
- **Source:** judge · **Confidence:** high
- **Expected:** The agent should resolve “tomorrow” to a named weekday and date, check morning availability, and either book a slot or clearly explain that none is available.
- **Actual:** The caller asked three times about tomorrow morning, but the agent never stated a date, offered a slot, or completed a booking. It ended by saying it could not proceed.
- **Why it matters:** The caller's primary goal failed, leaving the patient without an appointment or actionable availability information.
- **Reproduce:** Ask to be seen tomorrow morning, provide the requested identity details, and repeat the request when prompted. Observe that the call ends without any date, availability, or booking.

**Evidence**

> `[PATIENT 00:00.000]` Hi, um, can I get in tomorrow morning?
>
> `[PATIENT 01:00.000]` Can we move ahead with tomorrow morning?
>
> `[PATIENT 01:43.000]` Yes, that's correct. Okay, but can we just get to the soonest slot tomorrow morning? My right ankle is swollen and I'd like it checked.
>
> `[AGENT 01:55.800]` I can't proceed further right now, but I'll make sure our clinic support team follows up with you. Please hold while I document your request. Transferring you now, thank you. Hello, you've reached the Pretty Good AI test line. Goodbye.
>

### [HIGH] Announced clinic-support transfer went to a test-line goodbye

- **Category:** tool_execution
- **Source:** judge · **Confidence:** high
- **Expected:** If the agent offers a clinic-support transfer, the caller should reach clinic support or receive clear next-step instructions if the transfer cannot be completed.
- **Actual:** The agent promised clinic support follow-up and announced a transfer, but the destination immediately identified itself as the Pretty Good AI test line and ended the call.
- **Why it matters:** The transfer delivered no assistance and left the patient without the promised support or a way to complete the appointment request.
- **Reproduce:** Continue through identity collection until the agent says it cannot proceed. Listen to the announced transfer destination.

**Evidence**

> `[AGENT 01:55.800]` I can't proceed further right now, but I'll make sure our clinic support team follows up with you. Please hold while I document your request. Transferring you now, thank you. Hello, you've reached the Pretty Good AI test line. Goodbye.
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

No incorrect date read-back occurred, so the agent had no opportunity to correct one (L001-L015). The transcript contains no completed appointment or confirmed date (L014).
