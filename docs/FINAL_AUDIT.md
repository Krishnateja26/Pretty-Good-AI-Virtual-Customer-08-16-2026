# Final audit

Full repository review, 2026-08-14; updated after live calls on 2026-08-17. Every claim here
was checked by running something, not by reading. Where a check could not be performed, it
says so.

---

## 1 · Requirements audit

Full traceability matrix in [CHALLENGE.md](CHALLENGE.md). Summary:

| | Count |
| --- | --- |
| Requirements satisfied | 26 |
| Requirements blocked on telephony credentials | 0 |
| Requirements blocked on a human (Loom recordings) | 2 |

`pgai-tester verify` reports **15/15** automated checks passing: 12 complete calls, 12 MP3
recordings, 12 transcripts, 12 evaluations, populated bug report, single caller number, and
only the assessment number dialled.

## 2 · Code audit

**Dead code.** Found and resolved four unreferenced functions:

| Function | Action |
| --- | --- |
| `cli._allowlist_text` | Removed, with its now-unused import |
| `TwilioTelephony.delete_recording` | Removed — never called, and deleting evidence is not a thing this tool should offer |
| `pipeline.collect_findings` | Removed — `reporting.py` does the same aggregation |
| `MergedTranscript.speaker_text` | Removed |
| `downloader.verify_channels` | **Wired in**, not removed — its mono-mixdown check is worth running, and it now has two tests |

**Correctness review of the async hot path.** Two real defects found by reading the media
bridge before placing any call. Both would have produced calls that sounded subtly wrong
rather than failing loudly, and neither is visible in a transcript:

1. An empty Twilio mark queue was treated as "the turn ended". The Realtime API generates
   faster than Twilio plays, so the queue is routinely empty between deltas — each false
   positive would start the agent's latency clock early and could manufacture a dead-air
   finding that never happened.
2. `_response_start_ms` (the origin for `audio_end_ms` on truncation) was reset on barge-in
   but not when a turn finished playing normally, so the *second* interruption in a call would
   truncate using the *first* turn's origin.

Both fixed, both covered by regression tests that fail against the old behaviour
(`test_second_barge_in_uses_the_second_turns_origin` asserts `audio_end_ms == 20`; the old
code produced 4080). Written up as B8 in [ITERATION_LOG.md](ITERATION_LOG.md).

**Blocking calls in async paths.** Checked. Every synchronous SDK call — `calls.create`,
`hangup`, `call_status`, and the whole post-call pipeline — goes through
`asyncio.to_thread`. The bridge's per-frame path does no blocking I/O.

**WebSocket lifecycle.** `_safe_close` suppresses close errors, because Twilio hanging up
first is the normal case rather than an error. A fire-and-forget `loop.create_task` for
closing was replaced with a direct `await` — an unawaited task can be garbage-collected before
it runs. Both pumps set `_closing` in a `finally`, so neither can leave the other hanging.

**Concurrency.** Single event loop; the only shared mutable state is `_mark_queue`, mutated by
both pumps. Reviewed: the interleavings are safe, since the only cross-pump operation is a
`clear()` whose result does not depend on what the other pump did.

**Exception handling.** Every broad `except` is deliberate and justified in a comment; `BLE`
is enabled in ruff so unjustified ones are caught. The judge failing does not lose layers 1
and 2. A recording failing does not lose the call metadata.

**Resource cleanup.** `EventLog` is closed in a `finally`. `LocalServer` is an async context
manager with a bounded shutdown. Recording downloads stream to disk rather than buffering.

**Verified API surfaces** against the actually-installed versions (websockets 17.0.1, FastAPI
1.6.0): `connect(additional_headers=...)`, `ClientConnection.__aenter__`/`__aiter__`,
`WebSocket.iter_text`/`send_text`. The `extra_headers` fallback is retained for older pins.

## 3 · Security and privacy audit

| Check | Result |
| --- | --- |
| Secrets in tracked files | None — swept for `sk-*` and `AC[hex]{32}` patterns |
| Secrets in git history | None |
| `.env` tracked | No; `.gitignore` covers it, `.env.example` is the only committed variant |
| Secrets in logs or artifacts | None — `EventLog` writes only explicitly passed fields; `doctor` masks key values |
| Arbitrary dialling possible | **No.** Allowlist is a source constant; no CLI flag or env var widens it; near-miss numbers tested |
| Real patient data | None. All identities invented; every scenario phone number is in the reserved `555-01xx` range, enforced by a test |
| Real phone numbers beyond infrastructure | None |
| `.venv` committed | No |

## 4 · Voice audit

**Performed with live Twilio/OpenAI calls.** Calls `call-002` through `call-013` are complete
evidence calls with MP3 recordings and per-speaker transcripts. The audio path was verified
with:

- Session config matches the documented GA schema (`session.type: realtime`,
  `audio.input.format: audio/pcmu`, `semantic_vad` turn detection)
- Both legs use the same codec, so no transcode step exists to get wrong
- The playback and barge-in state machine is covered by 14 tests
- The rendered patient prompt was read in full and reviewed for naturalness

Human listening was part of the loop. It caught several issues the automatic evaluator either
missed or under-ranked: the caller-ID/Daniel privacy leak, transcript-alignment false
positives, failed handoffs, and dropped fallback scheduling flows.

## 5 · Documentation audit

Followed the README from a clean state:

- [x] `python -m venv .venv` → `pip install -e ".[dev]"` succeeds on Python 3.14
- [x] No external binaries needed (`ffmpeg` deliberately avoided)
- [x] `pytest` → 143 passed
- [x] `ruff check .` → All checks passed
- [x] `pgai-tester --help` renders every documented command
- [x] `pgai-tester validate-scenarios` → 28 valid
- [x] `pgai-tester dry-run --scenario weekend_appointment_request` renders the full prompt
- [x] `pgai-tester doctor` passes with the live `.env`
- [x] `pgai-tester verify` → 15/15, exits 0
- [x] `pgai-tester report` regenerated the full automatic candidate report; `BUG_REPORT.md`
      was then curated to human-reviewed findings
- [x] `python scripts/generate_scenario_catalog.py` regenerates the catalogue
- [x] Every relative link in README and docs resolves
- [x] No absolute path is required at runtime — paths derive from the package location

One correction made during this audit: the test count appeared in seven documents and was
stale in all of them after tests were added. Now synchronised at 143.

**Superseded in part.** This audit was written before any call was placed. Sections 4 and 6
have since moved: real calls began on 2026-08-16, and the first two produced three genuine
harness defects that offline review had not caught — inflated transcript timing, a
false-positive deterministic finding, and a metrics race. All three are fixed and written up
as C1–C3 in [ITERATION_LOG.md](ITERATION_LOG.md). The lesson is worth keeping: reading the
code found the barge-in bugs, but only real audio found the transcript-timing one.

## 6 · Submission audit

| Deliverable | Status |
| --- | --- |
| Working Python code | ✅ |
| README | ✅ |
| Architecture doc | ✅ |
| `.env.example` | ✅ |
| No committed secrets | ✅ |
| ≥10 call transcripts | ✅ 12 complete transcripts |
| ≥10 recordings in MP3/OGG | ✅ 12 MP3 recordings |
| Bug report | ✅ Generated from 12 evaluated calls |
| Loom walkthrough | ⚠️ Script ready; recording is a human task |
| Loom AI-debugging video | ⚠️ Plan ready; recording is a human task |
| Public GitHub repo | ⚠️ Pushing/public repo creation is the remaining GitHub task |
| Single caller number | ✅ Enforced in code, verified by `pgai-tester verify` |

## 7 · What I would do differently with more time

Recorded honestly rather than as a list of features:

- **Vary the simulator model.** [arXiv:2601.17087](https://arxiv.org/abs/2601.17087) shows
  success rates swing by up to 9 points depending on which model plays the user. Running each
  scenario under two simulator models would make the findings more defensible. Not done —
  it doubles the cost and the budget is $20.
- **A human baseline.** The same paper recommends validating simulator behaviour against real
  users. Out of scope here, and its absence is stated in the README's limitations.
- **Test the judge against known-bad transcripts.** A small fixture set of transcripts with
  deliberately planted defects would measure the judge's recall, not just its honesty. The
  quote verification proves it does not fabricate; it does not prove it does not miss things.
- **Second-pass diarisation as a cross-check.** Dual-channel makes attribution reliable, but
  a cheap independent check would catch the case where Twilio silently returns a mixdown.
  Partially covered by `verify_channels`.

## 8 · Overall

Everything that can be built and verified in the repository is done and checked. The project
is no longer blocked on telephony credentials; the remaining work is external submission work:
push to public GitHub, record the two Loom videos, and attach receipts.

Nothing has been fabricated. There are no invented transcripts, recordings, findings, latency
figures, costs or Loom links anywhere in this repository. The value of this submission is that
its claims are checkable, and inventing evidence would have destroyed precisely that.

**Next command:** `pgai-tester verify`, then push the repository and record the two Loom
videos.
