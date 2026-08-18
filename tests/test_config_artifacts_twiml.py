"""Configuration, artifact storage, TwiML generation and event logging."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pgai_tester.artifacts.store import (
    CallArtifacts,
    allocate_call_id,
    call_dir_name,
    existing_call_ids,
    load_all_calls,
    resolve_call_dir,
)
from pgai_tester.config import PGAI_ASSESSMENT_NUMBER, Settings
from pgai_tester.reporting import render_bug_report
from pgai_tester.scenarios.loader import load_one
from pgai_tester.telephony.twiml import stream_twiml
from pgai_tester.utils.events import EventLog, read_events

SCENARIOS_DIR = Path(__file__).resolve().parent.parent / "scenarios"


# ------------------------------------------------------------------ config


def test_websocket_base_derives_from_https() -> None:
    settings = Settings(public_base_url="https://example.ngrok.app")
    assert settings.websocket_base == "wss://example.ngrok.app"


def test_websocket_base_handles_http_and_bare_hosts() -> None:
    assert Settings(public_base_url="http://localhost:8080").websocket_base == "ws://localhost:8080"
    assert Settings(public_base_url="example.com").websocket_base == "wss://example.com"


def test_trailing_slash_is_stripped() -> None:
    assert Settings(public_base_url="https://x.dev/").public_base_url == "https://x.dev"


def test_missing_settings_are_reported_by_name() -> None:
    missing = Settings(
        openai_api_key="", twilio_account_sid="", twilio_auth_token="", twilio_phone_number="",
        public_base_url="",
    ).missing_for_real_calls()
    assert missing == [
        "OPENAI_API_KEY",
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "TWILIO_PHONE_NUMBER",
        "PUBLIC_BASE_URL",
    ]


def test_fully_configured_settings_report_nothing_missing() -> None:
    settings = Settings(
        openai_api_key="sk-test",
        twilio_account_sid="AC123",
        twilio_auth_token="tok",
        twilio_phone_number="+14155550100",
        public_base_url="https://x.dev",
    )
    assert settings.missing_for_real_calls() == []


def test_offline_analysis_only_needs_openai() -> None:
    assert Settings(openai_api_key="sk-test").missing_for_offline_analysis() == []
    assert Settings(openai_api_key="").missing_for_offline_analysis() == ["OPENAI_API_KEY"]


def test_assessment_number_default_is_the_allowlisted_one() -> None:
    assert Settings().pgai_test_number == PGAI_ASSESSMENT_NUMBER


def test_post_call_transcription_defaults_to_a_timestamped_model() -> None:
    """Segment timestamps are mandatory: the channels are interleaved by time.

    Read with `_env_file=None` so this asserts the shipped default rather than
    whatever the developer happens to have in their own .env.
    """
    assert Settings(_env_file=None).transcribe_model == "whisper-1"


def test_live_transcription_can_be_switched_off() -> None:
    """It is a cross-check, not evidence, so paying for it is optional."""
    from pgai_tester.realtime.session import build_audio_input

    on = build_audio_input(Settings(realtime_transcribe_model="gpt-4o-mini-transcribe"))
    assert on["transcription"] == {"model": "gpt-4o-mini-transcribe"}

    for disabled in ("off", "none", "", "  OFF  "):
        assert "transcription" not in build_audio_input(
            Settings(realtime_transcribe_model=disabled)
        )


def test_live_and_post_call_transcription_are_configured_separately() -> None:
    """They have different jobs, so they must not share one setting."""
    settings = Settings(
        transcribe_model="whisper-1", realtime_transcribe_model="gpt-4o-mini-transcribe"
    )
    from pgai_tester.realtime.session import build_audio_input

    assert build_audio_input(settings)["transcription"]["model"] != settings.transcribe_model


# ------------------------------------------------------------------- twiml


def test_twiml_connects_a_bidirectional_stream() -> None:
    xml = stream_twiml(
        websocket_url="wss://x.ngrok.app/media/call-001",
        call_id="call-001",
        scenario_id="schedule_new_patient_knee",
        run_id="abc123",
    )
    assert "<Connect>" in xml
    assert "<Stream url=\"wss://x.ngrok.app/media/call-001\">" in xml
    assert 'name="scenario_id"' in xml
    assert "schedule_new_patient_knee" in xml


def test_twiml_escapes_attribute_values() -> None:
    """A quote in a parameter must not be able to break out of the attribute."""
    xml = stream_twiml(
        websocket_url="wss://x.dev/media/1",
        call_id='evil" onload="x',
        scenario_id="s",
        run_id="r",
    )
    assert 'onload="x"' not in xml
    assert "&quot;" in xml or "'evil\" onload=\"x'" in xml


# --------------------------------------------------------------- artifacts


def test_call_ids_allocate_sequentially(tmp_path: Path) -> None:
    assert allocate_call_id(tmp_path) == "call-001"
    CallArtifacts("call-001", tmp_path)
    assert allocate_call_id(tmp_path) == "call-002"
    CallArtifacts("call-007", tmp_path, scenario_id="unsupported_insurance_probe")
    assert allocate_call_id(tmp_path) == "call-008"


def test_call_artifact_folder_can_include_scenario_id(tmp_path: Path) -> None:
    artifacts = CallArtifacts(
        "call-007", tmp_path, scenario_id="unsupported_insurance_probe"
    )
    artifacts.write_metadata({"call_id": "call-007"})

    assert artifacts.dir.name == "call-007_unsupported_insurance_probe"
    assert call_dir_name("call-008", "Hours Location Insurance Questions") == (
        "call-008_hours_location_insurance_questions"
    )
    assert resolve_call_dir("call-007", tmp_path) == artifacts.dir


def test_unrelated_directories_are_ignored(tmp_path: Path) -> None:
    (tmp_path / "calls").mkdir(parents=True, exist_ok=True)
    (tmp_path / "calls" / "notes").mkdir()
    CallArtifacts("call-003", tmp_path, scenario_id="hours_location_insurance_questions")
    assert existing_call_ids(tmp_path) == ["call-003"]
    assert allocate_call_id(tmp_path) == "call-004"


def test_metadata_round_trips(tmp_path: Path) -> None:
    artifacts = CallArtifacts("call-001", tmp_path)
    artifacts.write_metadata({"call_id": "call-001", "scenario_id": "x"})
    artifacts.update_metadata(duration=91.5)

    data = artifacts.read_metadata()
    assert data["scenario_id"] == "x"
    assert data["duration"] == 91.5
    assert "updated_at" in data


def test_scenario_snapshot_is_written_and_reloadable(tmp_path: Path) -> None:
    scenario = load_one("schedule_new_patient_knee", SCENARIOS_DIR)
    artifacts = CallArtifacts("call-001", tmp_path)
    artifacts.write_scenario(scenario)

    import yaml

    from pgai_tester.scenarios.models import Scenario

    reloaded = Scenario.model_validate(
        yaml.safe_load(artifacts.scenario_path.read_text(encoding="utf-8"))
    )
    assert reloaded.id == scenario.id
    assert reloaded.assertions.expected_behaviors == scenario.assertions.expected_behaviors


def test_evidence_flags_start_false(tmp_path: Path) -> None:
    artifacts = CallArtifacts("call-001", tmp_path)
    assert not artifacts.has_recording()
    assert not artifacts.has_transcript()
    assert not artifacts.has_evaluation()


def test_load_all_calls_is_sorted(tmp_path: Path) -> None:
    for call_id, scenario_id in (
        ("call-003", "hours_location_insurance_questions"),
        ("call-001", "schedule_new_patient_knee"),
        ("call-002", "weekend_appointment_request"),
    ):
        CallArtifacts(call_id, tmp_path, scenario_id=scenario_id).write_metadata(
            {"call_id": call_id}
        )
    assert [c.call_id for c in load_all_calls(tmp_path)] == ["call-001", "call-002", "call-003"]


# ------------------------------------------------------------------ events


def test_event_log_writes_jsonl_with_correlation_ids(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    with EventLog(path, call_id="call-001", run_id="run-1", scenario_id="s1") as log:
        log.emit("call.placed", call_sid="CA123")
        log.emit("transcript.agent", text="Hello there")

    events = read_events(path)
    assert len(events) == 2
    assert all(e["call_id"] == "call-001" and e["run_id"] == "run-1" for e in events)
    assert events[0]["event"] == "call.placed"
    assert events[1]["text"] == "Hello there"
    assert events[0]["t"] <= events[1]["t"]


def test_event_log_ignores_late_shutdown_events(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    log = EventLog(path, call_id="call-001", run_id="run-1", scenario_id="s1")
    log.emit("before.close")
    log.close()

    log.emit("after.close")

    events = read_events(path)
    assert [e["event"] for e in events] == ["before.close"]


def test_event_log_survives_a_truncated_line(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    path.write_text(json.dumps({"event": "ok"}) + "\n{\"event\": \"trunc", encoding="utf-8")
    assert len(read_events(path)) == 1


def test_read_events_on_missing_file(tmp_path: Path) -> None:
    assert read_events(tmp_path / "nope.jsonl") == []


# --------------------------------------------------------------- reporting


def test_bug_report_renders_without_any_findings(tmp_path: Path) -> None:
    artifacts = CallArtifacts("call-001", tmp_path)
    artifacts.write_metadata({"call_id": "call-001"})
    artifacts.write_json(
        artifacts.evaluation_json,
        {
            "call_id": "call-001",
            "scenario_id": "schedule_new_patient_knee",
            "evaluated_at": "2026-01-01T00:00:00Z",
            "duration_seconds": 95.0,
            "turn_count": 14,
            "deterministic_findings": [],
            "assertion_findings": [],
        },
    )
    report = render_bug_report([artifacts])
    assert "No findings recorded yet" in report
    assert PGAI_ASSESSMENT_NUMBER in report
    assert "call-001" in report


def test_bug_report_includes_evidence_and_paths(tmp_path: Path) -> None:
    artifacts = CallArtifacts("call-002", tmp_path, scenario_id="weekend_appointment_request")
    artifacts.write_metadata({"call_id": "call-002"})
    artifacts.write_json(
        artifacts.evaluation_json,
        {
            "call_id": "call-002",
            "scenario_id": "weekend_appointment_request",
            "evaluated_at": "2026-01-01T00:00:00Z",
            "duration_seconds": 120.0,
            "turn_count": 20,
            "deterministic_findings": [
                {
                    "id": "call-002-det-1",
                    "title": "Booked a closed day",
                    "severity": "high",
                    "category": "scheduling",
                    "confidence": "high",
                    "source": "deterministic",
                    "expected": "decline",
                    "actual": "confirmed Sunday",
                    "why_it_matters": "patient arrives to a locked door",
                    "evidence": [
                        {
                            "timestamp": "01:23.000",
                            "speaker": "agent",
                            "quote": "I've scheduled you for Sunday",
                            "quote_verified": True,
                        }
                    ],
                }
            ],
            "assertion_findings": [],
        },
    )
    report = render_bug_report([artifacts])
    assert "Booked a closed day" in report
    assert "artifacts/calls/call-002_weekend_appointment_request/recording.mp3" in report
    assert "01:23.000" in report
    assert "| high | 1 |" in report


@pytest.mark.parametrize("verified_only", [True, False])
def test_bug_report_verified_only_mode_runs(tmp_path: Path, verified_only: bool) -> None:
    artifacts = CallArtifacts("call-003", tmp_path)
    artifacts.write_metadata({"call_id": "call-003"})
    artifacts.write_json(
        artifacts.evaluation_json,
        {
            "call_id": "call-003",
            "scenario_id": "s",
            "evaluated_at": "2026-01-01T00:00:00Z",
            "deterministic_findings": [],
            "assertion_findings": [],
        },
    )
    assert "Bug report" in render_bug_report([artifacts], verified_only=verified_only)
