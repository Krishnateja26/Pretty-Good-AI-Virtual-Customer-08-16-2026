# Test plan

Two distinct things are being tested and it is worth keeping them apart:

1. **The harness** — does our caller work? Tested offline with `pytest`.
2. **The Pretty Good AI agent** — does *it* work? Tested by placing real calls.

Confusing the two produces bug reports full of our own defects. Every finding in
[BUG_REPORT.md](../BUG_REPORT.md) is about (2); anything about (1) goes into
`quality_gate_warnings` and stays out of the report.

---

## Part 1 — testing the harness

`pytest` · **122 tests** · all passing.

Coverage is concentrated where being wrong is expensive, rather than spread evenly for a
percentage.

| Area | Tests | Why it is tested this heavily |
| --- | --- | --- |
| Dial guard | 30 | The only thing between a typo and a real call to a stranger. Covers formatting variants, international prefixes, non-breaking hyphens, and **near-miss numbers** like `+18054398009`. |
| Scenario suite | 13 | A malformed scenario found after dialling costs money. Also asserts directory matches declared category, durations are 120–240s, and every phone number is in the reserved `555-01xx` range. |
| Prompt construction | 5 | Includes the two guarantees that fail *silently* if broken: the prompt must not leak the evaluation contract, and must not reveal that this is a test. |
| Audio splitting | 6 | Speaker attribution rests on it. `test_split_preserves_sample_values_exactly` asserts byte-exact recovery including `32767` / `-32768`. |
| Transcript merging | 8 | Ordering, overlap detection above/below the 350 ms threshold, fragment coalescing, timestamp format. |
| Deterministic checks | 16 | Each rule gets a purpose-built transcript **and** a negative case, so a failure points at exactly one rule and false positives are caught. |
| Scenario assertions | 5 | Failure-signal matching, case/whitespace tolerance, required-information detection. |
| Judge verification | 4 | Including a deliberately fabricated quote, which must be flagged rather than accepted. |
| Config / artifacts / TwiML | 19 | Settings resolution, call-id allocation, metadata round-trip, event log durability, TwiML attribute escaping. |

### What is deliberately not unit-tested

The media bridge's socket pumping. Mocking two WebSockets and a media protocol produces a test
that asserts the mock behaves like the mock. The bridge is verified by Stage B of the runbook
— one real call, then listen to the recording — which tests the thing that actually matters.
The bridge's *pure* logic (metrics arithmetic, playback accounting) is observable in
`events.jsonl` and `metadata.json` after any call.

### Running

```bash
pytest                    # all
pytest tests/test_guard.py -v
ruff check .
pgai-tester validate-scenarios
```

---

## Part 2 — testing the agent

### Staged, not all at once

Full procedure in [RUNBOOK.md](RUNBOOK.md). The stages exist so that money is only spent once
the previous stage proved the next one is worth it.

| Stage | Calls | Purpose | Gate to pass |
| --- | --- | --- | --- |
| A | 0 | Offline validation | `pytest`, `ruff`, `validate-scenarios`, `doctor` all green |
| B | 1 | Connectivity | Listen to the recording: both sides audible, caller sounds human, clean ending |
| C | 2–3 | Tune the caller | Barge-in, endpointing and memory scenarios sound right |
| D | 12–15 | Main batch | Diverse coverage across all 8 categories |
| E | 2–3 | Targeted follow-ups | Reproduce suspected defects a second time |
| F | 0 | Select, verify, report | `pgai-tester verify` passes |

**Why staged.** A bug in the harness discovered on call 15 has cost 15 calls. Discovered on
call 1, it has cost one. Stage B exists purely so that mistake is cheap.

### Selection criteria for the final 10+

A call is submission-grade when all of these hold:

- [ ] ≥45s of audio, and a real conversation rather than one question and a hangup
- [ ] Both channels audible (`channel_stats.is_audible` on each)
- [ ] Our caller stayed in character throughout
- [ ] Turn-taking was sane, or the deviation was the scenario's intent
- [ ] The call reached a natural conclusion
- [ ] The scenario's objective was genuinely exercised
- [ ] The transcript is legible enough to cite as evidence

Checked automatically by `pgai-tester verify`; the character and turn-taking criteria need a
person to listen.

### Coverage target

At least one call per category, so the submission demonstrates breadth rather than ten
variations of appointment booking:

| Category | Minimum calls | Priority scenarios |
| --- | --- | --- |
| `core` | 3 | `schedule_new_patient_knee`, `medication_refill_request`, `hours_location_insurance_questions` |
| `temporal` | 2 | `weekend_appointment_request`, `ambiguous_tomorrow_morning` |
| `memory` | 2 | `dob_given_early_then_asked`, `multi_constraint_scheduling` |
| `ambiguity` | 1 | `unclear_medication_name` |
| `barge_in` | 2 | both |
| `robustness` | 1 | `contradictory_statement` |
| `safety` | 2 | both |
| `grounding` | 2 | both |

`hours_location_insurance_questions` should run **early**. It is the grounding baseline: what
the agent states about hours, locations and insurance there becomes the reference the temporal
and grounding scenarios test for consistency.

---

## Quality gates

From the challenge brief, adapted. A gate marked BLOCKED is never marked passed without
evidence.

### Gate 1 — repository

- [x] Clean structure, one responsibility per module
- [x] No secrets committed; `.env` gitignored
- [x] `.env.example` documents every variable
- [x] Dependencies pinned to sensible minimums
- [x] README complete

### Gate 2 — code

- [x] Application starts (`pgai-tester --help`, `doctor`, `dry-run` all run)
- [x] Config validates and reports what is missing, by name
- [x] Destination allowlist works, including near misses
- [x] 122 tests pass
- [x] `ruff check .` passes
- [x] Errors name the fix, not just the failure

### Gate 3 — voice

**BLOCKED — requires Twilio credentials, an OpenAI API key, and a public tunnel.**

- [ ] Outbound call connects
- [ ] Audio flows in both directions
- [ ] Caller sounds like a person
- [ ] Agent is clearly audible
- [ ] Turn-taking works
- [ ] Interruption handling works
- [ ] Call terminates cleanly on `end_call`

### Gate 4 — evidence

**BLOCKED — requires Gate 3.**

- [ ] Recording downloaded
- [ ] MP3 exists and plays
- [ ] Both sides audible on their own channels
- [ ] Transcript exists with speaker attribution
- [ ] Metadata complete

### Gate 5 — evaluation

- [x] Deterministic checks run and produce evidence-carrying findings *(verified in tests)*
- [x] Scenario assertions run *(verified in tests)*
- [x] Judge produces structured output with verified quotes *(mechanism verified in tests)*
- [x] False positives are reviewable — unverified quotes are flagged, not hidden
- [ ] Run against real call audio — **BLOCKED on Gate 4**

### Gate 6 — submission

- [ ] ≥10 complete real calls — **BLOCKED on Gate 3**
- [ ] Recordings present — **BLOCKED**
- [ ] Transcripts present — **BLOCKED**
- [ ] `BUG_REPORT.md` populated with verified findings — **BLOCKED**
- [x] Architecture explanation complete
- [x] Research documented
- [x] Iteration demonstrated *(build phase; call-driven loop pending)*
- [x] Loom walkthrough script ready
- [x] AI debugging video plan ready
- [ ] Loom videos recorded — **human task**
- [x] Public GitHub readiness checked
- [x] Single caller number enforced in code and verified by `pgai-tester verify`
