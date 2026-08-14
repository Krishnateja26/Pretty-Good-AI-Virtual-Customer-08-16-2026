"""Command line interface.

The commands are ordered by how a reviewer would use them:

    doctor            is my environment ready?
    list-scenarios    what can I run?
    dry-run           what would this call look like? (no network)
    call              place one real call end to end
    batch             place several
    transcribe        rebuild a transcript from a recording
    evaluate          re-run evaluation on an existing call
    report            assemble BUG_REPORT.md from evaluated calls
    verify            check the submission is complete
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from pgai_tester.artifacts.store import load_all_calls
from pgai_tester.config import ALLOWED_DESTINATIONS, get_settings, reset_settings_cache
from pgai_tester.evaluation.pipeline import (
    PipelineError,
    evaluate_call,
    find_call_dir,
    transcribe_call,
)
from pgai_tester.logging_setup import configure_logging
from pgai_tester.realtime.prompt import build_patient_prompt
from pgai_tester.reporting import render_bug_report, submission_status
from pgai_tester.scenarios.loader import ScenarioError, load_all, load_one, validate_all
from pgai_tester.telephony.guard import DestinationNotAllowed, normalize_e164, resolve_destination

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Automated patient simulator for testing the Pretty Good AI voice agent.",
)
console = Console()


@app.callback()
def main(verbose: bool = typer.Option(False, "--verbose", "-v", help="Debug logging.")) -> None:
    configure_logging(logging.DEBUG if verbose else logging.INFO)


# --------------------------------------------------------------- doctor


@app.command()
def doctor(
    check_twilio: bool = typer.Option(True, help="Verify Twilio credentials over the network."),
    check_tunnel: bool = typer.Option(True, help="Verify PUBLIC_BASE_URL reaches this machine."),
) -> None:
    """Check that the environment is ready to place real calls."""
    reset_settings_cache()
    settings = get_settings()
    rows: list[tuple[str, str, str]] = []

    def add(name: str, ok: bool | None, detail: str) -> None:
        mark = {True: "[green]OK[/]", False: "[red]FAIL[/]", None: "[yellow]SKIP[/]"}[ok]
        rows.append((name, mark, detail))

    add("OPENAI_API_KEY", bool(settings.openai_api_key), _masked(settings.openai_api_key))
    add("TWILIO_ACCOUNT_SID", bool(settings.twilio_account_sid), _masked(settings.twilio_account_sid))
    add("TWILIO_AUTH_TOKEN", bool(settings.twilio_auth_token), _masked(settings.twilio_auth_token))

    try:
        caller = normalize_e164(settings.twilio_phone_number)
        add("TWILIO_PHONE_NUMBER", True, f"{caller} (single caller ID for all test calls)")
    except Exception as exc:  # noqa: BLE001
        add("TWILIO_PHONE_NUMBER", False, str(exc))

    try:
        destination = resolve_destination(settings.pgai_test_number)
        add("Destination allowlist", True, f"{destination} is the authorised assessment line")
    except DestinationNotAllowed as exc:
        add("Destination allowlist", False, str(exc))
    except Exception as exc:  # noqa: BLE001
        add("Destination allowlist", False, str(exc))

    add(
        "PUBLIC_BASE_URL",
        bool(settings.public_base_url),
        settings.public_base_url or "not set — start ngrok/cloudflared and set this",
    )

    scenarios, errors = validate_all(settings.scenarios_dir)
    add(
        "Scenarios",
        not errors,
        f"{len(scenarios)} valid" + (f", {len(errors)} invalid" if errors else ""),
    )

    for path in (settings.prompts_dir / "patient_system.md", settings.prompts_dir / "evaluator.md"):
        add(f"prompts/{path.name}", path.exists(), str(path) if path.exists() else "missing")

    if check_twilio and settings.twilio_account_sid and settings.twilio_auth_token:
        try:
            from pgai_tester.telephony.twilio_client import TwilioTelephony

            telephony = TwilioTelephony(settings)
            account = telephony.verify_credentials()
            add("Twilio account", True, f"{account['friendly_name']} ({account['status']})")
            if settings.twilio_phone_number:
                owned = telephony.owns_caller_id(settings.twilio_phone_number)
                add(
                    "Caller ID ownership",
                    owned,
                    "number is owned or verified" if owned else "Twilio will reject this caller ID",
                )
        except Exception as exc:  # noqa: BLE001
            add("Twilio account", False, str(exc))
    else:
        add("Twilio account", None, "skipped")

    if check_tunnel and settings.public_base_url:
        add(*_check_tunnel_row(settings))
    else:
        add("Tunnel reachability", None, "skipped")

    table = Table(title="pgai-tester doctor", show_lines=False)
    table.add_column("Check", style="bold")
    table.add_column("Status", justify="center")
    table.add_column("Detail", overflow="fold")
    for name, mark, detail in rows:
        table.add_row(name, mark, detail)
    console.print(table)

    if errors:
        console.print("\n[red]Scenario errors:[/]")
        for error in errors:
            console.print(f"  - {error}")

    blocking = settings.missing_for_real_calls()
    if blocking:
        console.print(
            Panel(
                "Real calls are blocked until these are set:\n  "
                + "\n  ".join(blocking)
                + "\n\nEverything else (dry-run, scenario validation, tests) works without them.",
                title="Not ready for real calls",
                border_style="yellow",
            )
        )
        raise typer.Exit(code=1)

    console.print(Panel("Ready to place calls.", border_style="green"))


def _check_tunnel_row(settings) -> tuple[str, bool, str]:
    """Probe PUBLIC_BASE_URL against a temporarily started local server."""
    import httpx

    from pgai_tester.runner import LocalServer

    async def probe() -> tuple[bool, str]:
        try:
            async with LocalServer(settings):
                async with httpx.AsyncClient(timeout=10.0) as client:
                    response = await client.get(f"{settings.public_base_url}/health")
                if response.status_code == 200:
                    return True, f"{settings.public_base_url} reaches this process"
                return False, f"HTTP {response.status_code} from {settings.public_base_url}/health"
        except Exception as exc:  # noqa: BLE001
            return False, f"{exc}"

    ok, detail = asyncio.run(probe())
    return "Tunnel reachability", ok, detail


# ----------------------------------------------------------- scenarios


@app.command("list-scenarios")
def list_scenarios(
    category: str = typer.Option("", help="Filter by category."),
    tag: str = typer.Option("", help="Filter by tag."),
) -> None:
    """List every scenario in the suite."""
    settings = get_settings()
    try:
        scenarios = load_all(settings.scenarios_dir)
    except ScenarioError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    if category:
        scenarios = [s for s in scenarios if s.category.value == category]
    if tag:
        scenarios = [s for s in scenarios if tag.lower() in s.tags]

    table = Table(title=f"{len(scenarios)} scenarios")
    table.add_column("id", style="cyan", no_wrap=True)
    table.add_column("category")
    table.add_column("diff")
    table.add_column("title", overflow="fold")
    for scenario in scenarios:
        table.add_row(
            scenario.id, scenario.category.value, scenario.difficulty.value, scenario.title
        )
    console.print(table)


@app.command("validate-scenarios")
def validate_scenarios() -> None:
    """Validate every scenario file against the schema."""
    settings = get_settings()
    scenarios, errors = validate_all(settings.scenarios_dir)
    console.print(f"[green]{len(scenarios)} valid[/]")
    if errors:
        console.print(f"[red]{len(errors)} invalid[/]")
        for error in errors:
            console.print(f"  - {error}")
        raise typer.Exit(code=1)


@app.command("dry-run")
def dry_run(
    scenario: str = typer.Option(..., "--scenario", "-s", help="Scenario id."),
    show_prompt: bool = typer.Option(True, help="Print the rendered patient prompt."),
) -> None:
    """Render everything a call would use, without touching the phone network."""
    settings = get_settings()
    try:
        spec = load_one(scenario, settings.scenarios_dir)
    except ScenarioError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    destination = "BLOCKED"
    try:
        destination = resolve_destination(settings.pgai_test_number)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]destination check failed: {exc}[/]")

    console.print(
        Panel(
            f"[bold]{spec.title}[/]\n\n"
            f"id: {spec.id}\ncategory: {spec.category.value}\n"
            f"difficulty: {spec.difficulty.value}\ntags: {', '.join(spec.tags) or '-'}\n\n"
            f"objective: {spec.objective}\n"
            f"hypothesis: {spec.hypothesis or '-'}\n"
            f"target outcome: {spec.target_outcome}\n\n"
            f"patient: {spec.patient.name}, {spec.patient.age}, "
            f"DOB {spec.patient.date_of_birth}, {spec.patient.temperament.value}\n"
            f"max duration: {spec.max_duration_seconds}s\n\n"
            f"would dial: {destination}\n"
            f"realtime model: {settings.realtime_model}  voice: {settings.realtime_voice}\n"
            f"turn detection: {settings.turn_detection_mode}",
            title="dry run — no call will be placed",
            border_style="cyan",
        )
    )

    console.print("[bold]Expected behaviours[/]")
    for item in spec.assertions.expected_behaviors:
        console.print(f"  - {item}")
    console.print("[bold]Forbidden behaviours[/]")
    for item in spec.assertions.forbidden_behaviors:
        console.print(f"  - {item}")

    if show_prompt:
        prompt = build_patient_prompt(spec, settings.prompts_dir)
        console.print(
            Panel(prompt, title=f"patient prompt ({len(prompt)} chars)", border_style="magenta")
        )


# --------------------------------------------------------------- calling


@app.command()
def call(
    scenario: str = typer.Option(..., "--scenario", "-s", help="Scenario id."),
    judge: bool = typer.Option(True, help="Run the LLM evaluation layer after the call."),
    post_process: bool = typer.Option(True, help="Download, transcribe and evaluate afterwards."),
) -> None:
    """Place one real call to the assessment line and capture all artifacts."""
    settings = get_settings()
    try:
        spec = load_one(scenario, settings.scenarios_dir)
    except ScenarioError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    from pgai_tester.runner import RunnerError, run_call

    try:
        result = asyncio.run(
            run_call(spec, settings, post_process=post_process, use_judge=judge)
        )
    except RunnerError as exc:
        console.print(Panel(str(exc), title="call failed", border_style="red"))
        raise typer.Exit(code=1) from exc

    _print_call_result(result)


@app.command()
def batch(
    scenarios: str = typer.Option("", help="Comma-separated scenario ids."),
    category: str = typer.Option("", help="Run every scenario in a category."),
    limit: int = typer.Option(0, help="Stop after this many calls (0 = no limit)."),
    pause: float = typer.Option(20.0, help="Seconds to wait between calls."),
    judge: bool = typer.Option(True, help="Run the LLM evaluation layer."),
) -> None:
    """Place several calls in sequence, one scenario at a time."""
    settings = get_settings()
    try:
        pool = load_all(settings.scenarios_dir)
    except ScenarioError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    if scenarios:
        wanted = [s.strip() for s in scenarios.split(",") if s.strip()]
        selected = [s for s in pool if s.id in wanted]
        unknown = set(wanted) - {s.id for s in selected}
        if unknown:
            console.print(f"[red]unknown scenario ids: {', '.join(sorted(unknown))}[/]")
            raise typer.Exit(code=1)
    elif category:
        selected = [s for s in pool if s.category.value == category]
    else:
        console.print("[red]specify --scenarios or --category[/]")
        raise typer.Exit(code=1)

    if limit:
        selected = selected[:limit]

    console.print(f"[bold]Placing {len(selected)} calls[/]")
    from pgai_tester.runner import RunnerError, run_call

    async def run_batch() -> list[object]:
        results = []
        for index, spec in enumerate(selected, start=1):
            console.rule(f"[{index}/{len(selected)}] {spec.id}")
            try:
                results.append(await run_call(spec, settings, use_judge=judge))
            except RunnerError as exc:
                console.print(f"[red]{spec.id} failed: {exc}[/]")
            if index < len(selected):
                await asyncio.sleep(pause)
        return results

    for result in asyncio.run(run_batch()):
        _print_call_result(result)


# ------------------------------------------------------------- analysis


@app.command("fetch-recording")
def fetch_recording_cmd(call_id: str = typer.Option(..., "--call-id")) -> None:
    """Download the recording for a call that was placed but not captured."""
    settings = get_settings()
    from pgai_tester.recording.downloader import fetch_recording
    from pgai_tester.telephony.twilio_client import TwilioTelephony

    artifacts = find_call_dir(call_id, settings.artifacts_dir)
    sid = artifacts.read_metadata().get("twilio_call_sid")
    if not sid:
        console.print(f"[red]{call_id} has no twilio_call_sid in metadata[/]")
        raise typer.Exit(code=1)

    result = fetch_recording(
        call_sid=str(sid),
        artifacts=artifacts,
        telephony=TwilioTelephony(settings),
        settings=settings,
    )
    if result is None:
        console.print("[red]no completed recording found[/]")
        raise typer.Exit(code=1)
    console.print(f"[green]saved {result.mp3_path.name} ({result.duration_seconds:.0f}s)[/]")
    for warning in result.warnings:
        console.print(f"[yellow]warning: {warning}[/]")


@app.command()
def transcribe(
    call_id: str = typer.Option(..., "--call-id"),
    force: bool = typer.Option(False, help="Redo an existing transcript."),
) -> None:
    """Build a speaker-attributed transcript from a call recording."""
    settings = get_settings()
    artifacts = find_call_dir(call_id, settings.artifacts_dir)
    try:
        transcript = transcribe_call(artifacts, settings, force=force)
    except PipelineError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]{len(transcript.turns)} turns -> {artifacts.transcript_txt}[/]")


@app.command()
def evaluate(
    call_id: str = typer.Option(..., "--call-id"),
    judge: bool = typer.Option(True, help="Include the LLM evaluation layer."),
    force: bool = typer.Option(False, help="Redo an existing evaluation."),
) -> None:
    """Run the evaluation layers over a transcribed call."""
    settings = get_settings()
    artifacts = find_call_dir(call_id, settings.artifacts_dir)
    try:
        evaluation = evaluate_call(artifacts, settings, use_judge=judge, force=force)
    except PipelineError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1) from exc

    console.print(f"[green]{len(evaluation.all_findings)} bug candidates[/] -> {artifacts.evaluation_md}")
    for finding in evaluation.all_findings:
        console.print(f"  [{finding.severity.value}] {finding.title}  ({finding.source.value})")
    for warning in evaluation.quality_gate_warnings:
        console.print(f"[yellow]  warning: {warning}[/]")


@app.command()
def calls() -> None:
    """Show every captured call and what evidence it has."""
    settings = get_settings()
    table = Table(title="captured calls")
    for column in ("call", "scenario", "dur", "turns", "mp3", "transcript", "eval", "findings"):
        table.add_column(column)

    for artifacts in load_all_calls(settings.artifacts_dir):
        meta = artifacts.read_metadata()
        evaluation = artifacts.read_json(artifacts.evaluation_json) or {}
        findings = (
            len(evaluation.get("deterministic_findings", []))
            + len(evaluation.get("assertion_findings", []))
            + len((evaluation.get("judge") or {}).get("bug_candidates", []))
        )
        table.add_row(
            artifacts.call_id,
            str(meta.get("scenario_id", "-")),
            f"{float(meta.get('audio_duration_seconds') or 0):.0f}s",
            str(meta.get("transcript_turn_count", "-")),
            "yes" if artifacts.has_recording() else "-",
            "yes" if artifacts.has_transcript() else "-",
            "yes" if artifacts.has_evaluation() else "-",
            str(findings) if evaluation else "-",
        )
    console.print(table)


@app.command()
def report(
    output: Path = typer.Option(Path("BUG_REPORT.md"), help="Where to write the report."),
    verified_only: bool = typer.Option(
        False, help="Include only findings whose evidence was verified against the transcript."
    ),
) -> None:
    """Assemble BUG_REPORT.md from every evaluated call."""
    settings = get_settings()
    calls_list = load_all_calls(settings.artifacts_dir)
    evaluated = [c for c in calls_list if c.has_evaluation()]
    if not evaluated:
        console.print("[yellow]no evaluated calls yet; nothing to report[/]")
        raise typer.Exit(code=1)

    destination = output if output.is_absolute() else Path.cwd() / output
    text = render_bug_report(evaluated, verified_only=verified_only)
    destination.write_text(text, encoding="utf-8")
    console.print(f"[green]wrote {destination} from {len(evaluated)} evaluated calls[/]")


@app.command()
def verify() -> None:
    """Check the submission against the challenge's required deliverables."""
    settings = get_settings()
    status = submission_status(settings)

    table = Table(title="submission readiness")
    table.add_column("Requirement")
    table.add_column("Status", justify="center")
    table.add_column("Detail", overflow="fold")
    for item in status.items:
        mark = "[green]OK[/]" if item.ok else "[red]MISSING[/]"
        table.add_row(item.name, mark, item.detail)
    console.print(table)
    console.print(f"\n{status.passed}/{status.total} requirements satisfied")
    if not status.complete:
        raise typer.Exit(code=1)


@app.command()
def serve() -> None:
    """Run only the webhook/media server (for debugging with an external caller)."""
    import uvicorn

    settings = get_settings()
    console.print(f"serving on http://{settings.server_host}:{settings.server_port}")
    uvicorn.run(
        "pgai_tester.server:app",
        host=settings.server_host,
        port=settings.server_port,
        log_level="info",
        ws_ping_interval=None,
        ws_ping_timeout=None,
    )


# ---------------------------------------------------------------- helpers


def _print_call_result(result) -> None:
    console.print(
        Panel(
            f"call_id: {result.call_id}\n"
            f"twilio sid: {result.twilio_call_sid}\n"
            f"completed: {result.completed}\n"
            f"ended: {result.ended_reason}\n"
            f"duration: {result.duration_seconds:.0f}s\n"
            f"bug candidates: {result.findings}\n"
            f"artifacts: {result.artifacts.dir}",
            title=result.call_id,
            border_style="green" if result.completed else "yellow",
        )
    )


def _masked(value: str) -> str:
    if not value:
        return "not set"
    if len(value) <= 8:
        return "set"
    return f"set ({value[:4]}...{value[-2:]})"


def _allowlist_text() -> str:
    return ", ".join(sorted(ALLOWED_DESTINATIONS))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(app())
