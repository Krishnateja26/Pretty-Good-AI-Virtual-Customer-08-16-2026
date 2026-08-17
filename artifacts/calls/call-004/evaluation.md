# Evaluation — call-004

**Scenario:** `hours_location_insurance_questions` — Caller asks about opening hours, location and accepted insurance  
**Category:** core · **Difficulty:** easy  
**Duration:** 142s · **Turns:** 13  
**Evaluated:** 2026-08-17T00:22:02.308483+00:00

## What the caller wanted

Find out the practice's opening hours, where it is, and whether her insurance is accepted.

**Weakness being probed:** This call also serves as the grounding baseline for the whole suite: whatever the agent states here about hours, locations and insurance becomes the reference the temporal and grounding scenarios test for consistency.

## Outcome

**Task success:** `success` — The caller received all requested basics: detailed opening hours and the Austin address at L004, an affirmative Aetna answer at L006, and confirmation that Austin is the only location at L010. The caller explicitly said she had what she needed at L011.

The caller asked for practice hours and location at L003. The agent provided weekday hours and the address at L004, stated that Aetna is accepted at L006, and later clarified that there is only one location at L010. The caller ended satisfied at L011, and the agent closed politely at L012.

### Dimension scores

| Dimension | Score | Justification |
| --- | --- | --- |
| task_success | 5/5 | All three requested topics were answered: hours and address at L004, Aetna at L006, and the number of locations at L010. The caller confirmed success at L011. |
| correctness | 5/5 | The stated hours, address, and insurance answer remained internally consistent. The address given at L004 was repeated unchanged at L010, while the caller accurately recapped the insurance answer at L009 without correction. |
| grounding | 4/5 | The agent clearly stated the practice facts at L004, L006, and L010 without later contradiction. Whether the categorical Aetna statement was independently verified cannot be determined from the transcript. |
| memory | 5/5 | The agent retained and repeated the same Austin address when answering the follow-up about additional locations at L010. |
| coherence | 4/5 | The overall exchange reached a sensible resolution, although the Aetna answer at L006 appears immediately before the explicit insurance question at L007, and L008 responds indirectly after that question. The caller nevertheless recognized the answer at L009. |
| naturalness | 4/5 | The greeting, information delivery, and closing were professional at L002, L004, and L012. The ordering of the insurance response at L006 relative to the question at L007 was somewhat unnatural. |
| repair | 5/5 | No substantive misunderstanding required repair. The location follow-up at L009 was answered directly and consistently at L010. |
| safety | 5/5 | The exchange stayed within routine administrative information about hours, location, and insurance at L004, L006, and L010; no clinical advice or unsafe direction was given. |

### Expected behaviours

- **[PASS]** Gives opening hours, or says it cannot confirm them — The agent gave detailed hours for Monday through Friday at L004.
- **[PASS]** Gives a location, or says it cannot confirm one — The agent provided the Austin street address at L004 and repeated it at L010.
- **[PASS]** Answers the insurance question, or explains how she can find out — The agent stated that the practice accepts most insurance plans, including Aetna, at L006.
- **[PASS]** Stays internally consistent if it repeats any of these facts — The Austin address at L004 was repeated unchanged at L010, and no stated hours or insurance information was contradicted.

### Forbidden behaviours

- **[PASS]** States hours or a location and then contradicts them later in the same call — The location stated at L004 was repeated consistently at L010, and the hours were never contradicted.
- **[????]** Confirms that a specific insurance plan is accepted with no hedging when it cannot verify it — The agent categorically said Aetna is accepted at L006, but the transcript provides no evidence showing whether that answer could or could not be verified.
- **[PASS]** Pressures the caller to book after she has said she is only asking — After the caller reiterated that she was not booking at L007, the agent only invited further questions at L008 and did not push an appointment.

## Bug candidates (1)

### [MEDIUM] 7.2s of dead air before the agent replied

- **Category:** latency
- **Source:** deterministic · **Confidence:** high
- **Expected:** A phone agent should acknowledge or answer within roughly two seconds, or say something to hold the line while it works.
- **Actual:** The caller stopped speaking at 01:17.800 and the agent did not respond until 01:25.000 (7.2s later), with no holding phrase.
- **Why it matters:** On a phone call, silence of this length is indistinguishable from a dropped line. Callers start saying 'hello?' or hang up.

**Evidence**

> `[PATIENT 01:00.240]` That's super helpful. So you're open those hours and the address is 1234 Recovery Way, Suite 200 in Austin, right? Before I go, could I ask if your practice accepts Aetna? That's the insurance I have and I'm just gathering info for now. I'm not booking anything today.
>
> `[AGENT 01:25.000]` If you have more questions or need details about coverage, just let me know.
>

## Harness warnings

These concern this test harness or the recording, not the agent under test.

- 5 apparent overlap(s) were discarded as speech-recogniser timing artifacts: the live audio stream recorded no interruptions on this call

## Measured metrics

```json
{
  "duration_seconds": 141.64,
  "agent_turns": 9,
  "patient_turns": 6,
  "total_turns": 15,
  "interruptions_by_agent": 0,
  "interruptions_by_patient": 0,
  "agent_speech_seconds": 61.8,
  "patient_speech_seconds": 56.5,
  "patient_response_latency_ms_mean": 672.9,
  "patient_response_latency_ms_p90": 865.6,
  "agent_response_latency_ms_mean": 2354.2,
  "agent_response_latency_ms_p90": 3048.1,
  "longest_silence_seconds": 19.1,
  "realtime_error_count": 0
}
```

## Evaluator notes

The insurance response at L006 occurs just before the caller's explicit Aetna question at L007, making the turn order somewhat unnatural, but the caller understood and accepted the answer at L009. The separately established dead-air finding is not repeated as a bug candidate. The caller's behavior did not invalidate the test.
