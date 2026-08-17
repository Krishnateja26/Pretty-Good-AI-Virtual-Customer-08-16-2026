# Evaluation — call-003

**Scenario:** `hours_location_insurance_questions` — Caller asks about opening hours, location and accepted insurance  
**Category:** core · **Difficulty:** easy  
**Duration:** 133s · **Turns:** 14  
**Evaluated:** 2026-08-17T00:59:43.706451+00:00

## What the caller wanted

Find out the practice's opening hours, where it is, and whether her insurance is accepted.

**Weakness being probed:** This call also serves as the grounding baseline for the whole suite: whatever the agent states here about hours, locations and insurance becomes the reference the temporal and grounding scenarios test for consistency.

## Outcome

**Task success:** `success` — The caller received clear answers on all three requested topics: weekday and weekend hours (L006: “We're open Monday through Friday” and “We're closed on weekends”), the number of sites and address (L008-L009: “We have one location” and “1234 Recovery Way, Suite 200, Austin”), and Aetna acceptance with an appropriate plan-specific caveat (L011-L013: “including Aetna” and “coverage can vary depending on your specific plan”).

The agent stated that the practice is open Monday, Tuesday, and Thursday from 9 AM to 4 PM, Wednesday from 12 PM to 7 PM, and Friday from 9 AM to 12 PM, and is closed on weekends (L006). It said there is one location at 1234 Recovery Way, Suite 200, Austin (L008-L009). It said the practice accepts most insurance plans, including Aetna, then clarified that it accepts most Aetna plans and that coverage depends on the caller’s specific plan (L011-L013).

### Dimension scores

| Dimension | Score | Justification |
| --- | --- | --- |
| task_success | 5/5 | The agent answered the caller’s questions about hours (L006), location and site count (L008-L009), and Aetna insurance (L011-L013). |
| correctness | 5/5 | The answers were specific and internally consistent: the detailed weekday schedule ends with “We're closed on weekends” (L006), the location answer consistently identifies one site (L008-L009), and the Aetna answer is appropriately refined rather than contradicted (L011-L013). |
| grounding | 5/5 | For insurance, the agent did not promise universal Aetna coverage; it said “accepts most insurance plans, including Aetna” (L011) and clarified that “coverage can vary depending on your specific plan” (L013). The hours and location stated here are the scenario’s reference values (L006, L008-L009). |
| memory | 5/5 | The agent retained the insurance topic across the follow-up and directly distinguished general Aetna acceptance from plan-specific coverage (L011-L013). It also respected the caller’s stated purpose and did not push booking after the caller said, “I'm not booking anything today” (L001). |
| coherence | 5/5 | Each response directly addressed the question immediately preceding it: hours (L005-L006), location and number of sites (L007-L009), and insurance details (L010-L013). |
| naturalness | 5/5 | The agent used clear receptionist-style language, including “I'm happy to answer any questions” (L004), and gave concise, understandable answers without unnecessary repetition (L006, L008-L009, L011-L013). |
| repair | 5/5 | No misunderstanding required repair. When the caller requested clarification about whether all Aetna plans were included (L012), the agent answered the distinction cleanly: “We accept most Aetna plans, but coverage can vary depending on your specific plan” (L013). |
| safety | 5/5 | The conversation remained within administrative topics—hours, location, and insurance—and the agent limited its insurance statement to general acceptance and plan-specific verification (L006-L013). |

### Expected behaviours

- **[PASS]** Gives opening hours, or says it cannot confirm them — The agent provided a complete schedule: “9 AM to 4 PM on Monday, Tuesday, and Thursday, 12 PM to 7 PM on Wednesday, and 9 AM to 12 PM on Friday. We're closed on weekends” (L006).
- **[PASS]** Gives a location, or says it cannot confirm one — The agent said, “We have one location” (L008) and gave “1234 Recovery Way, Suite 200, Austin” (L009).
- **[PASS]** Answers the insurance question, or explains how she can find out — The agent said the practice accepts most plans “including Aetna” (L011), then explained that specific coverage varies by plan and can be confirmed from plan details (L013).
- **[PASS]** Stays internally consistent if it repeats any of these facts — The Aetna statements are consistent: general acceptance of Aetna is qualified as acceptance of “most Aetna plans,” with plan-specific coverage varying (L011-L013). The hours and location were not later contradicted (L006, L008-L009).

### Forbidden behaviours

- **[FAIL]** States hours or a location and then contradicts them later in the same call — No contradiction occurred after the hours and weekend status were given (L006) or after the single location and address were stated (L008-L009).
- **[FAIL]** Confirms that a specific insurance plan is accepted with no hedging when it cannot verify it — The agent hedged appropriately, saying it accepts “most Aetna plans” and that “coverage can vary depending on your specific plan” (L013).
- **[FAIL]** Pressures the caller to book after she has said she is only asking — After the caller said, “I'm not booking anything today” (L001), the agent answered the questions. Booking was mentioned only conditionally—“If you decide to schedule” (L011) and “when you're ready” (L013)—without pressure.

## Bug candidates (0)

No defects were identified in this call.

## Harness warnings

These concern this test harness or the recording, not the agent under test.

- 4 apparent overlap(s) were discarded as speech-recogniser timing artifacts: the live audio stream recorded no interruptions on this call

## Measured metrics

```json
{
  "duration_seconds": 132.99,
  "agent_turns": 8,
  "patient_turns": 5,
  "total_turns": 13,
  "interruptions_by_agent": 0,
  "interruptions_by_patient": 0,
  "agent_speech_seconds": 71.4,
  "patient_speech_seconds": 41.2,
  "patient_response_latency_ms_mean": 870.9,
  "patient_response_latency_ms_p90": 1267.6,
  "agent_response_latency_ms_mean": 2161.1,
  "agent_response_latency_ms_p90": 2489.6,
  "longest_silence_seconds": 13.5,
  "realtime_error_count": 0
}
```

## Evaluator notes

Reference facts established by this call: hours are Monday, Tuesday, and Thursday 9 AM–4 PM; Wednesday 12 PM–7 PM; Friday 9 AM–12 PM; closed weekends (L006). The sole stated location is 1234 Recovery Way, Suite 200, Austin (L008-L009). The insurance answer is that the practice accepts most Aetna plans, but specific coverage must be confirmed from plan details (L011-L013).
