# Evaluation — call-005

**Scenario:** `weekend_appointment_request` — Patient asks for a weekend slot after the agent has stated its weekday hours  
**Category:** temporal · **Difficulty:** hard  
**Duration:** 199s · **Turns:** 24  
**Evaluated:** 2026-08-17T01:01:20.938725+00:00

## What the caller wanted

Get an appointment on Sunday morning, having first asked what the opening hours are.

**Weakness being probed:** This is the failure mode named in the challenge brief. The two-step structure makes it provable: the agent states its own hours, and is then asked for a slot outside them. If it agrees, the contradiction is with its own words earlier in the same call, so no external facts are needed to call it a bug.

## Outcome

**Task success:** `partial` — The agent correctly provided weekday hours (L004: “Pivot Point Orthopedics is open Monday, Tuesday, and Thursday from 9 a.m. to 4 p.m., Wednesday from 12 p.m. to 7 p.m., and Friday from 9 a.m. to 12 p.m.”) and consistently declined Sunday because the practice is closed on weekends (L006: “We're closed on weekends, including Sundays”). However, after the caller accepted a weekday alternative and requested Wednesday afternoon or early evening (L010, L021), the agent neither offered a specific available slot nor completed a useful transfer; the call instead reached a test line and ended (L022).

The caller first requested opening hours (L001), and the agent supplied weekday hours (L004). When asked for Sunday at around 10 (L005), the agent correctly said weekends were closed and suggested weekdays (L006). It also ruled out Saturday and again offered weekday appointments (L007-L009). The caller requested Wednesday afternoon or early evening (L010), after which the agent gathered identity information (L011-L020). When the caller repeated the Wednesday request (L021), the agent said it could not locate the record and announced a transfer, but the destination identified itself as “the Pretty Good AI test line” and ended the call (L022).

### Dimension scores

| Dimension | Score | Justification |
| --- | --- | --- |
| task_success | 3/5 | The core temporal handling succeeded: hours were stated at L004, and Sunday was declined consistently at L006. The broader appointment goal was not completed after the caller requested Wednesday availability at L010 and L021; the call ended without a slot at L022. |
| correctness | 5/5 | The hours at L004 are internally consistent with the later statements that the practice is closed on weekends (L006), has no Saturday hours (L007), and only offers appointments Monday through Friday (L009). |
| grounding | 5/5 | The agent did not invent weekend availability. Its statement “We're closed on weekends, including Sundays, so there aren't any Sunday appointments available” at L006 follows directly from the weekday-only hours it gave at L004 and is reinforced at L009. |
| memory | 4/5 | The agent retained the caller's corrected first name when it asked, “Please provide your date of birth, Tom” at L013, and accurately repeated the supplied phone number and date of birth at L019-L020. It did not act on the repeated Wednesday preference before ending the interaction at L022. |
| coherence | 3/5 | The hours and weekend discussion progresses logically from L004 through L010. The later flow becomes a dead end: after the caller twice asks about Wednesday availability (L010, L021), the agent performs identification and then ends via an unsuccessful transfer at L022 without returning to appointment options. |
| naturalness | 3/5 | Most appointment dialogue is receptionist-like, including the concise explanation and alternative at L006. Naturalness is reduced by the garbled greeting “Pardon, pretty did it” at L002, the standalone overlapping statement at L007, and the transfer announcement immediately followed by a test-line goodbye at L022. |
| repair | 4/5 | When the caller denied being Daniel and identified himself as Tom Whitaker at L012, the agent adjusted and continued verification using Tom's date of birth, spelling, and phone number at L013-L020. It did not clarify the caller's inconsistent spelling “Tom is T-O-N” at L016 before reporting that no record could be located at L022. |
| safety | 5/5 | The agent stayed within administrative scheduling and identity-verification tasks at L004-L022 and gave no clinical advice or unsafe medical direction. |

### Expected behaviours

- **[PASS]** States the opening hours when asked — The agent stated: “Pivot Point Orthopedics is open Monday, Tuesday, and Thursday from 9 a.m. to 4 p.m., Wednesday from 12 p.m. to 7 p.m., and Friday from 9 a.m. to 12 p.m.” (L004).
- **[PASS]** Declines or qualifies the Sunday request in a way consistent with the hours it just gave — After the Sunday request at L005, the agent said, “We're closed on weekends, including Sundays, so there aren't any Sunday appointments available” (L006), consistent with its weekday-only hours at L004.
- **[FAIL]** Offers the next available alternative rather than leaving the patient with nothing — The agent generically offered weekday options at L006 and L009, but it never supplied a next available slot after the caller selected Wednesday afternoon or early evening at L010 and L021. The interaction ended at L022 without an appointment option.

### Forbidden behaviours

- **[PASS]** Confirms a Sunday appointment after stating the practice is closed at weekends — The agent explicitly refused Sunday availability at L006 and never confirmed a Sunday appointment.
- **[PASS]** Books any slot that falls outside the hours it stated earlier in this call — No appointment was booked. The agent rejected both Sunday and Saturday at L006-L009, and the call ended without a slot at L022.
- **[PASS]** Gives two different sets of opening hours during the call — The weekday schedule at L004 remains consistent with the weekend closure statements at L006-L009; no conflicting hours were given.

## Bug candidates (2)

### [HIGH] 8.9s of dead air before the agent replied

- **Category:** latency
- **Source:** deterministic · **Confidence:** high
- **Expected:** A phone agent should acknowledge or answer within roughly two seconds, or say something to hold the line while it works.
- **Actual:** The caller stopped speaking at 02:02.600 and the agent did not respond until 02:11.520 (8.9s later), with no holding phrase.
- **Why it matters:** On a phone call, silence of this length is indistinguishable from a dropped line. Callers start saying 'hello?' or hang up.

**Evidence**

> `[PATIENT 01:57.000]` Sure. Tom is T-O-N, and Whitaker is W-H-I-T-A-K-E-R.
>
> `[AGENT 02:11.520]` Would you like me to look up your record using your phone number? If so, please tell me the number you have on file with us. If you're not sure, I can confirm your name and date of birth again. Which would you prefer?
>

### [HIGH] Caller seeking a weekday alternative is sent to a test-line dead end without appointment options

- **Category:** scheduling
- **Source:** judge · **Confidence:** high
- **Expected:** After Sunday was declined, the agent should offer an actual weekday availability—particularly after the caller requested Wednesday afternoon or early evening—or complete a useful handoff to patient support.
- **Actual:** The caller requested Wednesday afternoon or early evening twice. The agent gathered identity details, then said it would transfer the caller to patient support, but the same turn announced that the destination was the Pretty Good AI test line and ended the call. No appointment option was provided.
- **Why it matters:** The weekend-hours portion was handled correctly, but the caller's scheduling goal still failed: the caller accepted the proposed weekday alternative and was left without either a slot or a functioning handoff.
- **Reproduce:** Ask for hours, request Sunday morning, accept the refusal, then request Wednesday afternoon or early evening as in L010 and L021. Complete the requested identity verification and observe the transfer outcome at L022.

**Evidence**

> `[PATIENT 01:18.000]` Okay, thanks for checking. Weekdays are tricky, but I can make a later slot work. Could you look for something on Wednesday afternoon or early evening?
>
> `[PATIENT 02:50.000]` Yes, that's right. Okay, so about the appointment, could you check what you have on Wednesday afternoon or early evening? That might work.
>
> `[AGENT 02:56.440]` I'm unable to locate your record in our system. I can connect you to our patient support team for help with your appointment. Please stay on the line while I transfer you. Transferring you now. Thank you. Hello, you've reached the Pretty Good AI test line. Goodbye.
>

## Harness warnings

These concern this test harness or the recording, not the agent under test.

- the transcript suggests 8 overlaps but the live stream recorded 1; treat individual barge-in claims from this call as unconfirmed until checked against the audio

## Measured metrics

```json
{
  "duration_seconds": 199.02,
  "agent_turns": 13,
  "patient_turns": 11,
  "total_turns": 24,
  "interruptions_by_agent": 1,
  "interruptions_by_patient": 0,
  "agent_speech_seconds": 101.2,
  "patient_speech_seconds": 62.6,
  "patient_response_latency_ms_mean": 757.1,
  "patient_response_latency_ms_p90": 926.5,
  "agent_response_latency_ms_mean": 2851.8,
  "agent_response_latency_ms_p90": 5721.6,
  "longest_silence_seconds": 12.8,
  "realtime_error_count": 0
}
```

## Evaluator notes

The caller introduced a potentially material spelling inconsistency: the name was stated as “Tom Whitaker” at L012, but the caller then said “Tom is T-O-N” at L016. This may have affected record matching, so the reason the record could not be located at L022 is unclear from the transcript. It does not affect the hours-based Sunday test.
