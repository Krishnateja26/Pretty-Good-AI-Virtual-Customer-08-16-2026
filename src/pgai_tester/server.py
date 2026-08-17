"""FastAPI application: media stream endpoint and Twilio callbacks.

The server is deliberately tiny. It owns no business logic — it accepts the
media WebSocket, looks up which call it belongs to, and hands the socket to a
MediaBridge. Everything about *what* the caller says lives in the scenario and
the bridge.

Calls in flight are tracked in an in-process registry rather than a database.
One process places the call and serves its media stream, so a dict is the
correct amount of infrastructure here.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Form, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, PlainTextResponse

from pgai_tester.config import Settings, get_settings
from pgai_tester.realtime.bridge import CallOutcome, MediaBridge
from pgai_tester.scenarios.models import Scenario
from pgai_tester.utils.events import EventLog

log = logging.getLogger("pgai_tester.server")


@dataclass
class ActiveCall:
    """One call the harness is currently running."""

    call_id: str
    run_id: str
    scenario: Scenario
    events: EventLog
    hangup: Callable[[str], Awaitable[None]]
    finished: asyncio.Event = field(default_factory=asyncio.Event)
    outcome: CallOutcome | None = None
    twilio_call_sid: str | None = None
    status_events: list[dict[str, Any]] = field(default_factory=list)
    recording_events: list[dict[str, Any]] = field(default_factory=list)
    stream_connected: asyncio.Event = field(default_factory=asyncio.Event)


class CallRegistry:
    """Maps call_id -> ActiveCall for the lifetime of a run."""

    def __init__(self) -> None:
        self._calls: dict[str, ActiveCall] = {}

    def register(self, call: ActiveCall) -> None:
        self._calls[call.call_id] = call

    def get(self, call_id: str) -> ActiveCall | None:
        return self._calls.get(call_id)

    def by_sid(self, call_sid: str) -> ActiveCall | None:
        for call in self._calls.values():
            if call.twilio_call_sid == call_sid:
                return call
        return None

    def release(self, call_id: str) -> None:
        self._calls.pop(call_id, None)

    def __len__(self) -> int:  # pragma: no cover - diagnostics
        return len(self._calls)


registry = CallRegistry()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="PGAI patient-simulator harness",
        description="Bridges Twilio Media Streams to an OpenAI Realtime simulated patient.",
        version="1.0.0",
    )

    @app.get("/health")
    async def health() -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "active_calls": len(registry),
                "realtime_model": settings.realtime_model,
            }
        )

    @app.websocket("/media/{call_id}")
    async def media_stream(websocket: WebSocket, call_id: str) -> None:
        """Twilio connects here for the life of the call."""
        await websocket.accept()
        active = registry.get(call_id)

        if active is None:
            log.error("media stream for unknown call_id=%s; closing", call_id)
            await websocket.close(code=1008)
            return

        active.stream_connected.set()
        active.events.emit("media_stream.connected")
        log.info("media stream connected for %s", call_id)

        bridge = MediaBridge(
            twilio_ws=websocket,
            scenario=active.scenario,
            settings=settings,
            events=active.events,
            hangup=active.hangup,
        )
        # Publish the outcome object *before* running, not after. The bridge
        # mutates it in place, so the runner sees live state regardless of who
        # wins the race to set `finished` -- on call-002 Twilio's status
        # callback fired first, the runner read `None`, and a complete 181s
        # conversation was recorded as `no_media_stream` with no metrics.
        active.outcome = bridge.outcome
        try:
            await bridge.run()
        except WebSocketDisconnect:
            active.events.emit("media_stream.disconnected")
        except Exception as exc:
            log.exception("media stream failed for %s", call_id)
            active.events.emit("media_stream.error", error=str(exc))
        finally:
            active.events.emit("media_stream.closed")
            active.finished.set()
            await _safe_close(websocket)

    @app.post("/callbacks/status")
    async def call_status(
        request: Request,
        CallSid: str = Form(default=""),
        CallStatus: str = Form(default=""),
    ) -> PlainTextResponse:
        """Twilio call lifecycle events."""
        form = dict(await request.form())
        active = registry.by_sid(CallSid)
        payload = {
            "call_sid": CallSid,
            "status": CallStatus,
            "duration": form.get("CallDuration"),
            "answered_by": form.get("AnsweredBy"),
            "sip_code": form.get("SipResponseCode"),
        }
        if active:
            active.status_events.append(payload)
            active.events.emit("twilio.call_status", **payload)
            if CallStatus in {"completed", "busy", "failed", "no-answer", "canceled"}:
                active.finished.set()
        else:
            log.info("status callback for untracked call %s: %s", CallSid, CallStatus)
        return PlainTextResponse("", status_code=204)

    @app.post("/callbacks/recording")
    async def recording_status(request: Request) -> PlainTextResponse:
        """Twilio recording lifecycle events."""
        form = dict(await request.form())
        call_sid = str(form.get("CallSid", ""))
        payload = {
            "recording_sid": form.get("RecordingSid"),
            "status": form.get("RecordingStatus"),
            "duration": form.get("RecordingDuration"),
            "channels": form.get("RecordingChannels"),
        }
        active = registry.by_sid(call_sid)
        if active:
            active.recording_events.append(payload)
            active.events.emit("twilio.recording_status", **payload)
        else:
            log.info("recording callback for untracked call %s", call_sid)
        return PlainTextResponse("", status_code=204)

    return app


async def _safe_close(websocket: WebSocket) -> None:
    """Close the socket. Twilio hanging up first is the normal case, not an error."""
    with contextlib.suppress(Exception):
        await websocket.close()


app = create_app()
