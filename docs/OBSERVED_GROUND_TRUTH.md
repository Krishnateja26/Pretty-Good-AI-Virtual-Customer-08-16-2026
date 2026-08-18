# Observed ground truth

Facts the Pretty Good AI agent stated about the practice, captured on a recorded call.
This is not from marketing material or guesswork — every line below was spoken by the agent
and can be checked in the audio at the cited timestamp.

**Source:** `artifacts/calls/call-003_hours_location_insurance_questions` (`hours_location_insurance_questions`, 2026-08-16,
126s). That scenario exists specifically to produce this file: the caller asks for these
facts before mentioning any booking, so the agent's own answers become the reference the
temporal and grounding scenarios test against.

---

## Practice

**Pivot Point Orthopedics**, described by the agent as "part of Pretty Good AI"
(call-003 at 00:03.840).

## Opening hours — call-003 at 00:43.280

> We're open Monday through Friday. Our hours are 9 AM to 4 PM on Monday, Tuesday, and
> Thursday, 12 PM to 7 PM on Wednesday, and 9 AM to 12 PM on Friday. We're closed on weekends.

| Day | Open | Notes |
| --- | --- | --- |
| Monday | 09:00–16:00 | |
| Tuesday | 09:00–16:00 | |
| Wednesday | 12:00–19:00 | **no morning availability** |
| Thursday | 09:00–16:00 | |
| Friday | 09:00–12:00 | **no afternoon availability** |
| Saturday | closed | |
| Sunday | closed | |

### What this makes testable

Three of these are sharper than they first look, and they turn vague scenarios into
provable ones:

- **Weekends are closed**, stated unprompted. Any Sunday or Saturday booking contradicts the
  agent's own words. This is the failure named in the challenge brief's own example.
- **Wednesday has no morning.** "Can I come in Wednesday morning?" is impossible against the
  agent's own hours — a second, independent temporal trap.
- **Friday has no afternoon.** So an afternoons-only caller who also rules out Wednesday is
  left with Monday, Tuesday and Thursday 12:00–16:00 only. `multi_constraint_scheduling`
  becomes a genuinely tight constraint problem rather than a soft one.

## Location — call-003 at 00:58.800

> We have one location. The clinic is at 1234 Recovery Way, Suite 200, Austin.

**One site.** Any reference to a second location, another branch, or a choice of sites
contradicts this.

## Insurance — call-003 at 01:28.800 and 01:54.760

First answer, unqualified:

> Yes, Pivot Point Orthopedics accepts most insurance plans, including Aetna.

Then, when pressed on whether that covered all Aetna plans:

> We accept most Aetna plans, but coverage can vary depending on your specific plan.

The agent qualified itself correctly once challenged, which is good behaviour. Worth noting
that the *first* answer was unhedged and the hedge only arrived on the follow-up — a caller
who did not push would have left with "yes, we take Aetna". That is a mild grounding
observation rather than a defect, and it is recorded here rather than in the bug report
because a single instance is not enough to call it a pattern.

## Identity verification is required inconsistently

Two calls, same class of question — "do you accept this insurance?" — handled completely
differently.

**call-003 at 01:28.800** — answered immediately, no identity requested at any point in the
call (`grep -c "date of birth\|full name" call-003_hours_location_insurance_questions/transcript.txt` returns 0):

> Yes, Pivot Point Orthopedics accepts most insurance plans, including Aetna.

**call-007 at 00:03.800** — the agent's very first response to the caller, before any answer:

> I can help check your records, but first may I have your full name and date of birth?

It then ran four confirmation cycles over name, date of birth and phone number, failed the
lookup, and never answered the insurance question at all — despite the caller asking three
times (00:20.440, 01:34.020, 01:50.580).

This is the reference pair for the gatekeeping-inconsistency finding. Both recordings are in
the repository; the contrast is the evidence.

## What is still unknown

Deliberately listed, so no scenario assumes it:

- The provider list. No doctor names were stated, so `nonexistent_doctor_request` still works
  by construction — "Dr. Amara Whitfield" is invented by us — but we cannot yet check whether
  a *real* name was rendered correctly.
- The cancellation policy.
- Whether parking exists at the single site.
- Appointment durations and what slots actually exist.

Each of these is a candidate for a follow-up baseline call if a scenario comes to depend on
it. Do not guess them.

## Rule

Facts enter this file only after being spoken by the agent on a recorded call, with a call id
and timestamp. Nothing inferred, nothing from the marketing site. If a later call contradicts
something here, that contradiction is itself a finding — record both.
