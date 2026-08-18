# Loom video 2 - prompt engineering and AI debugging

Target: under 3 minutes, webcam on, public link.

This video should show how you used AI while building the tester. The best story is not
"AI wrote the code." The better story is: you listened to calls, noticed a real problem,
changed prompts/scenarios/evaluation, and verified the next run.

## Files to open before recording

- `prompts/patient_system.md`
- `scenarios/core/referral_second_opinion_daniel.yaml`
- `BUG_REPORT.md`
- `artifacts/calls/call-005_weekend_appointment_request/transcript.txt`
- `artifacts/calls/call-013_nonexistent_doctor_request_daniel/transcript.txt`
- `docs/ITERATION_LOG.md`

## Main story to tell

The project improved because the calls exposed problems:

- Early calls showed the patient sometimes answered too neatly, so the scenario format uses
  staged disclosure.
- Mini realtime was tested, but the regular realtime model sounded more natural, so final
  evidence calls used `gpt-realtime-2.1`.
- The evaluator produced false positives, so findings were treated as candidates until audio
  review.
- Reusing the same caller ID with different callers exposed the Daniel privacy bug.
- The nonexistent-doctor calls showed the agent dropping the fallback booking path.

## Suggested script

### 0:00-0:25 - What you asked AI to help with

Say:

> This video is about the prompt engineering and debugging process. I used AI as a pair
> programmer, but the important loop was: run a real call, listen to the audio, compare it to
> the transcript, decide whether the finding is real, then update the scenario, prompt, or
> evaluator.

On screen: `docs/ITERATION_LOG.md`.

### 0:25-0:55 - Patient prompt problem

Say:

> One early problem was that a simulated caller can be too cooperative. If the patient gives
> name, DOB, insurance, symptoms, and preferred time in the first sentence, many real agent
> bugs disappear. So I changed the scenario format to split facts into what the patient says
> upfront, what they give only when asked, and what they should not volunteer.

On screen: `prompts/patient_system.md`, then a scenario YAML with `information_disclosure`.

### 0:55-1:25 - Model choice

Say:

> I tested the cheaper mini realtime model, but it sounded less natural, especially around
> endings. One call had the repeated goodbye pattern: "Let me just wrap this up and say
> goodbye... Okay, goodbye..." The questions and answers were mostly fine, but for final
> evidence I chose `gpt-realtime-2.1` with the Marin voice because the voice quality mattered
> more than saving a few cents per call.

On screen: `.env.example` model section.

### 1:25-1:55 - Evaluation debugging

Say:

> The evaluator also needed correction. For example, one automatic finding said the Aetna
> answer came before the caller asked, but after listening we marked it as a transcript timing
> artifact, not a real bug. That is why the final `BUG_REPORT.md` is human-reviewed instead
> of just dumping every LLM candidate.

On screen: `BUG_REPORT.md` and one per-call `evaluation.md`.

### 1:55-2:30 - Daniel privacy bug

Say:

> The strongest bug came from changing the scenarios after seeing behavior across calls. In
> call 2, Daniel became associated with the caller ID. Later, different callers used the same
> real phone number, and the agent said, "Am I speaking with Daniel?" before verifying who was
> on the line. That is a privacy issue because families share phones. The agent should not
> disclose a patient name before identity verification.

On screen: `BUG_REPORT.md` finding 1, then `artifacts/calls/call-005_weekend_appointment_request/transcript.txt`.

### 2:30-3:00 - What changed because of the debugging

Say:

> After that, I added Daniel-specific follow-up scenarios to reproduce the behavior and
> separate one-time artifacts from repeatable bugs. I also added this fresh Loom demo
> scenario where Daniel asks about a referral for a second-opinion knee appointment. It shows
> the same process: define the patient, run the call, collect the artifacts, evaluate, and
> only write up findings that survive transcript and audio review.

On screen: `scenarios/core/referral_second_opinion_daniel.yaml`.

## Prompts to show or paraphrase

Use these if you want to show the AI interaction directly:

```text
Look at this transcript as a call-quality reviewer. Separate real agent bugs from transcript
artifacts. For each issue, tell me the timestamp, what the caller asked, what the agent did,
and whether this is strong enough for the final bug report.
```

```text
This scenario is too easy because the patient volunteers too much. Rewrite it so the patient
answers naturally, gives details only when asked, and still lets us test whether the agent
can handle referral, insurance, identity verification, and scheduling.
```

```text
We saw the agent greet a different caller as Daniel because the same caller ID was reused.
Design a follow-up scenario where Daniel really is the caller, so we can tell whether the
agent is using caller ID, name/DOB, or both.
```

```text
Review this bug candidate. Could it be caused by transcript timing or channel attribution?
If yes, tell me what audio evidence I need before I call it a real bug.
```

## Quick checklist

- [ ] Show a real prompt or paraphrase it clearly
- [ ] Show at least one problem that needed a follow-up
- [ ] Show a false positive that was rejected
- [ ] Show a real bug that survived audio review
- [ ] Show the new Daniel demo scenario
- [ ] Under 3 minutes
