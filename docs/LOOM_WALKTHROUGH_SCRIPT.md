# Loom video 1 - project walkthrough

Target: under 3 minutes, webcam on, public link.

This video should feel like you are walking someone through the work you actually did, not
reading the README. The strongest structure is:

1. Show the repo and explain the goal.
2. Run or show one fresh call.
3. Show the artifacts that call produced.
4. Show the bug report and explain the biggest findings.

## Files to open before recording

- `README.md`
- `.env.example`
- `scenarios/core/referral_second_opinion_daniel.yaml`
- `artifacts/calls/`
- `BUG_REPORT.md`
- A terminal in the repo folder

## Fresh demo call

Use this scenario for the Loom demo because it was not part of the 12 evidence calls and it
uses Daniel, the patient name the agent had already learned in prior testing:

```powershell
.\.venv\Scripts\pgai-tester.exe call --scenario referral_second_opinion_daniel
```

What this demo scenario tests:

- Daniel asks a natural referral/insurance question before scheduling.
- The agent should not guarantee insurance coverage.
- The agent should verify Daniel before scheduling or discussing records.
- If the agent offers scheduling, it should ask for a date/time and complete or clearly
  explain the next step.

If the live demo call takes too long, stop recording after showing the call has connected and
then show an existing completed artifact folder. Do not make the video depend on the call
finishing perfectly live.

## Suggested script

### 0:00-0:25 - What the project does

Say:

> Hi, I am Krishna. I built an automated patient that phone-tests the Pretty Good AI voice
> agent. It places real Twilio calls to the assessment line, uses OpenAI Realtime to speak as
> a patient, records both sides, transcribes the call, and writes bug candidates tied back to
> the transcript.

On screen: `README.md`, then the command section.

### 0:25-0:55 - Tools and flow

Say:

> The main tools are Twilio, Cloudflare Tunnel, FastAPI, OpenAI Realtime, Whisper
> transcription, and an LLM judge. Twilio handles the outbound phone call and dual-channel
> recording. Cloudflare Tunnel gives my local FastAPI server a public HTTPS URL, because
> Twilio cannot reach a WebSocket on my laptop directly. FastAPI receives the Twilio media
> stream locally.
>
> For the voice, I used `gpt-realtime-2.1` with the `marin` voice. I tested
> `gpt-realtime-2.1-mini` because it is cheaper, but the regular model sounded more natural
> on the phone, especially around call endings. For final transcripts I used `whisper-1`.
> I also configured `gpt-4o-mini-transcribe` as a live transcript cross-check during the
> call. For the LLM judge, I used the configured `gpt-5.6-sol` model to look for higher-level
> conversation problems after the transcript was created.
>
> After the call, the app downloads the recording, separates the two speakers, transcribes
> each channel, and runs the evaluation.

On screen: the plain flow in `README.md`.

### 0:55-1:25 - Scenario design

Say:

> The scenarios are YAML files. They define who the patient is, what they know, what they
> should only reveal when asked, and what a correct agent should do. I used 28 scenarios for
> the submitted evidence run, and I added this extra Daniel referral scenario for a clean
> Loom demo.
> The important design choice is staged disclosure: the patient does not dump every fact at
> the beginning, because real callers usually answer one question at a time.

On screen: `scenarios/core/referral_second_opinion_daniel.yaml`.

### 1:25-1:55 - Run or show the call

Say:

> I can run one call from the terminal. Before dialing, the tool checks the local server,
> tunnel, Twilio credentials, caller ID, and scenario validity. That keeps mistakes from
> becoming paid calls.

Show `doctor` first:

```powershell
.\.venv\Scripts\pgai-tester.exe doctor
```

If `doctor` says `Tunnel reachability FAIL` or `getaddrinfo failed`, reconnect Cloudflare:

```powershell
cloudflared tunnel --url http://localhost:8080
```

Copy the new `https://...trycloudflare.com` URL into `PUBLIC_BASE_URL` in `.env`, with no
trailing slash, then run `doctor` again.

Run:

```powershell
.\.venv\Scripts\pgai-tester.exe call --scenario referral_second_opinion_daniel
```

If you do not want to wait for the call during Loom, say:

> For the submitted evidence, I already completed 12 calls. Each call creates the same folder
> structure I am showing here.

Then show `artifacts/calls/call-013_nonexistent_doctor_request_daniel/`.

### 1:55-2:25 - Evaluation

Say:

> Evaluation has three automated layers, then human review. First, deterministic checks catch
> things like dead air, repeated identity questions, and broken call flow. Second, each
> scenario has expected and forbidden behavior. Third, an LLM judge looks for higher-level
> bugs, but its quotes are checked back against the transcript. I listened to the recordings
> before putting the strongest issues into the final bug report.

On screen: `artifacts/calls/call-013_nonexistent_doctor_request_daniel/evaluation.md`, then `BUG_REPORT.md`.

### 2:25-3:00 - Bugs found

Say:

> The strongest bug was a privacy issue. After Daniel became associated with my caller ID,
> later callers from the same phone number were greeted as Daniel before verification. That
> matters because households share phone numbers. The agent should ask who is calling before
> naming a patient.
>
> Other findings were a fabricated DOB in a new-patient flow, unnecessary record lookup for a
> general insurance question, dropped fallback scheduling after a nonexistent doctor request,
> broken transfers to the test line, and one date clarification issue.
>
> Everything in the bug report points back to the call transcript and audio.

End on `BUG_REPORT.md`.

## Quick checklist

- [ ] Webcam on
- [ ] System audio capture tested
- [ ] One scenario file shown
- [ ] One artifact folder shown
- [ ] `BUG_REPORT.md` shown
- [ ] Under 3 minutes
