"""Post-call pipeline: recording -> transcript -> evaluation -> bug candidates.

Runs entirely offline against artifacts already on disk, so it can be re-run any
number of times without touching the phone network. That separation is what
makes it cheap to improve the evaluator after the calls have been made.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

from openai import OpenAI

from pgai_tester.artifacts.store import CallArtifacts, resolve_call_dir
from pgai_tester.config import Settings
from pgai_tester.evaluation import assertions, deterministic
from pgai_tester.evaluation.judge import evaluate_with_judge
from pgai_tester.evaluation.schema import CallEvaluation, Finding
from pgai_tester.recording.downloader import analyse_recording
from pgai_tester.recording.wav_tools import AudioError
from pgai_tester.scenarios.loader import load_one
from pgai_tester.scenarios.models import Scenario
from pgai_tester.transcription.merge import (
    MergedTranscript,
    merge_channels,
    reconcile_overlaps,
    render_text,
)
from pgai_tester.transcription.transcriber import ChannelTranscript, transcribe_channel
from pgai_tester.utils.events import read_events

log = logging.getLogger("pgai_tester.pipeline")


class PipelineError(RuntimeError):
    pass


def transcribe_call(
    artifacts: CallArtifacts, settings: Settings, *, force: bool = False
) -> MergedTranscript:
    """Produce transcript.json / transcript.txt from the recording."""
    if artifacts.has_transcript() and not force:
        log.info("%s already transcribed; use --force to redo", artifacts.call_id)
        return _load_transcript(artifacts)

    if not artifacts.recording_wav.exists():
        raise PipelineError(
            f"{artifacts.call_id}: no recording.wav to transcribe. Run "
            f"'pgai-tester fetch-recording --call-id {artifacts.call_id}' first."
        )

    try:
        recording = analyse_recording(artifacts)
    except AudioError as exc:
        raise PipelineError(f"{artifacts.call_id}: {exc}") from exc

    client = OpenAI(api_key=settings.openai_api_key)
    channels: list[ChannelTranscript] = []
    for speaker, path in recording.channel_paths.items():
        log.info("transcribing %s channel of %s", speaker, artifacts.call_id)
        channels.append(
            transcribe_channel(
                client, path, speaker=speaker, model=settings.transcribe_model
            )
        )

    transcript = merge_channels(channels)
    metadata = artifacts.read_metadata()
    reconcile_overlaps(
        transcript, observed_interruptions=observed_interruptions(artifacts, metadata)
    )
    header = _transcript_header(artifacts, metadata, recording.duration_seconds)

    artifacts.write_json(artifacts.transcript_json, transcript.to_dict())
    artifacts.transcript_txt.write_text(render_text(transcript, header=header), encoding="utf-8")
    artifacts.update_metadata(
        transcribed_at=datetime.now(UTC).isoformat(),
        transcription_models=transcript.models_used,
        transcript_turn_count=len(transcript.turns),
    )
    return transcript


def evaluate_call(
    artifacts: CallArtifacts,
    settings: Settings,
    *,
    scenario: Scenario | None = None,
    use_judge: bool = True,
    force: bool = False,
) -> CallEvaluation:
    """Run all evaluation layers over an already-transcribed call."""
    if artifacts.has_evaluation() and not force:
        log.info("%s already evaluated; use --force to redo", artifacts.call_id)
        return CallEvaluation.model_validate(artifacts.read_json(artifacts.evaluation_json))

    metadata = artifacts.read_metadata()
    scenario_id = metadata.get("scenario_id", "")
    if scenario is None:
        scenario = _load_scenario_for_call(artifacts, scenario_id, settings)

    transcript = (
        _load_transcript(artifacts)
        if artifacts.has_transcript()
        else transcribe_call(artifacts, settings)
    )

    metrics = dict(metadata.get("metrics") or {})
    metrics.setdefault("duration_seconds", metadata.get("audio_duration_seconds", 0.0))

    det_findings = deterministic.run_all(
        transcript, call_id=artifacts.call_id, metrics=metrics
    )
    assert_findings = assertions.run_all(scenario, transcript, call_id=artifacts.call_id)
    warnings = deterministic.quality_gate_warnings(transcript, metrics)
    warnings += list(metadata.get("recording_warnings") or [])

    judge_result = None
    if use_judge:
        if not settings.openai_api_key:
            warnings.append("judge skipped: OPENAI_API_KEY is not set")
        else:
            client = OpenAI(api_key=settings.openai_api_key)
            try:
                judge_result = evaluate_with_judge(
                    client=client,
                    scenario=scenario,
                    transcript=transcript,
                    metrics=metrics,
                    deterministic_titles=[f.title for f in det_findings + assert_findings],
                    settings=settings,
                    call_id=artifacts.call_id,
                )
            except Exception as exc:
                log.exception("judge failed for %s", artifacts.call_id)
                warnings.append(f"judge failed: {exc}")

    evaluation = CallEvaluation(
        call_id=artifacts.call_id,
        scenario_id=scenario.id,
        evaluated_at=datetime.now(UTC).isoformat(),
        judge_model=settings.judge_model if judge_result else None,
        call_completed=bool(metadata.get("call_completed", False)),
        duration_seconds=float(metrics.get("duration_seconds") or 0.0),
        turn_count=len(transcript.turns),
        deterministic_findings=det_findings,
        assertion_findings=assert_findings,
        judge=judge_result,
        quality_gate_warnings=sorted(set(warnings)),
        metrics=metrics,
    )

    artifacts.write_json(artifacts.evaluation_json, evaluation)
    artifacts.evaluation_md.write_text(
        render_evaluation_markdown(evaluation, scenario), encoding="utf-8"
    )
    artifacts.update_metadata(
        evaluated_at=evaluation.evaluated_at,
        finding_count=len(evaluation.all_findings),
        task_success=judge_result.task_success if judge_result else None,
    )
    return evaluation


# --------------------------------------------------------------- rendering


def render_evaluation_markdown(evaluation: CallEvaluation, scenario: Scenario) -> str:
    lines: list[str] = [
        f"# Evaluation — {evaluation.call_id}",
        "",
        f"**Scenario:** `{scenario.id}` — {scenario.title}  ",
        f"**Category:** {scenario.category.value} · **Difficulty:** {scenario.difficulty.value}  ",
        f"**Duration:** {evaluation.duration_seconds:.0f}s · **Turns:** {evaluation.turn_count}  ",
        f"**Evaluated:** {evaluation.evaluated_at}",
        "",
        "## What the caller wanted",
        "",
        scenario.objective,
        "",
    ]

    if scenario.hypothesis:
        lines += ["**Weakness being probed:** " + scenario.hypothesis, ""]

    if evaluation.judge:
        j = evaluation.judge
        lines += [
            "## Outcome",
            "",
            f"**Task success:** `{j.task_success}` — {j.task_success_justification}",
            "",
            j.conversation_summary,
            "",
            "### Dimension scores",
            "",
            "| Dimension | Score | Justification |",
            "| --- | --- | --- |",
        ]
        for name, dim in j.dimensions.items():
            justification = dim.justification.replace("|", "\\|")
            lines.append(f"| {name} | {dim.score}/5 | {justification} |")
        lines.append("")

        if j.expected_behavior_verdicts:
            lines += ["### Expected behaviours", ""]
            for v in j.expected_behavior_verdicts:
                icon = {"met": "PASS", "not_met": "FAIL", "unclear": "????"}[v.verdict]
                lines.append(f"- **[{icon}]** {v.behavior} — {v.justification}")
            lines.append("")

        if j.forbidden_behavior_verdicts:
            lines += ["### Forbidden behaviours", ""]
            for v in j.forbidden_behavior_verdicts:
                # "met" here means the forbidden thing happened.
                icon = {"met": "FAIL", "not_met": "PASS", "unclear": "????"}[v.verdict]
                lines.append(f"- **[{icon}]** {v.behavior} — {v.justification}")
            lines.append("")

    findings = evaluation.all_findings
    lines += [f"## Bug candidates ({len(findings)})", ""]
    if not findings:
        lines += ["No defects were identified in this call.", ""]
    for finding in findings:
        lines += _render_finding(finding)

    if evaluation.quality_gate_warnings:
        lines += ["## Harness warnings", ""]
        lines += [
            "These concern this test harness or the recording, not the agent under test.",
            "",
        ]
        lines += [f"- {w}" for w in evaluation.quality_gate_warnings]
        lines.append("")

    if evaluation.metrics:
        lines += ["## Measured metrics", "", "```json"]
        import json as _json

        lines.append(_json.dumps(evaluation.metrics, indent=2, default=str))
        lines += ["```", ""]

    if evaluation.judge and evaluation.judge.notes:
        lines += ["## Evaluator notes", "", evaluation.judge.notes, ""]

    return "\n".join(lines)


def _render_finding(finding: Finding) -> list[str]:
    lines = [
        f"### [{finding.severity.value.upper()}] {finding.title}",
        "",
        f"- **Category:** {finding.category.value}",
        f"- **Source:** {finding.source.value} · **Confidence:** {finding.confidence}",
        f"- **Expected:** {finding.expected}",
        f"- **Actual:** {finding.actual}",
        f"- **Why it matters:** {finding.why_it_matters}",
    ]
    if finding.reproduction:
        lines.append(f"- **Reproduce:** {finding.reproduction}")
    if finding.evidence:
        lines += ["", "**Evidence**", ""]
        for e in finding.evidence:
            flag = "" if e.quote_verified else "  _(quote NOT found in transcript)_"
            speaker = e.speaker.upper() if e.speaker else "?"
            lines.append(f"> `[{speaker} {e.timestamp}]` {e.quote}{flag}")
            lines.append(">")
    lines.append("")
    return lines


# ----------------------------------------------------------------- helpers


def _transcript_header(
    artifacts: CallArtifacts, metadata: dict, duration: float
) -> str:
    return "\n".join(
        [
            f"Call: {artifacts.call_id}",
            f"Scenario: {metadata.get('scenario_id', 'unknown')} — {metadata.get('scenario_title', '')}",
            f"Placed: {metadata.get('started_at', 'unknown')}",
            f"Duration: {duration:.1f}s",
            f"Caller: {metadata.get('from_number', 'unknown')} -> {metadata.get('to_number', 'unknown')}",
            "Speaker labels derive from separate recording channels, not diarisation.",
            "=" * 70,
        ]
    )


def observed_interruptions(
    artifacts: CallArtifacts, metadata: dict | None = None
) -> int | None:
    """How many interruptions the bridge counted from the live audio stream.

    This is the authoritative figure: the bridge saw speech-onset events on the
    wire, rather than reconstructing timing from a transcript. Returns None when
    the call produced no usable stream record, in which case transcript-derived
    overlaps have nothing to be checked against.
    """
    metadata = metadata if metadata is not None else artifacts.read_metadata()
    metrics = metadata.get("metrics") or {}
    if "interruptions_by_agent" in metrics or "interruptions_by_patient" in metrics:
        return int(metrics.get("interruptions_by_agent", 0)) + int(
            metrics.get("interruptions_by_patient", 0)
        )

    # Older calls, or calls whose metrics were lost, still have the event log.
    events = read_events(artifacts.events_path)
    if not events:
        return None
    if not any(e.get("event") == "media_stream.connected" for e in events):
        return None
    return sum(1 for e in events if str(e.get("event", "")).startswith("barge_in."))


def _load_transcript(artifacts: CallArtifacts) -> MergedTranscript:
    from pgai_tester.transcription.merge import Turn

    data = artifacts.read_json(artifacts.transcript_json) or {}
    return MergedTranscript(
        turns=[
            Turn(
                index=t["index"],
                speaker=t["speaker"],
                start=t["start"],
                end=t["end"],
                text=t["text"],
                confidence=t.get("confidence"),
                overlaps_previous=t.get("overlaps_previous", False),
            )
            for t in data.get("turns", [])
        ],
        overlap_events=data.get("overlap_events", []),
        models_used=data.get("models_used", {}),
        timestamps_available=data.get("timestamps_available", True),
        clamped_segments=data.get("clamped_segments", 0),
        suppressed_overlaps=data.get("suppressed_overlaps", []),
        observed_interruptions=data.get("observed_interruptions"),
    )


def _load_scenario_for_call(
    artifacts: CallArtifacts, scenario_id: str, settings: Settings
) -> Scenario:
    """Prefer the scenario snapshot stored with the call, so re-evaluation is exact."""
    if artifacts.scenario_path.exists():
        import yaml

        raw = yaml.safe_load(artifacts.scenario_path.read_text(encoding="utf-8"))
        return Scenario.model_validate(raw)
    if scenario_id:
        return load_one(scenario_id, settings.scenarios_dir)
    raise PipelineError(
        f"{artifacts.call_id}: cannot determine which scenario was run "
        f"(no scenario.yaml and no scenario_id in metadata)"
    )


def find_call_dir(call_id: str, artifacts_dir: Path | None = None) -> CallArtifacts:
    existing = resolve_call_dir(call_id, artifacts_dir)
    if existing is None:
        artifacts = CallArtifacts(call_id, artifacts_dir)
        raise PipelineError(f"no call artifacts found for '{call_id}' at {artifacts.dir}")
    artifacts = CallArtifacts(call_id, artifacts_dir, existing_dir=existing)
    if not artifacts.metadata_path.exists():
        raise PipelineError(f"no call artifacts found for '{call_id}' at {artifacts.dir}")
    return artifacts
