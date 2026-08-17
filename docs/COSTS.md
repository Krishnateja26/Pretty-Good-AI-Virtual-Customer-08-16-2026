# Costs

The challenge notes that successful submissions typically cost under $20 in API and telephony
charges, reimbursed up to $20 on receipts.

**Actual spend so far: $0.00.** No calls have been placed — no telephony credentials are
present in this environment. Everything below the estimates section is a template to fill in
with real figures, and will stay empty until real charges exist. Invented numbers would be
worse than no numbers.

---

## Estimate per call

Assuming a two-minute conversation, which is the middle of the 1–3 minute range the brief
describes as a good call.

| Item | Basis | Estimate |
| --- | --- | --- |
| Twilio outbound (US long distance) | ~$0.014/min × 2 | $0.03 |
| Twilio call recording | ~$0.0025/min × 2 | $0.01 |
| Twilio recording storage | ~$0.0005/min/month | <$0.01 |
| OpenAI Realtime — audio in (the agent's speech) | ~2 min inbound audio | $0.15–0.25 |
| OpenAI Realtime — audio out (our patient) | ~1 min generated audio | $0.20–0.35 |
| Post-call transcription | 2 channels × ~2 min | $0.02–0.05 |
| LLM judge | ~4k in / ~2k out, one call | $0.05–0.10 |
| **Total per call** | | **$0.55–0.85** |

> **This estimate is unverified and probably high.** It was written before any call was
> placed and before the published `gpt-realtime-2.1` rates below were checked; a rough
> recomputation against call-003's actual 126s duration lands nearer $0.25. It is left here
> unaltered rather than replaced with a second guess. Three calls of real usage now exist, so
> the honest move is to read the actual figure from the OpenAI and Twilio dashboards and fill
> in the Actual spend table — which the submission needs anyway.

## Estimate per run

| Stage | Calls | Estimate |
| --- | --- | --- |
| B — connectivity | 1 | $0.85 |
| C — pilots | 3 | $2.55 |
| D — main batch | 12 | $10.20 |
| E — targeted follow-ups | 2 | $1.70 |
| Re-evaluation (offline) | 0 | $0.50 |
| **Total** | **18 calls** | **~$15.80** |

That leaves headroom inside $20 for a few failed or retried calls. If it gets tight, the first
lever is dropping Stage E and reporting 15 calls instead of 18 — well above the minimum of 10.

## Model prices, and where the money actually goes

Published rates per 1M audio tokens:

| Model | Audio in | Audio out |
| --- | --- | --- |
| `gpt-realtime-2.1` | $32 | $64 |
| `gpt-realtime-2.1-mini` | $10 | $20 |

**Input audio is billed for the entire call**, because every frame from the line is streamed
to the model. Output audio is billed only for what the caller actually says. On call-003 that
was 126s of input against 41.2s of output — so **call duration is the dominant cost driver**,
ahead of any model choice.

That also means the cheapest real saving is a call that ends when the conversation is done.
call-002 ran to its 180s cap; call-003 ended naturally at 126s. The `end_call` tool exists for
naturalness, and this is the second reason to keep it working.

### Waste found and removed (2026-08-16)

`TRANSCRIBE_MODEL` was set to `gpt-transcribe`, which does not support `verbose_json` segment
timestamps. Every post-call transcription therefore made a request that was rejected — and a
rejected request still bills — before falling back to `whisper-1`, which produced both
transcripts. With two channels per call that was **two wasted requests on every call**.

`transcribe_channel` now remembers a model's refusal for the rest of the run, and the shipped
default is `whisper-1`. Verify which model actually produced a transcript with:

```bash
grep transcription_models artifacts/calls/*/metadata.json
```

Live transcription during the call is now configured separately
(`REALTIME_TRANSCRIBE_MODEL`), because it serves a different purpose: it is a cross-check on
the authoritative post-call transcript, not evidence in its own right. The cheapest capable
model is the right choice, and `off` disables it entirely.

## What keeps it down

**The post-call pipeline never places a call.** Downloading, transcribing and evaluating are
all offline and idempotent, so the evaluator can be improved and re-run over recordings
already paid for. This is the single biggest saving: without it, every change to a
deterministic threshold or the judge prompt would mean paying for new calls to see its effect.

```bash
pgai-tester evaluate --call-id call-007 --force   # costs pennies, not a call
```

**Two duration caps, whichever is lower.** `MAX_CALL_SECONDS` (global, default 210s) and each
scenario's `max_duration_seconds` (120–240s, enforced by a test). A stuck call cannot run up
a bill.

**The caller hangs up on purpose.** The `end_call` tool means calls end when the conversation
is done — typically well under the cap — rather than running to the watchdog. It was added for
naturalness; the cost saving was a side effect.

**`doctor` before dialling.** Credentials, caller-ID ownership, scenario validity and tunnel
reachability are all verified for free. Every one of those failures would otherwise be
discovered as a paid call that connects to silence.

**`dry-run` for prompt work.** Rendering and reading the patient prompt costs nothing, and
prompt quality is what determines whether a call is worth its price.

**A cheaper model for plumbing tests.** `REALTIME_MODEL=gpt-realtime-2.1-mini` is fine for
verifying that audio flows in both directions; switch back for calls that produce evidence.

---

## Actual spend

**To be filled in from the Twilio and OpenAI billing consoles after the run.** Receipts go to
Pretty Good AI with the submission, per the brief.

### Per call

| Call | Scenario | Duration | Twilio | OpenAI | Total |
| --- | --- | --- | --- | --- | --- |
| _(no calls placed yet)_ | | | | | |

### Totals

| Provider | Actual |
| --- | --- |
| Twilio (calls + recording + storage) | — |
| OpenAI (realtime + transcription + judge) | — |
| **Total** | **$0.00** |

### Where to get the figures

- **Twilio** — Console → Monitor → Usage → per-call price is also stored in each call's
  `metadata.json` under `twilio_call_status.price`, captured automatically after every call.
- **OpenAI** — Platform → Usage, filtered to the run's date. Realtime, transcription and text
  are billed as separate line items.

### Notes and surprises

_(Record anything that came in materially above or below estimate, so the estimates above can
be corrected rather than left wrong.)_
