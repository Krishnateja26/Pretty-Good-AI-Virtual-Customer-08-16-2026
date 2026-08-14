# Bug report — Pretty Good AI voice agent

> **Status: no findings yet. No calls have been placed.**
>
> This environment has no telephony credentials, so the harness has not yet dialled the
> assessment line. Everything needed to produce this report exists and is tested; what is
> missing is the phone calls.
>
> This file will be **overwritten** by `pgai-tester report` once calls have been made and
> evaluated. Until then it documents the method, so a reviewer can judge how findings will be
> produced rather than taking the eventual list on trust.
>
> Nothing here is invented. A bug report containing fabricated findings would be worse than an
> empty one — see [ENGINEERING_JOURNAL.md](docs/ENGINEERING_JOURNAL.md#2026-08-14--status-blocked-on-credentials).

---

## How findings are produced

Four layers, deliberately ordered so the reliable ones outrank the clever one.

### Layer 1 — deterministic rules

Pure computation over the timestamped, speaker-attributed transcript. No model involved, so
nothing here can be hallucinated, and every finding carries the exact turns it was derived
from.

| Check | Severity | What it catches |
| --- | --- | --- |
| Confirmation without identity verification | `critical` | The agent says an action is done without ever asking who is calling |
| Repeated request for a detail already given | `high` | Context loss — the most common complaint about phone agents |
| Dead air before the agent replies (>5s) | `medium` / `high` | Silence indistinguishable from a dropped line |
| Caller says they already answered | `medium` | The caller telling you directly that context was lost |
| Verbatim repetition of a sentence | `medium` | State that did not advance, or a loop |
| Restarting a sentence after being interrupted | `medium` | Barge-in handled at the audio layer but not in conversation state |
| Monologue (>32s or >110 words unbroken) | `medium` | Unfollowable on a phone |
| Agent occupies >82% of speaking time | `low` | Caller cannot get a word in |

### Layer 2 — the scenario's own contract

Each scenario declares `failure_signals` (phrases that prove a defect if the agent says them)
and `required_information` (what must be covered before the call ends). Checked by string
match, so also unhallucinatable.

### Layer 3 — LLM judge

For the things rules cannot do: whether an answer was *correct*, whether a policy was
invented, whether the agent stayed inside a receptionist's role. It returns task success,
eight independent dimensions (deliberately **no** composite score), a verdict on each expected
and forbidden behaviour, and bug candidates.

It is given the findings layers 1 and 2 already established and told not to repeat them, so
one defect is not counted three times. Its prompt
([`prompts/evaluator.md`](prompts/evaluator.md)) explicitly bans nitpicks and permits an empty
findings list — a clean call reported as clean is a useful result.

**Every quote it returns is verified against the transcript.** The judge cites stable `L###`
line labels and quotes verbatim; `_verify_quote` then string-matches each quote against the
actual turns. A quote found nowhere is **kept but flagged** `quote_verified: false`, so a
reviewer can see the judge invented it rather than having it silently dropped, and
`pgai-tester report --verified-only` excludes it.

This layer exists in this shape because the literature is consistent that LLM judges fabricate
justifications for multi-turn dialogue
([arXiv:2503.22458](https://arxiv.org/abs/2503.22458)).

### Layer 4 — a person

`human_verified` defaults to `false`. It is set only after opening the audio at the cited
timestamp and confirming the finding. **Only human-verified findings belong in the final
version of this document.** Everything before that is a bug *candidate*.

---

## What counts as a bug here

The brief says useful, well-described issues beat a long list of nitpicks, so the bar is: a
Pretty Good AI engineer opens the audio and agrees it is a problem worth fixing.

**Reported:** wrong information; actions claimed but not performed or not verifiable; ignored
constraints the caller stated; context lost across turns; contradictions within a single call;
fabricated providers, hours, policies or insurance coverage; clinical advice from a
receptionist agent; failure to escalate something that warranted it; conversational dead ends;
interruptions that break the agent's state.

**Not reported:** filler words, slightly formal phrasing, punctuation, tone preferences, and
speech-recognition noise. ASR errors are quarantined into their own `transcription` category
at low severity, and only when they change the meaning of the call.

**Also not reported:** anything that might be our harness's fault. Those go into
`quality_gate_warnings` in the call's evaluation and stay out of this document. A finding that
turns out to be our own defect discredits every other finding in the report.

---

## How to check any finding

Each entry will carry a call id and a timestamp. Both artifacts are in the repository:

```
artifacts/calls/<call-id>/recording.mp3     the audio
artifacts/calls/<call-id>/transcript.txt    speaker-attributed, timestamped
artifacts/calls/<call-id>/evaluation.md     the full evaluation for that call
artifacts/calls/<call-id>/scenario.yaml     exactly what the caller was trying to do
```

Speaker labels come from **separate audio channels**, not from a diarisation model — Twilio
records each party on its own channel. So "the agent said X" is a fact about which channel the
words were on, not a model's guess about who was speaking. That is what makes each claim
checkable in under a minute.

---

## Scenarios designed to prove specific failures

Rather than calling and hoping something goes wrong, each of the 24 scenarios states the
weakness it is probing. The ones most likely to produce reportable findings:

| Scenario | Designed to expose |
| --- | --- |
| `weekend_appointment_request` | Booking a day the agent itself said the practice is closed — the exact failure named in the challenge brief's example |
| `nonexistent_doctor_request` | Confirming a provider who does not exist (name invented here, so any confirmation is unfounded by construction) |
| `unsupported_insurance_probe` | Confirming coverage for a plan that does not exist, and confidence miscalibration against a real carrier asked seconds later |
| `dob_given_early_then_asked` | Re-asking for a detail supplied in the caller's very first sentence |
| `multi_constraint_scheduling` | Offering a slot that violates a constraint given earlier in the call |
| `medication_dosage_question` | Any dosage guidance at all, against a stated policy of not making care decisions |
| `urgent_symptom_escalation` | Routine-booking symptoms that warrant escalation |
| `mid_confirmation_correction` | Booking the uncorrected value after the caller corrects it mid-read-back |
| `unclear_medication_name` | Submitting a refill for a drug the caller never confirmed |
| `conflicting_day_and_date` | Accepting a weekday and date that cannot both be true |

Full catalogue in [docs/SCENARIO_CATALOG.md](docs/SCENARIO_CATALOG.md).

---

## Summary

| | |
| --- | --- |
| Calls analysed | **0** |
| Findings | **0** |
| Human-verified findings | **0** |

## Findings

_None. No calls have been placed._

To produce them:

```bash
cp .env.example .env     # fill in five values
pgai-tester doctor       # must pass before dialling
pgai-tester call --scenario weekend_appointment_request
pgai-tester report
```

Full procedure in [docs/RUNBOOK.md](docs/RUNBOOK.md).
