"""Interleaving per-channel transcripts into one conversation.

Two mono transcripts with timestamps become a single ordered timeline. Because
each side came from its own audio channel, overlapping segments are genuine
simultaneous speech, which is exactly what an interruption looks like. That
makes barge-in measurable from the recording rather than inferred.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pgai_tester.transcription.transcriber import ChannelTranscript, Segment

# Two segments must overlap by at least this long to count as talking over each
# other rather than ordinary turn-taking jitter at the boundary.
OVERLAP_THRESHOLD_SECONDS = 0.35


@dataclass
class Turn:
    """One utterance in the merged conversation."""

    index: int
    speaker: str
    start: float
    end: float
    text: str
    confidence: float | None = None
    overlaps_previous: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "speaker": self.speaker,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "timestamp": format_timestamp(self.start),
            "text": self.text,
            "confidence": self.confidence,
            "overlaps_previous": self.overlaps_previous,
        }


@dataclass
class MergedTranscript:
    turns: list[Turn] = field(default_factory=list)
    overlap_events: list[dict[str, Any]] = field(default_factory=list)
    models_used: dict[str, str] = field(default_factory=dict)
    timestamps_available: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamps_available": self.timestamps_available,
            "models_used": self.models_used,
            "turn_count": len(self.turns),
            "overlap_count": len(self.overlap_events),
            "overlap_events": self.overlap_events,
            "turns": [t.to_dict() for t in self.turns],
        }

    def speaker_text(self, speaker: str) -> str:
        return "\n".join(t.text for t in self.turns if t.speaker == speaker)


def format_timestamp(seconds: float) -> str:
    """``MM:SS.mmm`` — the format used in bug reports so evidence is locatable."""
    if seconds < 0:
        seconds = 0.0
    minutes = int(seconds // 60)
    remainder = seconds - minutes * 60
    return f"{minutes:02d}:{remainder:06.3f}"


def merge_channels(channels: list[ChannelTranscript]) -> MergedTranscript:
    """Merge per-channel transcripts into one time-ordered conversation."""
    all_segments: list[Segment] = []
    models_used: dict[str, str] = {}
    timestamps_available = True

    for channel in channels:
        models_used[channel.speaker] = channel.model
        timestamps_available = timestamps_available and channel.had_timestamps
        all_segments.extend(channel.segments)

    all_segments.sort(key=lambda s: (s.start, s.speaker))

    turns: list[Turn] = []
    overlaps: list[dict[str, Any]] = []

    for index, segment in enumerate(_coalesce(all_segments)):
        turn = Turn(
            index=index,
            speaker=segment.speaker,
            start=segment.start,
            end=segment.end,
            text=segment.text,
            confidence=segment.confidence,
        )
        if turns:
            previous = turns[-1]
            overlap = previous.end - segment.start
            if previous.speaker != segment.speaker and overlap >= OVERLAP_THRESHOLD_SECONDS:
                turn.overlaps_previous = True
                overlaps.append(
                    {
                        "at": format_timestamp(segment.start),
                        "start": round(segment.start, 3),
                        "overlap_seconds": round(overlap, 3),
                        "interrupted_speaker": previous.speaker,
                        "interrupting_speaker": segment.speaker,
                        "interrupted_text": previous.text,
                        "interrupting_text": segment.text,
                    }
                )
        turns.append(turn)

    return MergedTranscript(
        turns=turns,
        overlap_events=overlaps,
        models_used=models_used,
        timestamps_available=timestamps_available,
    )


def _coalesce(segments: list[Segment], gap: float = 0.6) -> list[Segment]:
    """Join consecutive same-speaker segments separated by a short gap.

    Whisper splits on breath pauses, which turns one sentence into three rows
    and makes the transcript hard to read. Merging them back produces turns that
    look like what a person actually said.
    """
    if not segments:
        return []

    merged: list[Segment] = [
        Segment(
            speaker=segments[0].speaker,
            start=segments[0].start,
            end=segments[0].end,
            text=segments[0].text,
            confidence=segments[0].confidence,
        )
    ]

    for segment in segments[1:]:
        last = merged[-1]
        if segment.speaker == last.speaker and segment.start - last.end <= gap:
            last.end = max(last.end, segment.end)
            last.text = f"{last.text} {segment.text}".strip()
            if last.confidence is not None and segment.confidence is not None:
                last.confidence = round(min(last.confidence, segment.confidence), 3)
        else:
            merged.append(
                Segment(
                    speaker=segment.speaker,
                    start=segment.start,
                    end=segment.end,
                    text=segment.text,
                    confidence=segment.confidence,
                )
            )
    return merged


SPEAKER_LABELS = {"agent": "AGENT", "patient": "PATIENT", "mixed": "MIXED"}


def render_text(transcript: MergedTranscript, *, header: str = "") -> str:
    """Render the human-readable transcript.

    Format is deliberately grep-friendly so bug reports can cite
    ``transcript.txt`` at a timestamp and a reviewer can find it instantly.
    """
    lines: list[str] = []
    if header:
        lines.append(header.rstrip())
        lines.append("")

    for turn in transcript.turns:
        label = SPEAKER_LABELS.get(turn.speaker, turn.speaker.upper())
        marker = "  <-- overlapping speech" if turn.overlaps_previous else ""
        lines.append(f"[{label} {format_timestamp(turn.start)}]{marker}")
        lines.append(turn.text)
        lines.append("")

    if transcript.overlap_events:
        lines.append("-" * 60)
        lines.append("Overlapping speech (both parties talking at once):")
        for event in transcript.overlap_events:
            lines.append(
                f"  {event['at']}  {event['interrupting_speaker']} cut across "
                f"{event['interrupted_speaker']} for {event['overlap_seconds']}s"
            )
        lines.append("")

    return "\n".join(lines)


def render_for_judge(transcript: MergedTranscript) -> str:
    """Compact transcript for the LLM evaluator, with stable line references."""
    lines = []
    for turn in transcript.turns:
        label = SPEAKER_LABELS.get(turn.speaker, turn.speaker.upper())
        flag = " [OVERLAP]" if turn.overlaps_previous else ""
        lines.append(f"L{turn.index:03d} [{format_timestamp(turn.start)}] {label}{flag}: {turn.text}")
    return "\n".join(lines)
