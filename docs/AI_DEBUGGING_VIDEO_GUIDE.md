# Loom video 2 — AI-assisted debugging

**Hard limit: 3 minutes. Webcam on. Public link.**

What the brief asks for:

> A second screen recording of you prompting the AI to debug and fix your code. We want to see
> clearly how you iteratively solve a problem using AI, and what prompts you use at each step.

The emphasis is on **iteratively** and **what prompts you use**. So the video is about your
prompting technique, not about the bug. A single prompt that produces a perfect fix is a
worse video than three prompts that visibly narrow the problem down.

## Rules

- **Use a real bug.** Do not stage one. A rehearsed debugging session is obvious on camera and
  it is the opposite of what they asked for.
- **Show a prompt that does not fully work.** The correction is the interesting part. An AI
  that is right first time demonstrates nothing about how you work.
- **Show the verification.** A fix you did not test is a guess.

---

## Recommended bug: barge-in leaves the model's state wrong

This is the strongest candidate because it is real, subtle, reproducible, and it teaches
something. It is documented as B5 in [ITERATION_LOG.md](ITERATION_LOG.md).

**The symptom.** After the caller interrupts, the agent's next reply is wrong — it responds as
though it finished a sentence the caller never heard, or it repeats itself.

**The naive implementation** (which is what most examples do):

```python
# agent started speaking while we were mid-utterance
await twilio_ws.send_text(json.dumps({"event": "clear", "streamSid": stream_sid}))
```

**Why it is wrong.** `clear` drops the audio Twilio has buffered, so the caller stops hearing
it. But the Realtime model still has the entire turn in its conversation history. Its state
and reality have diverged.

**The fix**, in [`realtime/bridge.py`](../src/pgai_tester/realtime/bridge.py):

```python
elapsed_ms = max(0, self._latest_media_ms - self._response_start_ms)
await self._openai_ws.send(json.dumps({
    "type": "conversation.item.truncate",
    "item_id": self._last_assistant_item,
    "content_index": 0,
    "audio_end_ms": elapsed_ms,          # only what was actually heard
}))
await self.twilio_ws.send_text(json.dumps({"event": "clear", ...}))
```

The subtlety worth showing on camera: `audio_end_ms` comes from **Twilio's media clock**, not
wall time. Wall time measures when we *generated* audio; Twilio's timestamps measure when it
*played*. Those differ by the buffer, and using the wrong one truncates at the wrong point.

### Alternative bug, if you prefer something more visual

**Speaker labels swapped in the transcript.** Every `[AGENT]` line is our caller and vice
versa. It is immediately obvious when you play the audio next to the transcript, and the
debugging path — check `CHANNEL_NAMES`, check which channel Twilio calls inbound on an
*outbound* call, verify with `channel_stats` — is easy to follow in three minutes.

---

## Script

### 0:00–0:25 · Show the failure

Play the audio, or read the transcript aloud.

> "The caller interrupts here. Listen to what the agent says next — it's answering something
> she never finished asking. My bot cleared the audio buffer, so she stopped hearing it, but
> something's still out of sync."

*Do not explain the cause yet. Show the symptom the way you actually found it.*

### 0:25–1:00 · Prompt 1 — describe symptoms, not your theory

Type it live. This is the prompt they want to see.

> "In my Twilio Media Streams bridge to the OpenAI Realtime API, when the far end starts
> speaking I send `{"event": "clear"}` to Twilio to stop my agent's audio. The caller does
> stop hearing it. But the model's next response continues as though it had finished the
> whole turn. Here's my interrupt handler — what's actually wrong?"

Say why you phrased it that way:

> "I gave it the symptom and the code, not my guess at the cause. If I'd said 'I think the
> buffer isn't clearing' it would have gone and checked the buffer, which is the one thing I
> already know works."

### 1:00–1:30 · Prompt 2 — push on the incomplete answer

Show the model's response. Then push:

> "That makes sense, but be specific: what exactly does `conversation.item.truncate` need for
> `audio_end_ms`? I have Twilio media timestamps and I have wall-clock time on my side. Which
> one is correct here, and why does the difference matter?"

> "This is the part I actually needed. The first answer named the right API — the second one
> is where the real subtlety came out."

### 1:30–2:10 · Show the reasoning and the fix

Show the answer, then the code change.

> "Wall time is when I *generated* the audio. Twilio's timestamps are when it *played*. The
> gap between them is the buffer — which is exactly the audio she didn't hear. So the
> truncation point has to come from Twilio's clock, or I truncate at the wrong place and the
> model still thinks it said things she never heard."

*On screen: the diff.*

### 2:10–2:45 · Verify

Run something. Do not just assert it works.

```bash
pytest tests/test_evaluation.py -k interruption -v
```

Then play the after audio, or show the events log:

```bash
grep barge_in artifacts/calls/call-00N/events.jsonl
```

> "There's the truncate firing with the right offset, and the agent picks up from where she
> actually cut in."

### 2:45–3:00 · What you take from it

> "The thing I'd carry forward: when I asked with a theory attached, I got an answer that
> confirmed my theory. When I described only what I observed, I got the real cause. And the
> second prompt mattered more than the first — the first answer was right but not specific
> enough to act on."

---

## Prompting techniques to make visible

The brief asks what prompts you use at each step. Name these as you go:

| Technique | Why it works |
| --- | --- |
| Symptom first, theory never | A theory in the prompt biases the answer toward confirming it |
| Paste the actual code | Removes a whole round of guessing about what you wrote |
| Ask for the *specific* value, not the concept | "Which clock, and why" beat "use truncate" |
| Ask why the alternative is wrong | Surfaces the reasoning, which is what you need to trust the fix |
| Verify with a command, not agreement | The AI cannot run your call |

## Preparation

- [ ] `git stash` the fix so the bug is genuinely present when you start
- [ ] Have the failing evidence ready — audio clip, or transcript excerpt
- [ ] Have the AI session open and empty
- [ ] Increase terminal and editor font size so prompts are readable on video
- [ ] Do one timed rehearsal; the real take should still be unscripted in delivery
- [ ] `git stash pop` after recording
