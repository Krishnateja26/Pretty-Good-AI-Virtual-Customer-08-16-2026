# Loom video 1 — project walkthrough

**Hard limit: 3 minutes. Webcam on. Public link.**

The brief calls this "one of the most important deliverables" and says it wants to see *how
you think* and that you are an exceptional communicator. Two consequences:

- **Do not feature-dump.** Three minutes at a normal speaking pace is about 420 words. You
  can explain roughly three ideas properly, or list fifteen badly. Pick three.
- **Lead with a decision, not a description.** "I chose X over Y because Z" is the thing being
  graded. "Here is my folder structure" is not.

## Before recording

- [ ] Record **after** the calls are made, so you can play real audio
- [ ] Pick the single best recording — a call where the caller sounds convincingly human
- [ ] Pick the single best bug — highest severity with the cleanest evidence
- [ ] Have open: `README.md`, `docs/ADR/001-voice-stack.md`, the chosen `transcript.txt`,
      `BUG_REPORT.md`, and a terminal
- [ ] Test that Loom captures **system audio** — the call playback is the centrepiece and a
      silent clip wastes the best 25 seconds of the video
- [ ] Do one full timed take before the real one

---

## Script

### 0:00–0:20 · The problem and what you built

> "Pretty Good AI runs the phone line for medical practices. My job was to break it.
>
> So I built an automated patient. It calls their assessment line, has a real conversation
> as someone with a knee problem or a prescription that's run out, records both sides, and
> analyses the recording for bugs. Twenty-four scenarios, all of them designed around a
> specific weakness I wanted to find."

*On screen: README top, then one `pgai-tester call` command running.*

### 0:20–0:45 · Play the call

**Play 15–20 seconds of real audio. Do not talk over it.** This is the single most persuasive
thing in the video — priority #1 in the brief is that the bot holds a coherent voice
conversation, and nothing you say proves that as well as letting them hear it.

Then:

> "That's the bot on the left channel and their agent on the right. Separate audio channels,
> which matters in a minute."

### 0:45–1:15 · The architecture decision

> "The caller is OpenAI's Realtime API bridged straight to Twilio Media Streams. Speech to
> speech, no text in the middle.
>
> I considered the cascaded route — speech-to-text, then an LLM, then text-to-speech — and
> rejected it. Three network hops per turn instead of one, and routing speech through text
> throws away the prosody that makes a call sound human. The brief says a coherent voice
> conversation is priority one, so latency and naturalness got the budget.
>
> I also skipped Pipecat and LiveKit. Pipecat's value is swappable speech components, and I
> don't have any to swap. LiveKit was the close call — but going to its native SIP would have
> cost me Twilio's dual-channel recording, and that turned out to be load-bearing."

*On screen: the ADR comparison table.*

### 1:15–1:40 · Why dual-channel is load-bearing

> "Twilio can record each party on a separate channel. That one flag deleted an entire
> subsystem — I never had to do speaker diarisation. When my bug report says 'the agent said
> this at one twenty-three', that's not a model's guess about who was talking. It's which
> channel the words were on.
>
> It also made interruptions measurable. Two speakers on two channels means overlapping
> speech is just a fact you can read off the timeline."

*On screen: `transcript.txt` scrolling, speaker labels visible.*

### 1:40–2:15 · A real bug

Show **one** finding. Read the evidence quote aloud.

> "Here's the kind of thing it found. [Describe the bug in one sentence.] The scenario is
> built so this is provable — the caller asks for the opening hours *before* mentioning any
> booking, so whatever the agent says becomes the ground truth. Then she asks for Sunday. If
> it agrees, it's contradicting itself ninety seconds earlier, on the same recording.
>
> I never had to know the real opening hours. The agent supplies its own ground truth and
> then I check it against itself."

*On screen: the finding in `BUG_REPORT.md`, with the quote and timestamp.*

### 2:15–2:40 · How findings are kept honest

> "Findings come from three layers. Rules on the transcript — repeated questions, dead air,
> confirming an action without ever verifying who's calling. Then the scenario's own pass-fail
> contract. Then an LLM judge, for the things rules can't do.
>
> The judge is the untrustworthy one, so every quote it produces gets string-matched back
> against the transcript. If it invented the quote, the finding gets flagged and drops out of
> the report. Nothing in there is a claim I can't point at."

### 2:40–3:00 · Close

> "Everything runs from one command after setup. The analysis is completely offline, so I can
> improve the evaluator and re-run it over calls I've already paid for, without dialling
> again.
>
> Full reasoning is in the architecture doc and the research notes. Thanks for watching."

---

## Delivery notes

- **Play the audio. Do not narrate over it.** Twenty seconds of silence from you is the most
  convincing part of the video.
- Say "I chose" and "I rejected", not "the system uses". They are grading your reasoning.
- One bug, deeply, beats five bugs listed.
- If you overrun, cut section 2:15–2:40 — it is the most compressible. Never cut the audio.
- Look at the camera when you state a decision. Look at the screen when you point at
  something.

## What to leave out

Folder structure. Every scenario category. The full metric list. Line counts. Test counts.
Every one of these is in the README and none of them are what is being graded.
