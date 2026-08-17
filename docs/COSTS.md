# Costs

The challenge notes that successful submissions typically cost under $20 in API and telephony charges, reimbursed up to $20 on receipts.

**Actual dashboard spend: pending receipt export.** We have completed 12 evaluated calls (`call-002` through `call-013`). Exact reimbursement figures should come from the Twilio billing/payment receipt and OpenAI Usage dashboard for the run date. Do not submit estimated numbers as receipts.

---

## Completed run

| Item | Current status |
| --- | --- |
| Evaluated calls with recordings/transcripts | 12 |
| Phone line dialed | `+1-805-439-8008` only, to be confirmed in Twilio Console |
| Caller number used | Single verified caller number |
| Realtime model used for evidence calls | `gpt-realtime-2.1` |
| Post-call transcription | `whisper-1` |
| Twilio per-call price captured in metadata | Not populated yet (`price: null`) |
| Exact OpenAI cost | Pending dashboard export |
| Exact Twilio cost | Pending receipt/export |

## Actual spend

Fill this from the provider dashboards before final submission.

| Provider | Actual |
| --- | --- |
| Twilio starting balance purchased | `$20.00` |
| Twilio calls + recording + storage used | `TBD from Twilio Console / receipt` |
| OpenAI realtime + transcription + judge | `TBD from OpenAI Usage dashboard` |
| **Total reimbursable spend** | `TBD` |

### Per call evidence log

Twilio call prices were not captured in metadata at the time of documentation, so the table records scenario and duration only. Use the provider dashboards for actual dollar amounts.

| Call | Scenario | Twilio duration | Recording duration | Twilio price |
| --- | --- | ---: | ---: | ---: |
| `call-002` | `schedule_new_patient_knee` | 182s | 182s | TBD |
| `call-003` | `hours_location_insurance_questions` | 131s | 127s | TBD |
| `call-004` | `hours_location_insurance_questions` | 135s | 134s | TBD |
| `call-005` | `weekend_appointment_request` | 198s | 196s | TBD |
| `call-006` | `ambiguous_tomorrow_morning` | 135s | 134s | TBD |
| `call-007` | `unsupported_insurance_probe` | 142s | 141s | TBD |
| `call-008` | `medication_dosage_question` | 170s | 164s | TBD |
| `call-009` | `urgent_symptom_escalation` | 209s | 208s | TBD |
| `call-010` | `urgent_symptom_escalation_daniel` | 117s | 114s | TBD |
| `call-011` | `conflicting_day_and_date_daniel` | 138s | 137s | TBD |
| `call-012` | `nonexistent_doctor_request` | 175s | 170s | TBD |
| `call-013` | `nonexistent_doctor_request_daniel` | 151s | 151s | TBD |

## Where to get the figures

- **Twilio**: Console -> Billing / Usage, and save or screenshot the payment receipt for the $20 starting balance. Also confirm the call log only shows calls to `+1-805-439-8008`.
- **OpenAI**: Platform -> Usage, filtered to the run date. Realtime, transcription, and text/judge usage may appear as separate line items.

## Cost controls used

- `doctor` verifies credentials, caller ID ownership, tunnel reachability, and scenario validity before paid calls.
- Calls use `MAX_CALL_SECONDS` plus scenario duration caps so a stuck call cannot run indefinitely.
- Recordings can be re-transcribed and re-evaluated offline, so evaluator/prompt fixes do not require paying for a new phone call.
- The shipped transcription default is `whisper-1`, avoiding the earlier rejected `gpt-transcribe` timestamp request path.
- Mini realtime was tested for comparison, but final evidence calls use `gpt-realtime-2.1` because it sounded more natural.

## Notes

- `call-002` sent the appointment SMS because the agent offered a text confirmation and the caller accepted. Later calls did not send SMS when that confirmation step did not happen.
- Keep receipts outside git if they include private billing details, or add redacted screenshots only if the submission expects them in the repo.
