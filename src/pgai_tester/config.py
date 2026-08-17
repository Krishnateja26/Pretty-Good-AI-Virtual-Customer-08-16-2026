"""Configuration for the PGAI patient-simulator test harness.

Everything that could differ between machines lives here. Nothing in this module
reads a hard-coded absolute path, so the repository runs from any checkout.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repository root, derived from this file's location: src/pgai_tester/config.py
PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent.parent

# The single phone number this harness is permitted to dial.
#
# This is a deliberate, hard-coded constant rather than a configurable value.
# The challenge authorises calls to exactly one destination, and a misconfigured
# environment variable must never be able to place a real phone call to anyone
# else. See telephony/guard.py for the enforcement path.
PGAI_ASSESSMENT_NUMBER = "+18054398008"
ALLOWED_DESTINATIONS: frozenset[str] = frozenset({PGAI_ASSESSMENT_NUMBER})


class Settings(BaseSettings):
    """Runtime settings, loaded from the environment and an optional .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- OpenAI -----------------------------------------------------------
    openai_api_key: str = Field(default="", description="OpenAI API key.")
    realtime_model: str = Field(
        default="gpt-realtime-2.1",
        description="Speech-to-speech model that voices the simulated patient.",
    )
    realtime_voice: str = Field(
        default="marin",
        description="Realtime output voice used for the simulated patient.",
    )
    transcribe_model: str = Field(
        default="whisper-1",
        description=(
            "Post-call transcription model. Must support verbose_json segment "
            "timestamps, since the channels are interleaved by time."
        ),
    )
    realtime_transcribe_model: str = Field(
        default="gpt-4o-mini-transcribe",
        description=(
            "Model transcribing the agent live during the call. Only a cross-check "
            "against the post-call transcript, so the cheapest capable model is right. "
            "Set to 'off' to disable and save the per-call cost."
        ),
    )
    judge_model: str = Field(
        default="gpt-5.6-sol",
        description="Text model used for the LLM evaluation layer.",
    )

    # --- Twilio -----------------------------------------------------------
    twilio_account_sid: str = Field(default="", description="Twilio Account SID.")
    twilio_auth_token: str = Field(default="", description="Twilio auth token.")
    twilio_phone_number: str = Field(
        default="",
        description="The single caller ID used for every assessment call, in E.164.",
    )

    # --- Destination ------------------------------------------------------
    pgai_test_number: str = Field(
        default=PGAI_ASSESSMENT_NUMBER,
        description="Assessment destination. Must resolve to the allowlisted number.",
    )

    # --- Local server / tunnel -------------------------------------------
    public_base_url: str = Field(
        default="",
        description="Public https:// origin that Twilio can reach (ngrok/cloudflared).",
    )
    server_host: str = Field(default="127.0.0.1", description="Local bind host.")
    server_port: int = Field(default=8080, description="Local bind port.")

    # --- Call behaviour ---------------------------------------------------
    max_call_seconds: int = Field(
        default=210,
        description="Hard watchdog. Calls are hung up after this many seconds.",
    )
    turn_detection_mode: str = Field(
        default="semantic_vad",
        description="'semantic_vad' or 'server_vad' for detecting the agent's end of turn.",
    )
    turn_detection_eagerness: str = Field(
        default="medium",
        description="semantic_vad eagerness: low | medium | high | auto.",
    )
    server_vad_silence_ms: int = Field(
        default=620,
        description="Silence before end-of-turn when turn_detection_mode is server_vad.",
    )
    patient_speed: float = Field(
        default=1.0, description="Realtime output speed multiplier (0.25-1.5)."
    )

    # --- Paths ------------------------------------------------------------
    artifacts_dir: Path = Field(default=REPO_ROOT / "artifacts", description="Artifact root.")
    scenarios_dir: Path = Field(default=REPO_ROOT / "scenarios", description="Scenario root.")
    prompts_dir: Path = Field(default=REPO_ROOT / "prompts", description="Prompt templates.")

    @field_validator("public_base_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    # --- Derived helpers --------------------------------------------------
    @property
    def websocket_base(self) -> str:
        """The wss:// origin Twilio should connect its media stream to."""
        if not self.public_base_url:
            return ""
        if self.public_base_url.startswith("https://"):
            return "wss://" + self.public_base_url[len("https://") :]
        if self.public_base_url.startswith("http://"):
            return "ws://" + self.public_base_url[len("http://") :]
        return "wss://" + self.public_base_url

    def missing_for_real_calls(self) -> list[str]:
        """Names of settings that must be present before a real call can be placed."""
        required = {
            "OPENAI_API_KEY": self.openai_api_key,
            "TWILIO_ACCOUNT_SID": self.twilio_account_sid,
            "TWILIO_AUTH_TOKEN": self.twilio_auth_token,
            "TWILIO_PHONE_NUMBER": self.twilio_phone_number,
            "PUBLIC_BASE_URL": self.public_base_url,
        }
        return [name for name, value in required.items() if not value]

    def missing_for_offline_analysis(self) -> list[str]:
        """Settings required for transcription and evaluation of existing recordings."""
        return [] if self.openai_api_key else ["OPENAI_API_KEY"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear the settings cache. Used by tests that patch the environment."""
    get_settings.cache_clear()
