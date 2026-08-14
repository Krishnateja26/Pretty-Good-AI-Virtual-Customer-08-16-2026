"""Thin wrapper over the Twilio REST API.

Only four things are needed from Twilio: place a call, hang a call up, find the
recording afterwards, and download it. Everything else the harness does happens
over the media stream.

Recording is requested at call-creation time with ``recording_channels="dual"``.
That single flag is what makes the whole evaluation pipeline trustworthy: the
two parties land on separate audio channels, so speaker attribution in the
transcript is a property of the recording rather than the output of a diarisation
model that can be wrong.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
from twilio.base.exceptions import TwilioRestException
from twilio.rest import Client

from pgai_tester.config import Settings
from pgai_tester.telephony.guard import resolve_caller_id, resolve_destination

log = logging.getLogger("pgai_tester.twilio")

API_BASE = "https://api.twilio.com/2010-04-01"


class TelephonyError(RuntimeError):
    """Raised when Twilio refuses an operation."""


@dataclass
class PlacedCall:
    call_sid: str
    to: str
    from_: str
    status: str


@dataclass
class RecordingRef:
    recording_sid: str
    duration_seconds: int
    channels: int


class TwilioTelephony:
    """Outbound calling and recording retrieval for one Twilio account."""

    def __init__(self, settings: Settings) -> None:
        if not settings.twilio_account_sid or not settings.twilio_auth_token:
            raise TelephonyError(
                "Twilio credentials missing. Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN."
            )
        self.settings = settings
        self.account_sid = settings.twilio_account_sid
        self._client = Client(settings.twilio_account_sid, settings.twilio_auth_token)

    # ------------------------------------------------------------- calls

    def place_call(
        self,
        *,
        twiml: str,
        status_callback_url: str | None = None,
        recording_callback_url: str | None = None,
        answer_timeout: int = 30,
    ) -> PlacedCall:
        """Dial the assessment line.

        The destination is resolved through the allowlist guard rather than
        taken from configuration directly, so there is no code path from a
        stray environment variable to a real phone call.
        """
        to = resolve_destination(self.settings.pgai_test_number)
        from_ = resolve_caller_id(self.settings.twilio_phone_number)

        kwargs: dict[str, object] = {
            "to": to,
            "from_": from_,
            "twiml": twiml,
            "record": True,
            "recording_channels": "dual",
            "timeout": answer_timeout,
        }
        if status_callback_url:
            kwargs["status_callback"] = status_callback_url
            kwargs["status_callback_event"] = ["initiated", "ringing", "answered", "completed"]
            kwargs["status_callback_method"] = "POST"
        if recording_callback_url:
            kwargs["recording_status_callback"] = recording_callback_url
            kwargs["recording_status_callback_event"] = ["completed", "absent"]
            kwargs["recording_status_callback_method"] = "POST"

        try:
            call = self._client.calls.create(**kwargs)
        except TwilioRestException as exc:
            raise TelephonyError(f"Twilio refused the call: {exc.msg} (code {exc.code})") from exc

        log.info("placed call %s -> %s (sid=%s)", from_, to, call.sid)
        return PlacedCall(call_sid=call.sid, to=to, from_=from_, status=call.status)

    def hangup(self, call_sid: str) -> None:
        """Complete an in-progress call. Idempotent in practice."""
        try:
            self._client.calls(call_sid).update(status="completed")
            log.info("hung up call %s", call_sid)
        except TwilioRestException as exc:
            # 20009 / 21220 mean the call already finished; that is fine.
            log.info("hangup for %s returned %s (%s)", call_sid, exc.code, exc.msg)

    def call_status(self, call_sid: str) -> dict[str, object]:
        call = self._client.calls(call_sid).fetch()
        return {
            "status": call.status,
            "duration": int(call.duration) if call.duration else 0,
            "start_time": call.start_time.isoformat() if call.start_time else None,
            "end_time": call.end_time.isoformat() if call.end_time else None,
            "price": call.price,
            "price_unit": call.price_unit,
            "answered_by": call.answered_by,
        }

    # -------------------------------------------------------- recordings

    def wait_for_recording(
        self, call_sid: str, *, timeout: float = 120.0, poll_interval: float = 3.0
    ) -> RecordingRef | None:
        """Poll until Twilio finishes writing the recording for *call_sid*.

        Recordings are not available the instant a call ends; Twilio needs a few
        seconds to mix and store them.
        """
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            recordings = self._client.recordings.list(call_sid=call_sid, limit=5)
            for rec in recordings:
                if rec.status == "completed":
                    return RecordingRef(
                        recording_sid=rec.sid,
                        duration_seconds=int(rec.duration or 0),
                        channels=int(rec.channels or 1),
                    )
            time.sleep(poll_interval)
        log.warning("no completed recording for %s within %.0fs", call_sid, timeout)
        return None

    def download_recording(
        self, recording_sid: str, destination: Path, *, fmt: str = "mp3", channels: int = 2
    ) -> Path:
        """Download a recording to *destination*.

        ``fmt="mp3"`` produces the submission artifact. ``fmt="wav"`` produces
        the 16-bit PCM file that the per-channel transcription pipeline splits.
        """
        if fmt not in {"mp3", "wav"}:
            raise ValueError(f"unsupported recording format: {fmt}")

        url = f"{API_BASE}/Accounts/{self.account_sid}/Recordings/{recording_sid}.{fmt}"
        params = {"RequestedChannels": str(channels)}
        destination.parent.mkdir(parents=True, exist_ok=True)

        with httpx.stream(
            "GET",
            url,
            params=params,
            auth=(self.settings.twilio_account_sid, self.settings.twilio_auth_token),
            timeout=120.0,
            follow_redirects=True,
        ) as response:
            if response.status_code != 200:
                response.read()
                raise TelephonyError(
                    f"recording download failed: HTTP {response.status_code} for {fmt}"
                )
            with destination.open("wb") as fh:
                for chunk in response.iter_bytes():
                    fh.write(chunk)

        size = destination.stat().st_size
        log.info("downloaded %s (%s, %d bytes)", destination.name, fmt, size)
        if size == 0:
            raise TelephonyError(f"recording download produced an empty file: {destination}")
        return destination

    def delete_recording(self, recording_sid: str) -> None:
        """Remove a recording from Twilio once it is stored locally."""
        try:
            self._client.recordings(recording_sid).delete()
        except TwilioRestException as exc:
            log.warning("could not delete recording %s: %s", recording_sid, exc.msg)

    # ------------------------------------------------------------ checks

    def verify_credentials(self) -> dict[str, object]:
        """Fetch the account, proving the credentials work."""
        try:
            account = self._client.api.accounts(self.account_sid).fetch()
        except TwilioRestException as exc:
            raise TelephonyError(f"Twilio credentials rejected: {exc.msg}") from exc
        return {"friendly_name": account.friendly_name, "status": account.status}

    def owns_caller_id(self, number: str) -> bool:
        """True if *number* is a Twilio number or a verified outgoing caller ID."""
        normalized = resolve_caller_id(number)
        for owned in self._client.incoming_phone_numbers.list(limit=100):
            if owned.phone_number == normalized:
                return True
        for verified in self._client.outgoing_caller_ids.list(limit=100):
            if verified.phone_number == normalized:
                return True
        return False
