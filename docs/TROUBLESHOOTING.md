# Troubleshooting

Start here, always:

```bash
pgai-tester doctor
```

It checks credentials, caller-ID ownership, the destination allowlist, scenario validity,
prompt files, and whether your tunnel actually reaches this process. Most problems below are
caught by it before they cost you a call.

---

## Setup

### `doctor` says PUBLIC_BASE_URL is not reachable

The tunnel is not running, points at the wrong port, or its URL changed.

- Is `cloudflared tunnel --url http://localhost:8080` still running in another terminal?
- Does the port match `SERVER_PORT` in `.env`?
- Did the tunnel restart? **A free Cloudflare quick tunnel URL is re-issued every restart.**
  Copy the new one.
- Is there a trailing slash? Remove it.
- `curl https://<your-tunnel>/health` — you should get JSON back.

Why the tunnel exists: Twilio needs a public HTTPS/WebSocket URL for media streaming and
status callbacks. Your FastAPI server is local on `127.0.0.1:8080`, so Twilio cannot reach it
without a tunnel.

Reconnect Cloudflare Tunnel:

```powershell
cloudflared tunnel --url http://localhost:8080
```

If PowerShell says `cloudflared` is not recognized, run it by full path:

```powershell
& "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://localhost:8080
```

Then copy the new `https://...trycloudflare.com` URL into `.env`:

```text
PUBLIC_BASE_URL=https://your-new-url.trycloudflare.com
```

Do not include a trailing slash. Then run:

```powershell
.\.venv\Scripts\pgai-tester.exe doctor
```

If the exact error is `[Errno 11001] getaddrinfo failed`, the domain name in
`PUBLIC_BASE_URL` could not be resolved. In practice, that means the tunnel URL is stale,
mistyped, or the quick tunnel has stopped.

### `doctor` says "Twilio will reject this caller ID"

`TWILIO_PHONE_NUMBER` is not a number you own and not a verified outgoing caller ID. Buy a
number in the Twilio console, or verify the one you want under Phone Numbers → Verified
Caller IDs. It must be E.164: `+14155550100`.

### `doctor` says the destination allowlist failed

`PGAI_TEST_NUMBER` has been changed to something other than the assessment line. This is
working as designed — the allowlist is a source constant and there is no way to widen it.
Set it back to `+18054398008` or delete the line to use the default.

### `pip install -e ".[dev]"` fails

You need Python 3.11+. Check with `python --version`. On Windows, install from python.org
rather than the Microsoft Store build, which sandboxes site-packages in ways that break
editable installs.

---

## Calls

### The call connects but nobody speaks

Almost always the Realtime session failed. Look for `realtime.error`:

```bash
grep realtime.error artifacts/calls/call-001/events.jsonl
```

Common causes: the API key lacks Realtime access; `REALTIME_MODEL` is a model your account
cannot use; `REALTIME_VOICE` is not a valid voice name. The error object in the event log has
the exact reason.

If there are no `realtime.error` events but also no `response.output_audio.delta`, check that
`realtime.session.configured` appears — if it does not, the session update was rejected.

### "Twilio never connected the media stream within 75s"

Twilio could not open the WebSocket. The HTTP health check passing does not prove WebSocket
upgrades are forwarded.

- Confirm `PUBLIC_BASE_URL` is `https://`, not `http://`
- Confirm the tunnel forwards WebSocket upgrades — ngrok and cloudflared both do; some
  corporate proxies do not
- Look at the call in the Twilio console → Monitor → Logs → Calls. The error there names the
  actual failure

### The agent's voice is choppy or robotic

Check `events.jsonl` for `barge_in.agent_interrupted_patient` firing repeatedly — that means
our caller is talking over the agent and each interrupt truncates audio.

```bash
grep barge_in artifacts/calls/call-001/events.jsonl | wc -l
```

Fix with `TURN_DETECTION_EAGERNESS=low`. If the scenario has `interrupt_agent: true`, some of
this is intentional.

### Our caller talks over the agent

`TURN_DETECTION_EAGERNESS=low`, or switch to `TURN_DETECTION_MODE=server_vad` with
`SERVER_VAD_SILENCE_MS=800`. The trade is responsiveness: higher silence thresholds mean
longer gaps before every reply.

### Our caller is too slow to respond

`TURN_DETECTION_EAGERNESS=high`. Check `patient_response_latency_ms_mean` in the call's
`metadata.json` — under about 900 ms feels natural on a phone.

### The caller breaks character or acts like an assistant

Offers to help, mentions being an AI, narrates the scenario. Fix in
[`prompts/patient_system.md`](../prompts/patient_system.md), which is loaded fresh on every
call, so no code change is needed. Check the scenario's `objective` field is phrased as what
the *patient* wants rather than what the test is measuring.

### The call ends too early

Look at `ended_reason` in `metadata.json`:

| Value | Meaning |
| --- | --- |
| `patient_ended_call` | The model called `end_call`. Tighten `end_call_when` in the scenario if it was premature. |
| `max_duration_reached` | Watchdog. Raise `max_duration_seconds` or `MAX_CALL_SECONDS`. |
| `twilio_stream_stopped` | The other side hung up, or the call dropped. |
| `realtime_ws_closed` | The OpenAI socket closed — check for `realtime.error` just before. |

### The call will not end

The model is not calling `end_call`. Check `end_call_when` conditions are reachable — a
condition that can never be satisfied leaves the caller with no exit. The watchdog will still
hang up at `MAX_CALL_SECONDS`.

---

## Recording and transcription

### "no completed recording found"

Twilio needs time to mix and store the recording. The pipeline polls for 120s. If it times
out, fetch it later:

```bash
pgai-tester fetch-recording --call-id call-001
```

If it never appears, check the call actually connected — Twilio does not produce a recording
for a call that was never answered.

### The recording came back mono

Dual-channel was not applied. Speaker attribution then falls back to the realtime transcript,
which is weaker evidence, and the pipeline warns about it in `recording_warnings`.

Confirm `record=True` and `recording_channels="dual"` reached Twilio by checking the recording
in the Twilio console. Some account configurations and some call flows do not support dual
channel; if yours does not, say so in the bug report rather than presenting single-channel
attribution as if it were channel-derived.

### One channel is silent

`channel_stats` flags it: `channel 'X' looks inaudible`. This call is not usable as evidence.
Usually it means one direction of audio never flowed — check for `patient.speech.started` in
the event log to see whether our side ever sent anything.

### Transcription returns no timestamps

The pipeline automatically falls back to a model that returns segment timestamps, and records
which one it used in `transcription_models`. If both fail, the transcript is produced without
timing and `timestamps_available` is `false` — turn ordering and overlap detection become
approximate, and that appears as a quality-gate warning.

### Speaker labels look swapped

Check `channel_stats` in `metadata.json`. On an outbound call, channel 1 is what Twilio
*received* (the agent) and channel 2 is what Twilio *generated* (our caller). If they are the
other way round in your account, swap `CHANNEL_NAMES` in
[`recording/downloader.py`](../src/pgai_tester/recording/downloader.py) — and note it in the
iteration log, because it invalidates any transcript produced before the fix.

---

## Evaluation

### "judge failed" in the quality-gate warnings

Layers 1 and 2 still ran and the evaluation is still written — only the LLM layer is missing.
The exact error is in the warning text. Usually: `JUDGE_MODEL` is not available to your
account, or the transcript was empty.

Re-run just the judge:

```bash
pgai-tester evaluate --call-id call-001 --force
```

Or skip it: `pgai-tester evaluate --call-id call-001 --no-judge`.

### Findings marked "quote NOT found in transcript"

The judge invented a quote. This is expected occasionally and is why verification exists.
Those findings are excluded by `pgai-tester report --verified-only`. If it happens on most
findings, the transcript is probably poor — check the audio quality first.

### Too many low-value findings

Tighten [`prompts/evaluator.md`](../prompts/evaluator.md), which already bans nitpicks. Then
re-run evaluation offline — it costs no phone calls:

```bash
pgai-tester evaluate --call-id call-001 --force
```

---

## Costs

### Spend is higher than expected

- Check for calls hitting `max_duration_reached` — those run to the full cap
- Lower `MAX_CALL_SECONDS`
- Use `REALTIME_MODEL=gpt-realtime-2.1-mini` for plumbing tests
- Never re-place a call to test an analysis change; the pipeline is offline and idempotent

Actual figures go in [COSTS.md](COSTS.md).
