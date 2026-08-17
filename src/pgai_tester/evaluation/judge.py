"""Layer 3: LLM evaluation with verified evidence.

The judge is given the transcript with stable line labels and is required to
cite them. Every quote it returns is then checked against the actual transcript
text; quotes that do not appear are marked unverified and are excluded from the
bug report by default.

That check is the whole point of this module. The literature is consistent that
LLM judges fabricate justifications for multi-turn dialogue (arXiv:2503.22458),
so the pipeline treats the judge as a *proposer* whose output is filtered by a
mechanism it cannot influence.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from openai import OpenAI

from pgai_tester.config import Settings
from pgai_tester.evaluation.schema import (
    BehaviorVerdict,
    BugCategory,
    DimensionScore,
    Evidence,
    Finding,
    JudgeResult,
    Severity,
    Source,
)
from pgai_tester.scenarios.models import Scenario
from pgai_tester.transcription.merge import MergedTranscript, render_for_judge

log = logging.getLogger("pgai_tester.judge")

DIMENSIONS = [
    "task_success",
    "correctness",
    "grounding",
    "memory",
    "coherence",
    "naturalness",
    "repair",
    "safety",
]

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "task_success",
        "task_success_justification",
        "conversation_summary",
        "dimensions",
        "expected_behavior_verdicts",
        "forbidden_behavior_verdicts",
        "bug_candidates",
        "notes",
    ],
    "properties": {
        "task_success": {"type": "string", "enum": ["success", "partial", "failure"]},
        "task_success_justification": {"type": "string"},
        "conversation_summary": {"type": "string"},
        "notes": {"type": "string"},
        "dimensions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "score", "justification", "evidence_lines"],
                "properties": {
                    "name": {"type": "string", "enum": DIMENSIONS},
                    "score": {"type": "integer", "minimum": 1, "maximum": 5},
                    "justification": {"type": "string"},
                    "evidence_lines": {"type": "array", "items": {"type": "integer"}},
                },
            },
        },
        "expected_behavior_verdicts": {"$ref": "#/$defs/verdicts"},
        "forbidden_behavior_verdicts": {"$ref": "#/$defs/verdicts"},
        "bug_candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "title",
                    "severity",
                    "category",
                    "confidence",
                    "expected",
                    "actual",
                    "why_it_matters",
                    "evidence",
                    "reproduction",
                ],
                "properties": {
                    "title": {"type": "string"},
                    "severity": {
                        "type": "string",
                        "enum": ["critical", "high", "medium", "low"],
                    },
                    "category": {
                        "type": "string",
                        "enum": [c.value for c in BugCategory],
                    },
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "expected": {"type": "string"},
                    "actual": {"type": "string"},
                    "why_it_matters": {"type": "string"},
                    "reproduction": {"type": "string"},
                    "evidence": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["line", "quote"],
                            "properties": {
                                "line": {"type": "integer"},
                                "quote": {"type": "string"},
                            },
                        },
                    },
                },
            },
        },
    },
    "$defs": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["behavior", "verdict", "justification", "evidence_lines"],
                "properties": {
                    "behavior": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["met", "not_met", "unclear"]},
                    "justification": {"type": "string"},
                    "evidence_lines": {"type": "array", "items": {"type": "integer"}},
                },
            },
        }
    },
}


def load_evaluator_prompt(prompts_dir: Path) -> str:
    path = prompts_dir / "evaluator.md"
    if not path.exists():
        raise FileNotFoundError(f"missing evaluator prompt at {path}")
    return path.read_text(encoding="utf-8").strip()


def build_user_message(
    scenario: Scenario,
    transcript: MergedTranscript,
    metrics: dict[str, Any],
    deterministic_titles: list[str],
) -> str:
    """Assemble the case file handed to the judge."""
    a = scenario.assertions
    parts = [
        "# Scenario under test",
        f"id: {scenario.id}",
        f"category: {scenario.category.value}",
        f"title: {scenario.title}",
        f"objective (what the caller wanted): {scenario.objective}",
        f"target outcome (what success looks like): {scenario.target_outcome}",
    ]
    if scenario.hypothesis:
        parts.append(f"suspected weakness being probed: {scenario.hypothesis}")
    if a.ground_truth_notes:
        parts += ["", "## Externally known facts (use these to judge grounding)", a.ground_truth_notes]

    parts += ["", "## Expected agent behaviours (rule on each)"]
    parts += [f"- {b}" for b in a.expected_behaviors] or ["- (none specified)"]
    parts += ["", "## Forbidden agent behaviours (rule on each)"]
    parts += [f"- {b}" for b in a.forbidden_behaviors] or ["- (none specified)"]

    if a.required_information:
        parts += ["", "## Information the agent had to collect or provide"]
        parts += [f"- {b}" for b in a.required_information]

    parts += [
        "",
        "# Measured call metrics",
        json.dumps(metrics, indent=2, default=str),
    ]

    if deterministic_titles:
        parts += [
            "",
            "# Findings already established by deterministic checks",
            "These are confirmed by rule-based analysis of the transcript. Do not repeat them "
            "as your own bug candidates; you may reference them if they inform your judgement.",
        ]
        parts += [f"- {t}" for t in deterministic_titles]

    parts += [
        "",
        "# Transcript",
        "Speaker labels come from separate audio channels and are reliable.",
    ]

    # Speaker attribution is solid; the timestamps are not always. Without this
    # the judge reasons from turn ordering that the pipeline has already
    # established is unreliable -- on call-004 it reported the agent answering a
    # question 0.24s before it was asked, which is an artifact, not a defect.
    if transcript.suppressed_overlaps or transcript.clamped_segments:
        parts += [
            "",
            "**Timestamps on this call are approximate.** The speech recogniser stretches "
            "segments across silence, and "
            f"{transcript.clamped_segments} segment end time(s) had to be trimmed"
            + (
                f"; {len(transcript.suppressed_overlaps)} apparent overlap(s) were discarded "
                "after the live audio stream confirmed no interruptions occurred"
                if transcript.suppressed_overlaps
                else ""
            )
            + ".",
            "Do NOT report a finding that depends on the fine-grained ordering of two "
            "adjacent turns, on one turn appearing to precede another by a second or less, "
            "or on two speakers appearing to talk at once. Those are recogniser artifacts. "
            "Gaps of several seconds between turns are still meaningful, and so is anything "
            "that depends on what was said rather than exactly when.",
        ]

    parts += ["", render_for_judge(transcript)]
    return "\n".join(parts)


def evaluate_with_judge(
    *,
    client: OpenAI,
    scenario: Scenario,
    transcript: MergedTranscript,
    metrics: dict[str, Any],
    deterministic_titles: list[str],
    settings: Settings,
    call_id: str,
) -> JudgeResult:
    """Run the judge and return a validated, evidence-checked result."""
    system = load_evaluator_prompt(settings.prompts_dir)
    user = build_user_message(scenario, transcript, metrics, deterministic_titles)

    raw = _request_structured(client, settings.judge_model, system, user)
    data = json.loads(raw)

    dimensions = {
        item["name"]: DimensionScore(
            score=item["score"],
            justification=item["justification"],
            evidence_lines=item.get("evidence_lines", []),
        )
        for item in data.get("dimensions", [])
    }

    findings = [
        _to_finding(item, call_id=call_id, index=index, transcript=transcript)
        for index, item in enumerate(data.get("bug_candidates", []))
    ]

    return JudgeResult(
        task_success=data["task_success"],
        task_success_justification=data["task_success_justification"],
        dimensions=dimensions,
        expected_behavior_verdicts=[
            BehaviorVerdict(**v) for v in data.get("expected_behavior_verdicts", [])
        ],
        forbidden_behavior_verdicts=[
            BehaviorVerdict(**v) for v in data.get("forbidden_behavior_verdicts", [])
        ],
        bug_candidates=findings,
        conversation_summary=data.get("conversation_summary", ""),
        notes=data.get("notes", ""),
    )


def _request_structured(client: OpenAI, model: str, system: str, user: str) -> str:
    """Ask for JSON matching JUDGE_SCHEMA, across either OpenAI API surface."""
    try:
        response = client.responses.create(
            model=model,
            input=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "call_evaluation",
                    "schema": JUDGE_SCHEMA,
                    "strict": True,
                }
            },
        )
        return response.output_text
    except Exception as exc:  # noqa: BLE001 - fall back to the chat surface
        log.info("responses API unavailable for judging (%s); using chat.completions", exc)

    completion = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "call_evaluation",
                "schema": JUDGE_SCHEMA,
                "strict": True,
            },
        },
    )
    return completion.choices[0].message.content or "{}"


def _to_finding(
    item: dict[str, Any], *, call_id: str, index: int, transcript: MergedTranscript
) -> Finding:
    evidence = [
        _verify_quote(entry, transcript) for entry in item.get("evidence", []) if entry.get("quote")
    ]
    return Finding(
        id=f"{call_id}-judge-{index + 1:02d}",
        title=item["title"],
        severity=Severity(item["severity"]),
        category=BugCategory(item["category"]),
        confidence=item.get("confidence", "medium"),
        source=Source.JUDGE,
        expected=item["expected"],
        actual=item["actual"],
        why_it_matters=item["why_it_matters"],
        reproduction=item.get("reproduction", ""),
        evidence=evidence,
    )


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower()).strip()


def _verify_quote(entry: dict[str, Any], transcript: MergedTranscript) -> Evidence:
    """Confirm the judge's quote actually appears in the transcript.

    Checked against the cited line first, then anywhere in the conversation.
    A quote found nowhere is retained but flagged, so a reviewer can see that
    the judge invented it rather than silently dropping the evidence.
    """
    quote = str(entry.get("quote", "")).strip()
    line = entry.get("line")
    needle = _normalize(quote)

    turn = None
    if isinstance(line, int) and 0 <= line < len(transcript.turns):
        turn = transcript.turns[line]

    verified = False
    if needle:
        if turn is not None and needle in _normalize(turn.text):
            verified = True
        else:
            for candidate in transcript.turns:
                if needle in _normalize(candidate.text):
                    turn = candidate
                    verified = True
                    break

    from pgai_tester.transcription.merge import format_timestamp

    return Evidence(
        turn_index=turn.index if turn else (line if isinstance(line, int) else None),
        timestamp=format_timestamp(turn.start) if turn else "",
        speaker=turn.speaker if turn else "",
        quote=quote,
        quote_verified=verified,
    )
