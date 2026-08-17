# Runbook

Operating procedure for a call run. Follow it in order; each stage is a gate on the next.

## Before you start

You need: a Twilio account with a purchased phone number, an OpenAI API key with Realtime
access, and a public tunnel. Budget roughly **$0.55–0.85 per two-minute call**
([COSTS.md](COSTS.md)).

```bash
pip install -e ".[dev]"
cp .env.example .env        # fill in the five required values
```

Start the tunnel in a second terminal and leave it running. Cloudflare Tunnel is needed
because Twilio has to reach the FastAPI server running on your laptop. The local app listens
on port 8080; Cloudflare gives that local port a temporary public HTTPS URL.

```bash
cloudflared tunnel --url http://localhost:8080
```

Copy the `https://...trycloudflare.com` URL into `PUBLIC_BASE_URL` — no trailing slash.
**A free Cloudflare quick tunnel URL changes every restart**, so re-copy it whenever you
restart the tunnel. This is the single most common cause of a failed run.

If PowerShell cannot find `cloudflared`, use the installed executable path:

```powershell
& "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://localhost:8080
```

If `doctor` later shows `Tunnel reachability FAIL` or `[Errno 11001] getaddrinfo failed`,
the URL in `.env` is probably stale or misspelled. Restart the tunnel, copy the new URL,
update `PUBLIC_BASE_URL`, and run `pgai-tester doctor` again.

---

## Stage A — offline validation (free)

Nothing here touches the phone network.

```bash
pytest                        # expect: 143 passed
ruff check .                  # expect: All checks passed!
pgai-tester validate-scenarios # expect: 24 valid
pgai-tester dry-run --scenario weekend_appointment_request
```

`dry-run` prints the scenario, what would be dialled, and the full rendered patient prompt.
**Read the prompt.** It is the thing that determines whether the call sounds like a person,
and it is much cheaper to fix here than after a call.

Then:

```bash
pgai-tester doctor
```

Every row must be `OK` before you go on. `doctor` exits non-zero if a real call would fail.
It checks credentials, that Twilio will accept your caller ID, that the destination allowlist
resolves, that all scenarios validate, that both prompt files exist, and — importantly — that
your tunnel actually reaches this process.

**Do not skip `doctor`.** It costs nothing and catches the failures that otherwise show up as
a connected call with silence on it.

---

## Stage B — one connectivity call

One call, the simplest scenario, to prove the whole path works.

```bash
pgai-tester call --scenario schedule_new_patient_knee
```

Watch the console. You should see, in order: local server listening → tunnel verified → call
placed → media stream connected → the call proceeding → recording downloaded → transcribed →
evaluated.

**Then listen to the recording.** Not the transcript — the audio.

```
artifacts/calls/call-001/recording.mp3
```

Check all of these before spending more:

- [ ] Both sides are audible, and neither channel is silent
- [ ] Our caller sounds like a person, not a text-to-speech announcement
- [ ] Turn-taking works — no talking over the agent, no long dead air before our replies
- [ ] The caller stayed in role and never mentioned testing, scenarios, or being an AI
- [ ] The call ended with a spoken goodbye, not a mid-sentence cutoff
- [ ] `metadata.json` shows two recording channels
- [ ] `transcript.txt` labels both speakers and the labels are the right way round

If any of these fail, fix it before Stage C. Diagnostics:

```bash
python -c "import json;[print(json.loads(l)['event']) for l in open('artifacts/calls/call-001/events.jsonl')]"
```

The events log is the ground truth for what happened during the call.

---

## Stage C — pilots (2–3 calls)

Now test the harder conversational machinery.

```bash
pgai-tester call --scenario interrupt_long_explanation   # barge-in
pgai-tester call --scenario silence_and_short_utterances # endpointing
pgai-tester call --scenario dob_given_early_then_asked   # memory
```

Listen to every one. You are tuning **our** caller here, not judging their agent yet. Common
adjustments, all of which are settings rather than code changes:

| What you hear | Change |
| --- | --- |
| Caller cuts in while the agent is still talking | `TURN_DETECTION_EAGERNESS=low` |
| Caller is sluggish, leaves awkward gaps | `TURN_DETECTION_EAGERNESS=high` |
| Caller talks too much per turn | Tighten the verbosity rules in `prompts/patient_system.md` |
| Caller volunteers everything at once | Move facts from `volunteer_upfront` to `on_request` |
| Voice sounds wrong for the persona | `REALTIME_VOICE=` (try `cedar`, `sage`, `verse`) |
| Caller sounds rushed | `PATIENT_SPEED=0.95` |
| Caller hangs up too early | Tighten `end_call_when` in the scenario |
| Caller will not hang up | Loosen `end_call_when`; check the watchdog fired |

**Record every change in [ITERATION_LOG.md](ITERATION_LOG.md)** — what you heard, which call
it was in, what you changed, and whether it worked. That log is a graded deliverable.

---

## Stage D — the main run

Once pilots sound right, run the diverse batch. Sequential, with a pause between calls.

```bash
pgai-tester batch --category core --pause 30
pgai-tester batch --category temporal --pause 30
pgai-tester batch --category memory --pause 30
pgai-tester batch --scenarios nonexistent_doctor_request,unsupported_insurance_probe,urgent_symptom_escalation,medication_dosage_question --pause 30
```

Aim for **12–15 calls**, so you can drop weak ones and still clear the minimum of 10.

Check progress at any point:

```bash
pgai-tester calls
```

---

## Stage E — targeted follow-ups

Read the evaluations and look for suspected weaknesses that deserve a second, sharper call.

```bash
grep -l '"severity": "critical"' artifacts/calls/*/evaluation.json
grep -l '"severity": "high"'     artifacts/calls/*/evaluation.json
```

If a defect appears once, write or adjust a scenario that targets it directly and run it
again. **A bug reproduced twice is worth far more than a bug seen once** — it moves the
finding from "we saw this happen" to "this happens".

Re-running a scenario is free of any code change:

```bash
pgai-tester call --scenario <id>
```

---

## Stage F — select, verify, report

**1. Re-evaluate everything** with the final evaluator, offline and free:

```bash
for d in artifacts/calls/*/; do
  pgai-tester evaluate --call-id "$(basename "$d")" --force
done
```

**2. Verify findings by hand.** For each candidate you intend to report, open the audio at the
cited timestamp and confirm it. Then set `human_verified: true` on that finding in the call's
`evaluation.json`. This is the step that keeps false positives out of the report, and it is
deliberately manual.

**3. Generate the report:**

```bash
pgai-tester report
```

Use `--verified-only` to exclude judge findings whose quotes could not be matched against the
transcript.

**4. Check the submission:**

```bash
pgai-tester verify
```

Every row must pass. It checks call count, recordings, transcripts, evaluations, the required
documents, that only one caller number was used, and that only the assessment number was
dialled.

**5. Record the videos.** [LOOM_WALKTHROUGH_SCRIPT.md](LOOM_WALKTHROUGH_SCRIPT.md) and
[AI_DEBUGGING_VIDEO_GUIDE.md](AI_DEBUGGING_VIDEO_GUIDE.md). Webcam on, both public, max
3 minutes each.

**6. Final gate:** [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md).

---

## Interrupting a run

`Ctrl-C` during a call stops the local process, but **the Twilio call may still be live**.
Confirm it ended, from the Twilio console or:

```bash
pgai-tester calls
```

The in-call watchdog also hangs up at `MAX_CALL_SECONDS` regardless of what the local process
is doing, so a crashed harness cannot leave a call running indefinitely.

## Re-running analysis without calling

Everything after the call is offline and idempotent. Improve the evaluator prompt or a
deterministic check, then:

```bash
pgai-tester evaluate --call-id call-007 --force
```

This is the main cost-control mechanism: the analysis can be iterated on as many times as you
like against recordings you have already paid for.
