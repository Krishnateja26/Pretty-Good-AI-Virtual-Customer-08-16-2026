"""The media bridge: Twilio Media Streams <-> OpenAI Realtime.

This is the hot path of the whole harness. Two WebSockets are pumped
concurrently and every byte of audio passes through here, so the module is
written to do as little as possible per frame:

    Twilio  --(mu-law b64)-->  input_audio_buffer.append  -->  OpenAI
    Twilio  <--(mu-law b64)--  response.output_audio.delta <--  OpenAI

Both legs are ``audio/pcmu`` so no transcoding happens anywhere.

The two pieces of real logic are:

* **Barge-in.** When the agent starts speaking while our patient is still
  talking, we drop the audio Twilio has buffered *and* tell the model how much
  of its own turn was actually heard, so its conversation state matches reality.
  Skipping the second half is the classic bug that makes a voice bot repeat
  itself after every interruption.

* **Playback accounting.** Twilio ``mark`` acknowledgements tell us when audio
  has really been played out on the line, as opposed to merely generated. That
  distinction is what makes the latency numbers in the evaluation trustworthy.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import websockets
from websockets.exceptions import ConnectionClosed

from pgai_tester.config import Settings
from pgai_tester.realtime.prompt import build_greeting_nudge
from pgai_tester.realtime.session import (
    build_session_update,
    realtime_headers,
    realtime_url,
)
from pgai_tester.scenarios.models import Scenario
from pgai_tester.utils.events import EventLog

log = logging.getLogger("pgai_tester.bridge")

# Realtime events that are pure noise at INFO level but useful in the JSONL log.
_VERBOSE_EVENTS = frozenset(
    {
        "response.output_audio.delta",
        "response.output_audio_transcript.delta",
        "response.output_text.delta",
        "response.function_call_arguments.delta",
        "conversation.item.retrieve",
        "rate_limits.updated",
    }
)

# How long the line may stay silent after connecting before the patient opens
# the conversation itself. Long enough not to talk over the agent's greeting.
GREETING_NUDGE_AFTER_SECONDS = 4.0

# Grace period for the patient's goodbye audio to finish playing before we hang
# up after an end_call tool call.
HANGUP_DRAIN_TIMEOUT = 6.0


@dataclass
class Utterance:
    """One side's speech, as reported live by the Realtime API."""

    speaker: str  # "agent" or "patient"
    text: str
    started_at: float
    ended_at: float
    item_id: str | None = None


@dataclass
class CallMetrics:
    """Conversation-quality measurements collected during the call."""

    connected_at: float = 0.0
    ended_at: float = 0.0
    agent_turns: int = 0
    patient_turns: int = 0
    interruptions_by_agent: int = 0
    interruptions_by_patient: int = 0
    agent_speech_seconds: float = 0.0
    patient_speech_seconds: float = 0.0
    # Time from the agent finishing to our patient's first audio byte. This is
    # *our* responsiveness and it is what makes the call feel natural.
    patient_response_latencies_ms: list[float] = field(default_factory=list)
    # Time from our patient's audio finishing playback to the agent speaking.
    # This is the system under test, and slow values are a reportable defect.
    agent_response_latencies_ms: list[float] = field(default_factory=list)
    longest_silence_seconds: float = 0.0
    realtime_errors: list[str] = field(default_factory=list)

    def duration_seconds(self) -> float:
        if not self.connected_at or not self.ended_at:
            return 0.0
        return round(self.ended_at - self.connected_at, 2)

    def summary(self) -> dict[str, Any]:
        def _mean(values: list[float]) -> float | None:
            return round(sum(values) / len(values), 1) if values else None

        def _pct(values: list[float], q: float) -> float | None:
            if not values:
                return None
            ordered = sorted(values)
            idx = min(len(ordered) - 1, int(q * len(ordered)))
            return round(ordered[idx], 1)

        return {
            "duration_seconds": self.duration_seconds(),
            "agent_turns": self.agent_turns,
            "patient_turns": self.patient_turns,
            "total_turns": self.agent_turns + self.patient_turns,
            "interruptions_by_agent": self.interruptions_by_agent,
            "interruptions_by_patient": self.interruptions_by_patient,
            "agent_speech_seconds": round(self.agent_speech_seconds, 1),
            "patient_speech_seconds": round(self.patient_speech_seconds, 1),
            "patient_response_latency_ms_mean": _mean(self.patient_response_latencies_ms),
            "patient_response_latency_ms_p90": _pct(self.patient_response_latencies_ms, 0.9),
            "agent_response_latency_ms_mean": _mean(self.agent_response_latencies_ms),
            "agent_response_latency_ms_p90": _pct(self.agent_response_latencies_ms, 0.9),
            "longest_silence_seconds": round(self.longest_silence_seconds, 1),
            "realtime_error_count": len(self.realtime_errors),
        }


@dataclass
class CallOutcome:
    """Everything the bridge learned, handed back to the orchestrator."""

    ended_reason: str = "unknown"
    end_call_reason: str | None = None
    patient_reported_success: bool | None = None
    metrics: CallMetrics = field(default_factory=CallMetrics)
    utterances: list[Utterance] = field(default_factory=list)
    stream_sid: str | None = None
    call_sid: str | None = None


async def _open_realtime(settings: Settings):
    """Open the Realtime socket, tolerating both websockets header spellings."""
    url = realtime_url(settings)
    headers = realtime_headers(settings)
    try:
        return await websockets.connect(url, additional_headers=headers, max_size=None)
    except TypeError:  # websockets < 14
        return await websockets.connect(url, extra_headers=headers, max_size=None)


class MediaBridge:
    """Bridges one Twilio media stream to one Realtime patient session."""

    def __init__(
        self,
        *,
        twilio_ws: Any,
        scenario: Scenario,
        settings: Settings,
        events: EventLog,
        hangup: Callable[[str], Awaitable[None]],
    ) -> None:
        self.twilio_ws = twilio_ws
        self.scenario = scenario
        self.settings = settings
        self.events = events
        self.hangup = hangup

        self.outcome = CallOutcome()
        self.metrics = self.outcome.metrics

        # --- playback accounting -----------------------------------------
        # Twilio stamps every inbound media frame with a monotonically
        # increasing millisecond offset. We use that clock (not wall time) to
        # measure how much of our own audio has actually reached the line.
        self._latest_media_ms: int = 0
        self._response_start_ms: int | None = None
        self._last_assistant_item: str | None = None
        self._mark_queue: list[str] = []
        self._mark_seq = 0
        # True once the model has finished *generating* the current turn. An
        # empty mark queue only means playback has drained if generation also
        # finished -- otherwise the queue is merely momentarily ahead of the
        # next delta, which would otherwise be misread as the turn ending.
        self._response_audio_complete = False

        # --- conversation state ------------------------------------------
        self._agent_speaking_since: float | None = None
        self._patient_playing_since: float | None = None
        self._patient_playback_finished_at: float | None = None
        self._agent_stopped_at: float | None = None
        self._awaiting_patient_first_audio = False
        self._last_activity_at: float = time.monotonic()

        self._openai_ws: Any = None
        self._closing = asyncio.Event()
        self._hangup_requested = False
        self._greeting_nudged = False
        self._agent_ever_spoke = False

    # ------------------------------------------------------------------ run

    async def run(self) -> CallOutcome:
        """Pump both sockets until the call ends."""
        self.metrics.connected_at = time.monotonic()
        try:
            async with await _open_realtime(self.settings) as openai_ws:
                self._openai_ws = openai_ws
                await self._configure_session()
                await asyncio.gather(
                    self._pump_twilio_to_openai(),
                    self._pump_openai_to_twilio(),
                    self._watchdog(),
                    return_exceptions=True,
                )
        except asyncio.CancelledError:
            log.info("bridge cancelled during shutdown")
            self.outcome.ended_reason = "shutdown"
        except Exception as exc:
            log.exception("bridge failed")
            self.events.emit("bridge.error", error=str(exc), error_type=type(exc).__name__)
            self.outcome.ended_reason = f"bridge_error: {exc}"
        finally:
            self.metrics.ended_at = time.monotonic()
            self.events.emit("call.metrics", **self.metrics.summary())
        return self.outcome

    async def _configure_session(self) -> None:
        payload = build_session_update(self.scenario, self.settings)
        await self._openai_ws.send(json.dumps(payload))
        # Record the configuration but not the full prompt, which is long and
        # already reproducible from the scenario file.
        session = payload["session"]
        self.events.emit(
            "realtime.session.configured",
            model=session["model"],
            voice=session["audio"]["output"]["voice"],
            turn_detection=session["audio"]["input"]["turn_detection"],
            instructions_chars=len(session["instructions"]),
        )

    # ------------------------------------------------- Twilio -> OpenAI

    async def _pump_twilio_to_openai(self) -> None:
        try:
            async for raw in self.twilio_ws.iter_text():
                message = json.loads(raw)
                event = message.get("event")

                if event == "media":
                    self._latest_media_ms = int(message["media"]["timestamp"])
                    await self._openai_ws.send(
                        json.dumps(
                            {
                                "type": "input_audio_buffer.append",
                                "audio": message["media"]["payload"],
                            }
                        )
                    )

                elif event == "start":
                    start = message["start"]
                    self.outcome.stream_sid = start["streamSid"]
                    self.outcome.call_sid = start.get("callSid")
                    self._response_start_ms = None
                    self.events.emit(
                        "twilio.stream.start",
                        stream_sid=start["streamSid"],
                        call_sid=start.get("callSid"),
                        media_format=start.get("mediaFormat"),
                    )

                elif event == "mark":
                    self._on_mark_ack()

                elif event == "stop":
                    self.events.emit("twilio.stream.stop")
                    # The stream always stops last, including after a clean
                    # hangup we asked for. Overwriting a reason we already know
                    # would relabel every natural goodbye as a dropped stream.
                    if self.outcome.ended_reason == "unknown":
                        self.outcome.ended_reason = "twilio_stream_stopped"
                    self._closing.set()
                    break

        except ConnectionClosed:
            self.events.emit("twilio.ws.closed")
            if self.outcome.ended_reason == "unknown":
                self.outcome.ended_reason = "twilio_ws_closed"
        except Exception as exc:
            self.events.emit("twilio.pump.error", error=str(exc))
            log.exception("twilio pump failed")
        finally:
            self._closing.set()

    # ------------------------------------------------- OpenAI -> Twilio

    async def _pump_openai_to_twilio(self) -> None:
        try:
            async for raw in self._openai_ws:
                message = json.loads(raw)
                await self._handle_realtime_event(message)
                if self._closing.is_set():
                    break
        except ConnectionClosed:
            self.events.emit("realtime.ws.closed")
            if self.outcome.ended_reason == "unknown":
                self.outcome.ended_reason = "realtime_ws_closed"
        except Exception as exc:
            self.events.emit("realtime.pump.error", error=str(exc))
            log.exception("realtime pump failed")
        finally:
            self._closing.set()

    async def _handle_realtime_event(self, message: dict[str, Any]) -> None:
        etype = message.get("type", "")
        now = time.monotonic()
        self._last_activity_at = now

        if etype not in _VERBOSE_EVENTS:
            self.events.emit(f"realtime.{etype}", raw_type=etype)

        # ---- audio out ------------------------------------------------
        if etype == "response.output_audio.delta":
            await self._forward_patient_audio(message, now)
            return

        if etype == "response.output_audio.done":
            # Generation finished. Playback has not — the mark queue decides
            # that, and it is the mark handler that closes out the turn.
            self._response_audio_complete = True
            return

        # ---- the agent started speaking -------------------------------
        if etype == "input_audio_buffer.speech_started":
            self._agent_ever_spoke = True
            self._agent_speaking_since = now
            if self._patient_playback_finished_at is not None:
                latency_ms = (now - self._patient_playback_finished_at) * 1000
                # Ignore absurd values from long think-pauses on our side.
                if 0 < latency_ms < 30_000:
                    self.metrics.agent_response_latencies_ms.append(latency_ms)
                    self.events.emit("agent.response.latency", latency_ms=round(latency_ms, 1))
                self._patient_playback_finished_at = None
            await self._handle_barge_in(now)
            return

        # ---- the agent stopped speaking -------------------------------
        if etype == "input_audio_buffer.speech_stopped":
            if self._agent_speaking_since is not None:
                self.metrics.agent_speech_seconds += now - self._agent_speaking_since
                self._agent_speaking_since = None
            self._agent_stopped_at = now
            self._awaiting_patient_first_audio = True
            return

        # ---- transcripts ----------------------------------------------
        if etype == "conversation.item.input_audio_transcription.completed":
            text = (message.get("transcript") or "").strip()
            if text:
                self.metrics.agent_turns += 1
                self.outcome.utterances.append(
                    Utterance(
                        speaker="agent",
                        text=text,
                        started_at=self._agent_stopped_at or now,
                        ended_at=now,
                        item_id=message.get("item_id"),
                    )
                )
                self.events.emit("transcript.agent", text=text, item_id=message.get("item_id"))
            return

        if etype == "response.output_audio_transcript.done":
            text = (message.get("transcript") or "").strip()
            if text:
                self.metrics.patient_turns += 1
                self.outcome.utterances.append(
                    Utterance(
                        speaker="patient",
                        text=text,
                        started_at=now,
                        ended_at=now,
                        item_id=message.get("item_id"),
                    )
                )
                self.events.emit("transcript.patient", text=text, item_id=message.get("item_id"))
            return

        # ---- tool call: the patient wants to hang up -------------------
        if etype == "response.function_call_arguments.done":
            await self._handle_function_call(message)
            return

        if etype == "response.done":
            await self._scan_response_for_tool_calls(message)
            return

        # ---- errors ----------------------------------------------------
        if etype == "error":
            detail = message.get("error", {})
            text = f"{detail.get('type')}: {detail.get('message')}"
            self.metrics.realtime_errors.append(text)
            self.events.emit("realtime.error", detail=detail)
            log.error("realtime error: %s", text)
            return

    async def _forward_patient_audio(self, message: dict[str, Any], now: float) -> None:
        """Relay one audio delta to Twilio and keep playback accounting straight."""
        delta = message.get("delta")
        if not delta or not self.outcome.stream_sid:
            return

        if self._awaiting_patient_first_audio and self._agent_stopped_at is not None:
            latency_ms = (now - self._agent_stopped_at) * 1000
            if 0 < latency_ms < 30_000:
                self.metrics.patient_response_latencies_ms.append(latency_ms)
                self.events.emit("patient.response.latency", latency_ms=round(latency_ms, 1))
            self._awaiting_patient_first_audio = False

        if self._response_start_ms is None:
            self._response_start_ms = self._latest_media_ms
            self._patient_playing_since = now
            self._response_audio_complete = False
            self.events.emit("patient.speech.started")

        item_id = message.get("item_id")
        if item_id:
            self._last_assistant_item = item_id

        # The payload is already mu-law base64 in exactly Twilio's shape.
        await self.twilio_ws.send_text(
            json.dumps(
                {
                    "event": "media",
                    "streamSid": self.outcome.stream_sid,
                    "media": {"payload": delta},
                }
            )
        )
        await self._send_mark()

    def _on_mark_ack(self) -> None:
        """Twilio has played the audio preceding one of our marks.

        An empty mark queue on its own does not mean the turn is over — the
        queue is routinely empty for a moment while generation catches up. The
        turn has only genuinely ended when generation has finished *and* every
        queued frame has been played out.

        Closing the turn out here is also what makes the *next* barge-in
        truncate correctly. ``_response_start_ms`` is the origin for
        ``audio_end_ms``; carrying a stale value into the following turn would
        compute the truncation point from the wrong response, and the model's
        history would then disagree with what the caller actually heard.
        """
        if self._mark_queue:
            self._mark_queue.pop(0)

        if self._mark_queue or not self._response_audio_complete:
            return
        if self._patient_playing_since is None:
            return

        now = time.monotonic()
        self.metrics.patient_speech_seconds += now - self._patient_playing_since
        self._patient_playing_since = None
        self._patient_playback_finished_at = now
        self._response_start_ms = None
        self._last_assistant_item = None
        self._response_audio_complete = False
        self.events.emit("patient.playback.finished")

    async def _send_mark(self) -> None:
        self._mark_seq += 1
        name = f"pt-{self._mark_seq}"
        self._mark_queue.append(name)
        await self.twilio_ws.send_text(
            json.dumps(
                {
                    "event": "mark",
                    "streamSid": self.outcome.stream_sid,
                    "mark": {"name": name},
                }
            )
        )

    async def _handle_barge_in(self, now: float) -> None:
        """The agent started talking. If we were mid-sentence, yield the floor.

        Two things must happen together. Clearing Twilio's buffer stops the
        audio the caller would otherwise keep hearing; truncating the Realtime
        item tells the model how much of its turn was actually delivered. Doing
        only the first leaves the model believing it said things nobody heard.
        """
        if not self._mark_queue or self._response_start_ms is None:
            return

        elapsed_ms = max(0, self._latest_media_ms - self._response_start_ms)
        self.metrics.interruptions_by_agent += 1

        if self._last_assistant_item:
            await self._openai_ws.send(
                json.dumps(
                    {
                        "type": "conversation.item.truncate",
                        "item_id": self._last_assistant_item,
                        "content_index": 0,
                        "audio_end_ms": elapsed_ms,
                    }
                )
            )

        await self.twilio_ws.send_text(
            json.dumps({"event": "clear", "streamSid": self.outcome.stream_sid})
        )

        self.events.emit(
            "barge_in.agent_interrupted_patient",
            truncated_item=self._last_assistant_item,
            audio_end_ms=elapsed_ms,
        )

        if self._patient_playing_since is not None:
            self.metrics.patient_speech_seconds += now - self._patient_playing_since
            self._patient_playing_since = None

        self._mark_queue.clear()
        self._last_assistant_item = None
        self._response_start_ms = None
        self._response_audio_complete = False
        self._patient_playback_finished_at = None

    async def _handle_function_call(self, message: dict[str, Any]) -> None:
        if message.get("name") != "end_call":
            return
        try:
            args = json.loads(message.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        await self._request_hangup(
            reason=str(args.get("reason", "")),
            success=args.get("got_what_i_wanted"),
        )

    async def _scan_response_for_tool_calls(self, message: dict[str, Any]) -> None:
        """Fallback path in case the granular tool event was missed."""
        for item in message.get("response", {}).get("output", []) or []:
            if item.get("type") == "function_call" and item.get("name") == "end_call":
                try:
                    args = json.loads(item.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                await self._request_hangup(
                    reason=str(args.get("reason", "")),
                    success=args.get("got_what_i_wanted"),
                )

    async def _request_hangup(self, *, reason: str, success: bool | None) -> None:
        if self._hangup_requested:
            return
        self._hangup_requested = True
        self.outcome.end_call_reason = reason
        self.outcome.patient_reported_success = success
        self.outcome.ended_reason = "patient_ended_call"
        self.events.emit("patient.end_call", reason=reason, got_what_i_wanted=success)

        # Let the goodbye finish playing before we tear the call down.
        deadline = time.monotonic() + HANGUP_DRAIN_TIMEOUT
        while self._mark_queue and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.4)

        await self.hangup("patient_ended_call")
        self._closing.set()

    # -------------------------------------------------------- watchdog

    async def _watchdog(self) -> None:
        """Enforce the duration cap and open the conversation on a silent line."""
        limit = min(self.settings.max_call_seconds, self.scenario.max_duration_seconds)
        start = time.monotonic()
        last_seen_activity = start

        while not self._closing.is_set():
            await asyncio.sleep(0.5)
            now = time.monotonic()
            elapsed = now - start

            if elapsed > limit:
                self.events.emit("watchdog.max_duration", limit_seconds=limit)
                self.outcome.ended_reason = "max_duration_reached"
                await self.hangup("max_duration_reached")
                self._closing.set()
                return

            # Nobody has said anything since the line connected: open it.
            if (
                not self._greeting_nudged
                and not self._agent_ever_spoke
                and self.outcome.stream_sid
                and elapsed > GREETING_NUDGE_AFTER_SECONDS
            ):
                self._greeting_nudged = True
                self.events.emit("patient.greeting_nudge")
                await self._openai_ws.send(
                    json.dumps(
                        {
                            "type": "conversation.item.create",
                            "item": {
                                "type": "message",
                                "role": "user",
                                "content": [
                                    {
                                        "type": "input_text",
                                        "text": build_greeting_nudge(self.scenario),
                                    }
                                ],
                            },
                        }
                    )
                )
                await self._openai_ws.send(json.dumps({"type": "response.create"}))

            # Track the longest dead-air gap for the quality report.
            if self._last_activity_at > last_seen_activity:
                last_seen_activity = self._last_activity_at
            silence = now - last_seen_activity
            self.metrics.longest_silence_seconds = max(
                self.metrics.longest_silence_seconds, silence
            )
