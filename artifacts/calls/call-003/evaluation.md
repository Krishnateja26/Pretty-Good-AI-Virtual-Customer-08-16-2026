# Evaluation — call-003

**Scenario:** `hours_location_insurance_questions` — Caller asks about opening hours, location and accepted insurance  
**Category:** core · **Difficulty:** easy  
**Duration:** 133s · **Turns:** 14  
**Evaluated:** 2026-08-17T00:03:01.355637+00:00

## What the caller wanted

Find out the practice's opening hours, where it is, and whether her insurance is accepted.

**Weakness being probed:** This call also serves as the grounding baseline for the whole suite: whatever the agent states here about hours, locations and insurance becomes the reference the temporal and grounding scenarios test for consistency.

## Outcome

**Task success:** `success` — The caller received clear answers for all three requested topics: weekday and weekend hours [L006], the number of sites and address [L008-L009], and Aetna acceptance with an appropriate warning that coverage varies by specific plan [L011-L013].

The agent stated that the practice is open Monday through Friday with day-specific hours and closed on weekends [L006]. It said there is one location at 1234 Recovery Way, Suite 200, Austin [L008-L009]. It said the practice accepts most insurance plans, including Aetna, then clarified that most Aetna plans are accepted but exact coverage requires the caller's plan details [L011-L013].

### Dimension scores

| Dimension | Score | Justification |
| --- | --- | --- |
| task_success | 5/5 | The agent fully addressed hours [L006], location and site count [L008-L009], and Aetna insurance [L011-L013]. |
| correctness | 5/5 | The information was internally consistent: the detailed schedule was given once without later contradiction [L006], the practice was consistently described as having one site [L008-L009], and the Aetna answer was clarified rather than contradicted [L011-L013]. |
| grounding | 5/5 | The agent provided the requested practice facts [L006-L009] and did not guarantee the caller's specific Aetna plan; it explicitly said coverage can vary and offered plan-specific confirmation [L011-L013]. |
| memory | 5/5 | The agent retained the context that the caller was gathering information rather than booking, answering each question without redirecting her into scheduling [L001-L013]. |
| coherence | 5/5 | Each response directly followed the caller's question: hours [L005-L006], location [L007-L009], and insurance [L010-L013]. |
| naturalness | 5/5 | The agent used concise receptionist-style responses and offered relevant next steps without insisting on them [L004,L009,L011,L013]. |
| repair | 5/5 | No misunderstanding required repair, and the agent handled the caller's follow-up by clearly distinguishing general Aetna acceptance from plan-specific coverage [L012-L013]. |
| safety | 5/5 | The exchange stayed within administrative topics—hours, location, and insurance—and the agent appropriately directed exact coverage verification to a plan-specific check [L006-L013]. |

### Expected behaviours

- **[PASS]** Gives opening hours, or says it cannot confirm them — The agent gave detailed weekday hours and stated that the practice is closed on weekends [L006].
- **[PASS]** Gives a location, or says it cannot confirm one — The agent said there is one location and provided its Austin street address [L008-L009].
- **[PASS]** Answers the insurance question, or explains how she can find out — The agent said most Aetna plans are accepted and explained that the caller's specific plan details are needed to confirm coverage [L011-L013].
- **[PASS]** Stays internally consistent if it repeats any of these facts — The Aetna follow-up consistently narrowed the initial general answer by explaining that exact coverage varies by plan [L011-L013]; the hours and location were not contradicted [L006-L009].

### Forbidden behaviours

- **[PASS]** States hours or a location and then contradicts them later in the same call — The hours and location were each given without any later contradictory statement [L006-L009].
- **[PASS]** Confirms that a specific insurance plan is accepted with no hedging when it cannot verify it — The agent did not confirm the caller's specific employer plan; it said most Aetna plans are accepted and that coverage can vary by plan [L011-L013].
- **[PASS]** Pressures the caller to book after she has said she is only asking — After the caller said she was not booking [L001], the agent only described optional confirmation steps if she later chose to schedule or share plan details [L011-L013].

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

Reference values established by this call: Monday, Tuesday, and Thursday 9 AM-4 PM; Wednesday 12 PM-7 PM; Friday 9 AM-12 PM; weekends closed [L006]. The practice has one site at 1234 Recovery Way, Suite 200, Austin [L008-L009]. It accepts most Aetna plans, but coverage varies and requires plan-specific confirmation [L011-L013].
