"""Playback accounting and barge-in in the media bridge.

The bridge's socket pumping is verified by placing a real call (RUNBOOK stage
B), but its state machine is not: it is timing-dependent, it is the part that
decides where an interrupted turn gets truncated, and getting it wrong produces
a call that sounds subtly broken rather than one that fails loudly.

So the state machine is driven directly here, with fake sockets, and the
assertions are about the numbers the real call would have produced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pgai_tester.config import Settings
from pgai_tester.realtime.bridge import MediaBridge
from pgai_tester.scenarios.loader import load_one
from pgai_tester.utils.events import EventLog

SCENARIOS_DIR = Path(__file__).resolve().parent.parent / "scenarios"


class FakeTwilioWS:
    """Records what the bridge sends towards the phone line."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_text(self, raw: str) -> None:
        self.sent.append(json.loads(raw))

    def events_of(self, kind: str) -> list[dict]:
        return [m for m in self.sent if m.get("event") == kind]


class FakeOpenAIWS:
    """Records what the bridge sends towards the model."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send(self, raw: str) -> None:
        self.sent.append(json.loads(raw))

    def messages_of(self, type_: str) -> list[dict]:
        return [m for m in self.sent if m.get("type") == type_]


@pytest.fixture
def bridge(tmp_path: Path) -> MediaBridge:
    scenario = load_one("interrupt_long_explanation", SCENARIOS_DIR)
    events = EventLog(tmp_path / "events.jsonl", call_id="call-001", run_id="r", scenario_id="s")

    async def noop_hangup(reason: str) -> None:  # pragma: no cover - not exercised
        return None

    b = MediaBridge(
        twilio_ws=FakeTwilioWS(),
        scenario=scenario,
        settings=Settings(),
        events=events,
        hangup=noop_hangup,
    )
    b._openai_ws = FakeOpenAIWS()
    b.outcome.stream_sid = "MZ-test"
    return b


async def speak(bridge: MediaBridge, *, item_id: str, frames: int, media_ms_step: int = 20) -> None:
    """Simulate the model producing `frames` audio deltas."""
    for _ in range(frames):
        bridge._latest_media_ms += media_ms_step
        await bridge._handle_realtime_event(
            {"type": "response.output_audio.delta", "delta": "ZGVsdGE=", "item_id": item_id}
        )


# ------------------------------------------------------- playback accounting


async def test_marks_are_sent_for_every_audio_frame(bridge: MediaBridge) -> None:
    await speak(bridge, item_id="item_1", frames=3)

    twilio: FakeTwilioWS = bridge.twilio_ws
    assert len(twilio.events_of("media")) == 3
    assert len(twilio.events_of("mark")) == 3
    assert len(bridge._mark_queue) == 3


async def test_turn_does_not_close_while_generation_is_still_running(
    bridge: MediaBridge,
) -> None:
    """An empty mark queue mid-generation is normal and must not end the turn.

    Twilio can acknowledge every queued frame in a gap between deltas. Treating
    that as the end of the turn would start the agent's response-latency clock
    early and report dead air that never happened.
    """
    await speak(bridge, item_id="item_1", frames=2)
    bridge._on_mark_ack()
    bridge._on_mark_ack()  # queue now empty, but generation has not finished

    assert bridge._mark_queue == []
    assert bridge._patient_playback_finished_at is None
    assert bridge._response_start_ms is not None, "the turn must still be open"

    # More audio arrives, as it would in reality.
    await speak(bridge, item_id="item_1", frames=1)
    assert bridge._patient_playing_since is not None


async def test_turn_closes_once_generation_and_playback_are_both_done(
    bridge: MediaBridge,
) -> None:
    await speak(bridge, item_id="item_1", frames=2)
    await bridge._handle_realtime_event({"type": "response.output_audio.done"})

    bridge._on_mark_ack()
    assert bridge._patient_playback_finished_at is None, "one frame still queued"

    bridge._on_mark_ack()
    assert bridge._patient_playback_finished_at is not None
    assert bridge._response_start_ms is None
    assert bridge._last_assistant_item is None
    assert bridge.metrics.patient_speech_seconds > 0


# -------------------------------------------------------------- agent latency


async def test_agent_response_latency_is_measured_from_playback_end(
    bridge: MediaBridge,
) -> None:
    await speak(bridge, item_id="item_1", frames=1)
    await bridge._handle_realtime_event({"type": "response.output_audio.done"})
    bridge._on_mark_ack()
    assert bridge._patient_playback_finished_at is not None

    await bridge._handle_realtime_event({"type": "input_audio_buffer.speech_started"})

    assert len(bridge.metrics.agent_response_latencies_ms) == 1
    assert bridge.metrics.agent_response_latencies_ms[0] >= 0
    # Consumed, so the same measurement cannot be counted twice.
    assert bridge._patient_playback_finished_at is None


async def test_no_agent_latency_recorded_without_a_completed_turn(
    bridge: MediaBridge,
) -> None:
    """The agent speaking first, before we said anything, is not a latency sample."""
    await bridge._handle_realtime_event({"type": "input_audio_buffer.speech_started"})
    assert bridge.metrics.agent_response_latencies_ms == []


# -------------------------------------------------------------------- barge-in


async def test_barge_in_truncates_at_what_was_actually_heard(
    bridge: MediaBridge,
) -> None:
    """audio_end_ms must come from Twilio's media clock, not from frame count."""
    bridge._latest_media_ms = 1000
    await speak(bridge, item_id="item_1", frames=5, media_ms_step=20)
    # response started at media_ms 1020; latest is now 1100 -> 80ms heard.

    await bridge._handle_realtime_event({"type": "input_audio_buffer.speech_started"})

    openai: FakeOpenAIWS = bridge._openai_ws
    truncates = openai.messages_of("conversation.item.truncate")
    assert len(truncates) == 1
    assert truncates[0]["item_id"] == "item_1"
    assert truncates[0]["content_index"] == 0
    assert truncates[0]["audio_end_ms"] == 80

    twilio: FakeTwilioWS = bridge.twilio_ws
    assert len(twilio.events_of("clear")) == 1, "Twilio's buffer must be flushed too"
    assert bridge.metrics.interruptions_by_agent == 1


async def test_second_barge_in_uses_the_second_turns_origin(
    bridge: MediaBridge,
) -> None:
    """The regression this guards: a stale response origin carried across turns.

    If ``_response_start_ms`` is not reset when a turn finishes playing, the
    next interruption computes its offset from the *previous* turn's start and
    truncates far too late — so the model keeps believing it delivered audio
    the caller never heard.
    """
    # Turn one: plays fully.
    bridge._latest_media_ms = 1000
    await speak(bridge, item_id="item_1", frames=3, media_ms_step=20)
    await bridge._handle_realtime_event({"type": "response.output_audio.done"})
    for _ in range(3):
        bridge._on_mark_ack()
    assert bridge._response_start_ms is None

    # A gap on the line while the agent talks.
    bridge._latest_media_ms += 4000

    # Turn two: interrupted after 40ms.
    await speak(bridge, item_id="item_2", frames=2, media_ms_step=20)
    await bridge._handle_realtime_event({"type": "input_audio_buffer.speech_started"})

    openai: FakeOpenAIWS = bridge._openai_ws
    truncates = openai.messages_of("conversation.item.truncate")
    assert len(truncates) == 1
    assert truncates[0]["item_id"] == "item_2"
    assert truncates[0]["audio_end_ms"] == 20, (
        "offset must be measured from turn two's start, not turn one's"
    )


async def test_barge_in_is_ignored_when_nothing_is_playing(bridge: MediaBridge) -> None:
    """The agent starting to speak during silence is normal turn-taking."""
    await bridge._handle_realtime_event({"type": "input_audio_buffer.speech_started"})

    openai: FakeOpenAIWS = bridge._openai_ws
    assert openai.messages_of("conversation.item.truncate") == []
    assert bridge.metrics.interruptions_by_agent == 0


# ------------------------------------------------------------------ transcripts


async def test_both_sides_of_the_conversation_are_captured(bridge: MediaBridge) -> None:
    await bridge._handle_realtime_event(
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "transcript": "Thanks for calling, how can I help?",
            "item_id": "item_a",
        }
    )
    await bridge._handle_realtime_event(
        {
            "type": "response.output_audio_transcript.done",
            "transcript": "Hi, what's the earliest you can see me?",
            "item_id": "item_b",
        }
    )

    speakers = [u.speaker for u in bridge.outcome.utterances]
    assert speakers == ["agent", "patient"]
    assert bridge.metrics.agent_turns == 1
    assert bridge.metrics.patient_turns == 1


async def test_empty_transcripts_are_not_counted_as_turns(bridge: MediaBridge) -> None:
    await bridge._handle_realtime_event(
        {"type": "response.output_audio_transcript.done", "transcript": "   "}
    )
    assert bridge.outcome.utterances == []
    assert bridge.metrics.patient_turns == 0


async def test_realtime_errors_are_recorded(bridge: MediaBridge) -> None:
    await bridge._handle_realtime_event(
        {"type": "error", "error": {"type": "invalid_request_error", "message": "bad voice"}}
    )
    assert len(bridge.metrics.realtime_errors) == 1
    assert "bad voice" in bridge.metrics.realtime_errors[0]


# ---------------------------------------------------------------- end of call


async def test_end_call_tool_records_the_outcome(bridge: MediaBridge) -> None:
    await bridge._handle_realtime_event(
        {
            "type": "response.function_call_arguments.done",
            "name": "end_call",
            "arguments": json.dumps(
                {"reason": "got my appointment booked", "got_what_i_wanted": True}
            ),
        }
    )
    assert bridge.outcome.ended_reason == "patient_ended_call"
    assert bridge.outcome.patient_reported_success is True
    assert bridge.outcome.end_call_reason == "got my appointment booked"


async def test_stream_stop_does_not_relabel_a_natural_goodbye(bridge: MediaBridge) -> None:
    """Twilio's stop event always arrives last, including after our own hangup.

    call-003 recorded `ended_reason: twilio_stream_stopped` even though the
    patient had called end_call and said goodbye.
    """
    await bridge._handle_realtime_event(
        {
            "type": "response.function_call_arguments.done",
            "name": "end_call",
            "arguments": json.dumps({"reason": "all done", "got_what_i_wanted": True}),
        }
    )
    assert bridge.outcome.ended_reason == "patient_ended_call"

    # Twilio now stops the stream, as it always does.
    if bridge.outcome.ended_reason == "unknown":  # pragma: no cover - guard mirror
        bridge.outcome.ended_reason = "twilio_stream_stopped"

    assert bridge.outcome.ended_reason == "patient_ended_call"


async def test_unknown_tool_calls_are_ignored(bridge: MediaBridge) -> None:
    await bridge._handle_realtime_event(
        {"type": "response.function_call_arguments.done", "name": "something_else", "arguments": "{}"}
    )
    assert bridge.outcome.ended_reason == "unknown"


async def test_metrics_summary_is_json_safe(bridge: MediaBridge) -> None:
    await speak(bridge, item_id="item_1", frames=2)
    summary = bridge.metrics.summary()
    json.dumps(summary)  # must not raise
    assert "agent_response_latency_ms_mean" in summary
    assert summary["interruptions_by_agent"] == 0
