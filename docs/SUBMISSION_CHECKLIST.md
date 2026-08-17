# Submission checklist

Final gate. Work top to bottom; do not submit with anything unchecked.

Run the automated half first — it covers most of section 2:

```bash
pgai-tester verify
```

---

## 1 · Repository

- [x] Code is Python
- [x] Clean structure, one responsibility per module
- [x] `ruff check .` passes
- [x] `pytest` passes (170 tests)
- [x] `README.md` — setup, run, architecture, limitations
- [x] `docs/ARCHITECTURE.md` with a short reviewer-facing summary at the top
- [x] `.env.example` documents every variable
- [x] `.gitignore` excludes `.env`
- [ ] **No secrets anywhere in the repo or in git history** — see [Secret sweep](#5--secret-sweep)
- [ ] Repository is **public** on GitHub
- [ ] `git clone` into a fresh directory, follow the README verbatim, and confirm it works

## 2 · Call evidence

- [x] **≥10 complete calls** — 12 full conversations captured
- [x] Every call has `recording.mp3` (MP3 or OGG is what the brief accepts)
- [x] Every call has `transcript.txt` **and** `transcript.json`
- [x] Both sides of every conversation are in the transcript, correctly attributed
- [ ] Every recording plays, and both parties are audible
- [x] Calls are typically 1–3 minutes
- [x] Scenarios span all 8 categories, not 10 variations of one thing
- [x] Recordings are committed

Check with:

```bash
pgai-tester calls
pgai-tester verify
```

## 3 · Bug report

- [x] `BUG_REPORT.md` is populated
- [x] Each entry has: what happened, why it is a problem, and where to find it
- [x] Each entry cites a call id and a timestamp
- [x] Each entry quotes the transcript
- [x] **Every reported finding was verified against the audio by a person**
      (`human_verified: true`)
- [x] No unverified judge quotes made it in — regenerate with `--verified-only` if unsure
- [x] Findings are real product problems, not punctuation or phrasing nitpicks
- [x] Severity ratings are defensible
- [x] Any finding that could be our harness's fault is either excluded or labelled as such

The brief is explicit that useful, well-described issues beat a long list of nitpicks. **Ten
excellent findings beat forty questionable ones.** If a finding would not survive a Pretty
Good AI engineer opening the audio, cut it.

## 4 · Videos

Both **public**, both **max 3 minutes**, both with **webcam on** and your own voice.

**Video 1 — walkthrough** · script: [LOOM_WALKTHROUGH_SCRIPT.md](LOOM_WALKTHROUGH_SCRIPT.md)

Public link: https://www.loom.com/share/c8b9064aae7a457fa51b3c48e90a53d3

- [x] Recorded, webcam visible
- [x] Plays real call audio (verify system audio was captured — check the export)
- [x] Explains *why* the architecture was chosen, including alternatives rejected
- [x] Shows a real bug with its evidence
- [x] Under 3:00
- [x] Link set to public — open it in a private window to confirm

**Video 2 — AI debugging** · plan: [AI_DEBUGGING_VIDEO_GUIDE.md](AI_DEBUGGING_VIDEO_GUIDE.md)

Public link: https://www.loom.com/share/07ea517efce349a4bf326a52dce9c670

- [x] Recorded, webcam visible
- [x] Uses a genuine bug, not a staged one
- [x] Shows the actual prompts, typed
- [x] Shows at least one prompt that needed a follow-up
- [x] Shows verification, not just the fix
- [x] Under 3:00
- [x] Link set to public

## 5 · Secret sweep

Run before pushing, and again after any rebase:

```bash
git ls-files | xargs grep -lE "sk-[A-Za-z0-9]{20,}|AC[a-f0-9]{32}"
```

- [x] No matches in tracked files
- [x] No matches in history (`git log --all -p | grep -cE "sk-[A-Za-z0-9]{20,}|AC[a-f0-9]{32}"` returns 0)
- [x] `.env` is not tracked
- [x] No API keys in `artifacts/` — event logs and metadata never record them, but check
- [x] Patient data in scenarios and transcripts is entirely fictional

## 6 · Compliance with the brief

- [ ] **Only +1-805-439-8008 was ever dialled** — confirm in the Twilio console call log, not
      just in our metadata
- [x] **A single caller number was used for every test call** — `pgai-tester verify` checks it
- [x] That number is written down correctly for the form, in **E.164** format (`+1XXXXXXXXXX`)
- [ ] Nobody from Pretty Good AI was contacted about the assessment
- [ ] No account was created via the number on the pgai.us/athena confirmation screen
- [ ] Receipts saved for reimbursement (Twilio + OpenAI) — see [COSTS.md](COSTS.md)
- [ ] `docs/COSTS.md` has actual figures, not estimates

## 7 · Submission form

- [x] Public GitHub repository link
- [x] Loom video 1 link (public)
- [x] Loom video 2 link (public)
- [x] **The one phone number used, in E.164** — the brief says in capitals that they cannot
      grade the submission if this is wrong. Copy it from `.env`, do not type it from memory,
      and cross-check it against `from_number` in the call metadata:

```bash
python -c "import json,glob;print({json.load(open(f))['from_number'] for f in glob.glob('artifacts/calls/*/metadata.json')})"
```

That should print a set with exactly one element. Paste that value.

- [ ] Receipts attached

---

## Record it here

Fill in when submitting, so the repository documents its own submission.

| Field | Value |
| --- | --- |
| Caller number used (E.164) | `+14109633015` |
| Number of calls submitted | `12` |
| Total spend | _(fill in from COSTS.md)_ |
| GitHub repository | `https://github.com/Krishnateja26/Pretty-Good-AI-Virtual-Customer-08-16-2026` |
| Loom — walkthrough | `https://www.loom.com/share/c8b9064aae7a457fa51b3c48e90a53d3` |
| Loom — AI debugging | `https://www.loom.com/share/07ea517efce349a4bf326a52dce9c670` |
| Submitted on | _(fill in)_ |
