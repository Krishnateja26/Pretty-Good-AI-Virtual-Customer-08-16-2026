"""OpenAI Realtime session configuration.

Audio is carried end-to-end as G.711 mu-law at 8 kHz (``audio/pcmu``), which is
exactly what Twilio Media Streams speaks. Keeping the format identical on both
sides removes every transcode step from the hot path — no resampling, no codec
conversion, no added latency, and no opportunity for sample-rate bugs.
"""

from __future__ import annotations

from typing import Any

from pgai_tester.config import Settings
from pgai_tester.realtime.prompt import build_patient_prompt
from pgai_tester.scenarios.models import Scenario

REALTIME_WS_URL = "wss://api.openai.com/v1/realtime"

# Tool the simulated patient calls to hang up. Giving the model an explicit way
# to end the call is what produces natural goodbyes instead of watchdog cutoffs.
END_CALL_TOOL: dict[str, Any] = {
    "type": "function",
    "name": "end_call",
    "description": (
        "Hang up the phone. This tool is silent, so call it only after your immediately "
        "previous spoken sentence said a natural goodbye out loud, such as 'thanks, bye'. "
        "Use it when you have got what you called for, when it is clear you will not "
        "get it, or when the receptionist has ended the conversation."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "reason": {
                "type": "string",
                "description": "Why you are hanging up, in one short sentence.",
            },
            "got_what_i_wanted": {
                "type": "boolean",
                "description": "True if the thing you called about was actually resolved.",
            },
        },
        "required": ["reason", "got_what_i_wanted"],
        "additionalProperties": False,
    },
}


def build_turn_detection(settings: Settings) -> dict[str, Any]:
    """Turn detection governs when we decide the *agent* has finished speaking.

    This is the single highest-impact setting for conversational feel. Semantic
    VAD waits for a semantically complete utterance rather than a fixed silence
    window, which stops the patient from cutting in during the agent's natural
    mid-sentence pauses.
    """
    if settings.turn_detection_mode == "server_vad":
        return {
            "type": "server_vad",
            "threshold": 0.5,
            "prefix_padding_ms": 300,
            "silence_duration_ms": settings.server_vad_silence_ms,
            "create_response": True,
            "interrupt_response": True,
        }
    return {
        "type": "semantic_vad",
        "eagerness": settings.turn_detection_eagerness,
        "create_response": True,
        "interrupt_response": True,
    }


def build_audio_input(settings: Settings) -> dict[str, Any]:
    """Input-side audio config, including the optional live transcription.

    Transcribing the agent live is a *cross-check* on the authoritative
    post-call transcript, not the source of evidence. It is billed per call, so
    it uses the cheapest capable model and can be switched off entirely.
    """
    audio_input: dict[str, Any] = {
        "format": {"type": "audio/pcmu"},
        "turn_detection": build_turn_detection(settings),
    }
    if settings.realtime_transcribe_model.strip().lower() not in {"off", "none", ""}:
        audio_input["transcription"] = {"model": settings.realtime_transcribe_model}
    return audio_input


def build_session_update(scenario: Scenario, settings: Settings) -> dict[str, Any]:
    """The first message we send after the Realtime socket opens."""
    return {
        "type": "session.update",
        "session": {
            "type": "realtime",
            "model": settings.realtime_model,
            "output_modalities": ["audio"],
            "instructions": build_patient_prompt(scenario, settings.prompts_dir),
            "audio": {
                "input": build_audio_input(settings),
                "output": {
                    "format": {"type": "audio/pcmu"},
                    "voice": settings.realtime_voice,
                    "speed": settings.patient_speed,
                },
            },
            "tools": [END_CALL_TOOL],
            "tool_choice": "auto",
        },
    }


def realtime_url(settings: Settings) -> str:
    return f"{REALTIME_WS_URL}?model={settings.realtime_model}"


def realtime_headers(settings: Settings) -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.openai_api_key}"}
