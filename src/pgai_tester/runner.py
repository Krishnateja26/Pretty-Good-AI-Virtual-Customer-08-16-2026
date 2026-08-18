"""Call orchestration.

One command should place a real call, capture everything, and leave a complete
artifact directory behind. This module is what makes that true:

    start local server -> place call -> bridge media -> hang up
        -> download recording -> transcribe -> evaluate

The server runs inside the same process as the CLI. That keeps the reviewer's
setup to "start a tunnel, run one command" instead of coordinating two
terminals, and it means the call's lifetime and the server's lifetime are the
same object.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
import uvicorn

from pgai_tester.artifacts.store import CallArtifacts, allocate_call_id
from pgai_tester.config import Settings
from pgai_tester.evaluation.pipeline import evaluate_call, transcribe_call
from pgai_tester.recording.downloader import fetch_recording
from pgai_tester.scenarios.models import Scenario
from pgai_tester.server import ActiveCall, create_app, registry
from pgai_tester.telephony.guard import resolve_caller_id, resolve_destination
from pgai_tester.telephony.twilio_client import TelephonyError, TwilioTelephony
from pgai_tester.telephony.twiml import stream_twiml
from pgai_tester.utils.events import EventLog

log = logging.getLogger("pgai_tester.runner")

# How long to wait for Twilio to connect its media stream after the call is
# created. Ringing plus answer plus stream setup; beyond this something is wrong
# with the tunnel or the number.
STREAM_CONNECT_TIMEOUT = 75.0


class RunnerError(RuntimeError):
    pass


@dataclass
class CallResult:
    call_id: str
    artifacts: CallArtifacts
    twilio_call_sid: str | None
    completed: bool
    ended_reason: str
    duration_seconds: float
    findings: int = 0


class LocalServer:
    """Runs the FastAPI app inside this process for the duration of a run."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> LocalServer:
        config = uvicorn.Config(
            create_app(self.settings),
            host=self.settings.server_host,
            port=self.settings.server_port,
            log_level="warning",
            ws_ping_interval=None,  # Twilio drives its own keepalive
            ws_ping_timeout=None,
        )
        self._server = uvicorn.Server(config)
        self._task = asyncio.create_task(self._server.serve())

        deadline = asyncio.get_running_loop().time() + 15
        while not self._server.started:
            if asyncio.get_running_loop().time() > deadline:
                raise RunnerError(
                    f"local server did not start on "
                    f"{self.settings.server_host}:{self.settings.server_port}"
                )
            await asyncio.sleep(0.05)
        log.info(
            "local server listening on %s:%s",
            self.settings.server_host,
            self.settings.server_port,
        )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._server:
            self._server.should_exit = True
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=10)
            except (TimeoutError, asyncio.CancelledError):  # pragma: no cover
                self._task.cancel()


async def check_tunnel(settings: Settings) -> None:
    """Confirm the public URL actually reaches this process.

    Failing here produces a clear message; failing later produces a call that
    connects, hears nothing, and hangs up — which is much harder to diagnose.
    """
    url = f"{settings.public_base_url}/health"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        raise RunnerError(
            f"PUBLIC_BASE_URL is not reachable: GET {url} failed ({exc}). "
            f"Start a tunnel to port {settings.server_port} and set PUBLIC_BASE_URL to "
            f"its https:// address."
        ) from exc
    if response.status_code != 200:
        raise RunnerError(f"PUBLIC_BASE_URL returned HTTP {response.status_code} for {url}")
    log.info("tunnel verified: %s -> local server", settings.public_base_url)


async def run_call(
    scenario: Scenario,
    settings: Settings,
    *,
    run_id: str | None = None,
    post_process: bool = True,
    use_judge: bool = True,
) -> CallResult:
    """Place one real call for *scenario* and capture all of its artifacts."""
    missing = settings.missing_for_real_calls()
    if missing:
        raise RunnerError(
            "cannot place a real call, missing configuration: "
            + ", ".join(missing)
            + ". Run 'pgai-tester doctor' for details."
        )

    run_id = run_id or uuid.uuid4().hex[:8]
    call_id = allocate_call_id(settings.artifacts_dir)
    artifacts = CallArtifacts(call_id, settings.artifacts_dir, scenario_id=scenario.id)
    artifacts.write_scenario(scenario)

    to_number = resolve_destination(settings.pgai_test_number)
    from_number = resolve_caller_id(settings.twilio_phone_number)

    events = EventLog(artifacts.events_path, call_id=call_id, run_id=run_id, scenario_id=scenario.id)
    telephony = TwilioTelephony(settings)

    artifacts.write_metadata(
        {
            "call_id": call_id,
            "run_id": run_id,
            "scenario_id": scenario.id,
            "scenario_title": scenario.title,
            "scenario_category": scenario.category.value,
            "from_number": from_number,
            "to_number": to_number,
            "realtime_model": settings.realtime_model,
            "realtime_voice": settings.realtime_voice,
            "turn_detection_mode": settings.turn_detection_mode,
            "started_at": datetime.now(UTC).isoformat(),
            "call_completed": False,
        }
    )

    async def hangup(reason: str) -> None:
        active = registry.get(call_id)
        sid = active.twilio_call_sid if active else None
        if not sid:
            log.warning("hangup requested (%s) before a call SID was known", reason)
            return
        events.emit("call.hangup_requested", reason=reason)
        await asyncio.to_thread(telephony.hangup, sid)

    active = ActiveCall(
        call_id=call_id,
        run_id=run_id,
        scenario=scenario,
        events=events,
        hangup=hangup,
    )
    registry.register(active)

    result: CallResult
    try:
        async with LocalServer(settings):
            await check_tunnel(settings)

            twiml = stream_twiml(
                websocket_url=f"{settings.websocket_base}/media/{call_id}",
                call_id=call_id,
                scenario_id=scenario.id,
                run_id=run_id,
            )
            events.emit("call.placing", to=to_number, from_=from_number)

            try:
                placed = await asyncio.to_thread(
                    telephony.place_call,
                    twiml=twiml,
                    status_callback_url=f"{settings.public_base_url}/callbacks/status",
                    recording_callback_url=f"{settings.public_base_url}/callbacks/recording",
                )
            except TelephonyError as exc:
                events.emit("call.place_failed", error=str(exc))
                artifacts.update_metadata(call_completed=False, error=str(exc))
                raise RunnerError(str(exc)) from exc

            active.twilio_call_sid = placed.call_sid
            artifacts.update_metadata(twilio_call_sid=placed.call_sid)
            events.emit("call.placed", call_sid=placed.call_sid, status=placed.status)
            log.info("call %s placed (sid=%s); waiting for media stream", call_id, placed.call_sid)

            try:
                await asyncio.wait_for(
                    active.stream_connected.wait(), timeout=STREAM_CONNECT_TIMEOUT
                )
            except TimeoutError:
                events.emit("call.stream_timeout")
                await hangup("stream_never_connected")
                raise RunnerError(
                    f"Twilio never connected the media stream within "
                    f"{STREAM_CONNECT_TIMEOUT:.0f}s. Check that PUBLIC_BASE_URL points at "
                    f"this machine and that the tunnel forwards WebSocket upgrades."
                ) from None

            limit = min(settings.max_call_seconds, scenario.max_duration_seconds) + 45
            try:
                await asyncio.wait_for(active.finished.wait(), timeout=limit)
            except TimeoutError:
                events.emit("call.wait_timeout", limit_seconds=limit)
                await hangup("orchestrator_timeout")

            # Give Twilio a moment to post the completed status callback.
            await asyncio.sleep(2.0)

        outcome = active.outcome
        metrics = outcome.metrics.summary() if outcome else {}
        ended_reason = outcome.ended_reason if outcome else "no_media_stream"

        artifacts.update_metadata(
            ended_at=datetime.now(UTC).isoformat(),
            call_completed=bool(outcome),
            ended_reason=ended_reason,
            end_call_reason=outcome.end_call_reason if outcome else None,
            patient_reported_success=outcome.patient_reported_success if outcome else None,
            metrics=metrics,
            realtime_transcript=[
                {
                    "speaker": u.speaker,
                    "text": u.text,
                    "item_id": u.item_id,
                }
                for u in (outcome.utterances if outcome else [])
            ],
            status_callbacks=active.status_events,
        )

        result = CallResult(
            call_id=call_id,
            artifacts=artifacts,
            twilio_call_sid=active.twilio_call_sid,
            completed=bool(outcome),
            ended_reason=ended_reason,
            duration_seconds=float(metrics.get("duration_seconds") or 0.0),
        )
    finally:
        registry.release(call_id)
        events.close()

    if post_process and result.twilio_call_sid:
        await asyncio.to_thread(
            _post_process,
            artifacts,
            telephony,
            settings,
            result.twilio_call_sid,
            use_judge,
        )
        evaluation = artifacts.read_json(artifacts.evaluation_json)
        if evaluation:
            result.findings = len(evaluation.get("deterministic_findings", [])) + len(
                evaluation.get("assertion_findings", [])
            ) + len((evaluation.get("judge") or {}).get("bug_candidates", []))

    return result


def _post_process(
    artifacts: CallArtifacts,
    telephony: TwilioTelephony,
    settings: Settings,
    call_sid: str,
    use_judge: bool,
) -> None:
    """Blocking post-call work, run off the event loop."""
    try:
        status = telephony.call_status(call_sid)
        artifacts.update_metadata(twilio_call_status=status)
    except Exception as exc:  # noqa: BLE001
        log.warning("could not fetch call status: %s", exc)

    try:
        recording = fetch_recording(
            call_sid=call_sid,
            artifacts=artifacts,
            telephony=telephony,
            settings=settings,
        )
    except Exception as exc:  # noqa: BLE001
        log.error("recording download failed: %s", exc)
        artifacts.update_metadata(recording_error=str(exc))
        return

    if recording is None:
        log.error("no recording became available for %s", artifacts.call_id)
        artifacts.update_metadata(recording_error="no completed recording found")
        return

    for warning in recording.warnings:
        log.warning("%s: %s", artifacts.call_id, warning)

    try:
        transcribe_call(artifacts, settings, force=True)
    except Exception as exc:  # noqa: BLE001
        log.error("transcription failed: %s", exc)
        artifacts.update_metadata(transcription_error=str(exc))
        return

    try:
        evaluate_call(artifacts, settings, use_judge=use_judge, force=True)
    except Exception as exc:  # noqa: BLE001
        log.error("evaluation failed: %s", exc)
        artifacts.update_metadata(evaluation_error=str(exc))
