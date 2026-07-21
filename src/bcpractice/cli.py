"""Main CLI for bcpractice."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from pathlib import Path

import questionary
import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from . import __version__
from .config import (
    CONFIG_FILE,
    LENGTH_PRESETS,
    Config,
    clear_config,
    load_config,
    save_config,
)
from .generator import (
    GenerationError,
    generate_problems,
    generate_topics_header,
    generate_topics_subtitle,
    validate_anthropic_key,
    validate_claude_code,
    validate_openai_key,
)
from .latex import render_template_manual
from .pdf import check_pdflatex_available, compile_pdf
from .topics import UNITS, Topic, Unit, format_topic_display, format_unit_display
from .update import (
    detect_install_method,
    fetch_latest_version,
    parse_version,
    upgrade_command,
)

app = typer.Typer(
    name="bcpractice",
    no_args_is_help=True,
)
console = Console()

# Curated model choices per provider: (label, value)
MODEL_CHOICES = {
    "claude-code": [
        ("Sonnet (recommended)", "sonnet"),
        ("Opus (highest quality, uses more of your plan)", "opus"),
        ("Haiku (fastest)", "haiku"),
    ],
    "anthropic": [
        ("Claude Sonnet 5 (recommended)", "claude-sonnet-5"),
        ("Claude Opus 4.8 (highest quality)", "claude-opus-4-8"),
        ("Claude Haiku 4.5 (fastest)", "claude-haiku-4-5"),
    ],
    "openai": [
        ("GPT-4o (recommended)", "gpt-4o"),
    ],
}

PDFLATEX_INSTALL_HELP = (
    "Install a LaTeX distribution to produce PDFs:\n"
    "  macOS:    brew install --cask mactex-no-gui\n"
    "  Ubuntu:   sudo apt install texlive-latex-extra\n"
    "  Windows:  https://miktex.org/download"
)


def _version_callback(value: bool):
    if value:
        console.print(f"bcpractice {__version__}")
        raise typer.Exit()


@app.callback()
def _main(
    version: bool = typer.Option(
        None,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
):
    """Generate AP BC Calculus practice problems using AI."""


def _verify_claude_code() -> str | None:
    """Run the Claude Code auth check with a spinner. Returns an error message or None."""
    with console.status("Verifying Claude Code authentication..."):
        return asyncio.run(validate_claude_code())


def _setup_claude_code() -> None:
    """Verify Claude account auth, guiding the user through sign-in if needed."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        console.print(
            "[yellow]Note: ANTHROPIC_API_KEY is set in your environment. Claude Code "
            "uses it instead of your Claude account sign-in, so generation will bill "
            "that API key. Unset the variable if you want your plan to be used.[/yellow]"
        )

    error = _verify_claude_code()
    if error is None:
        return

    console.print(f"[red]{error}[/red]")

    if shutil.which("claude"):
        launch = questionary.confirm(
            "Launch 'claude /login' now to sign in with your Claude account?",
            default=True,
        ).ask()
        if launch:
            subprocess.run(["claude", "/login"])
            error = _verify_claude_code()
            if error is None:
                return
            console.print(f"[red]{error}[/red]")
        console.print("Sign in with 'claude /login', then run 'bcpractice setup' again.")
    else:
        console.print(
            "To use your Claude account, install Claude Code and sign in:\n"
            "  npm install -g @anthropic-ai/claude-code\n"
            "  claude /login\n"
            "then run 'bcpractice setup' again. Alternatively, re-run setup and "
            "choose an API key instead."
        )
    raise typer.Exit(1)


def _select_model(provider: str) -> str:
    """Prompt for a model, with a free-text escape for anything not listed."""
    choices = [
        questionary.Choice(label, value=value) for label, value in MODEL_CHOICES[provider]
    ]
    choices.append(questionary.Choice("Other (enter a model ID)", value="__custom__"))

    selected = questionary.select(
        "Which model should generate problems?",
        choices=choices,
    ).ask()

    if selected is None:
        console.print("[yellow]Setup cancelled.[/yellow]")
        raise typer.Exit(1)

    if selected == "__custom__":
        custom = questionary.text("Enter the model ID:").ask()
        if not custom or not custom.strip():
            console.print("[yellow]Setup cancelled.[/yellow]")
            raise typer.Exit(1)
        return custom.strip()

    return selected


@app.command()
def setup():
    """Configure your AI provider, credentials, and model."""
    console.print(Panel.fit(
        "[bold blue]BC Practice Setup[/bold blue]\n"
        "Choose how to connect to an AI model.",
        border_style="blue",
    ))

    provider = questionary.select(
        "How do you want to authenticate?",
        choices=[
            questionary.Choice(
                "Claude account (sign in with Claude Code, no API key needed)",
                value="claude-code",
            ),
            questionary.Choice("Anthropic API key", value="anthropic"),
            questionary.Choice("OpenAI API key", value="openai"),
        ],
    ).ask()

    if provider is None:
        console.print("[yellow]Setup cancelled.[/yellow]")
        raise typer.Exit(1)

    config = Config(provider=provider)

    if provider == "claude-code":
        _setup_claude_code()
    else:
        prompt = (
            "Enter your OpenAI API key (sk-...):"
            if provider == "openai"
            else "Enter your Anthropic API key (sk-ant-...):"
        )
        api_key = questionary.password(prompt).ask()
        if not api_key or not api_key.strip():
            console.print("[yellow]Setup cancelled.[/yellow]")
            raise typer.Exit(1)
        api_key = api_key.strip()

        with console.status("Validating API key..."):
            if provider == "openai":
                error = validate_openai_key(api_key)
            else:
                error = validate_anthropic_key(api_key)

        if error:
            console.print(f"[red]{error}[/red]")
            raise typer.Exit(1)

        if provider == "openai":
            config.openai_api_key = api_key
        else:
            config.anthropic_api_key = api_key

    config.model = _select_model(provider)
    save_config(config)

    console.print("[green]Setup complete.[/green]")
    if provider == "claude-code":
        console.print("Generation will run through your Claude account.")
    console.print("Run 'bcpractice generate' to create a practice set.")


@app.command()
def generate(
    output: Path = typer.Option(
        None,
        "--output", "-o",
        help="Output directory for the PDF",
    ),
    length: str = typer.Option(
        None,
        "--length", "-l",
        help="Problem set length: quick, medium, or full",
    ),
    model: str = typer.Option(
        None,
        "--model", "-m",
        help="Override the configured model for this run",
    ),
):
    """Generate a practice problem set."""
    if length is not None and length not in LENGTH_PRESETS:
        console.print(
            f"[red]Invalid --length '{length}'. Choose from: quick, medium, full.[/red]"
        )
        raise typer.Exit(2)

    config = load_config()

    if not config.is_configured():
        console.print(
            "[red]Not configured. Run 'bcpractice setup' first, or set "
            "OPENAI_API_KEY or ANTHROPIC_API_KEY.[/red]"
        )
        raise typer.Exit(1)

    # Check pdflatex before spending any AI usage
    tex_only = False
    if not check_pdflatex_available():
        console.print("[yellow]pdflatex was not found on your PATH.[/yellow]")
        console.print(PDFLATEX_INSTALL_HELP)
        cont = questionary.confirm(
            "Continue anyway and save a .tex file instead of a PDF?",
            default=False,
        ).ask()
        if not cont:
            raise typer.Exit(1)
        tex_only = True

    console.print(Panel.fit(
        "[bold blue]BC Practice Generator[/bold blue]",
        border_style="blue",
    ))

    # Selection mode
    mode = questionary.select(
        "How would you like to select topics?",
        choices=[
            questionary.Choice("By Unit (select entire units)", value="unit"),
            questionary.Choice("By Topic (select specific topics)", value="topic"),
        ],
    ).ask()

    if mode is None:
        raise typer.Exit(1)

    selected_topics: list[tuple[Unit, Topic]] = []

    if mode == "unit":
        # Select units
        unit_choices = [
            questionary.Choice(
                format_unit_display(unit),
                value=unit.number,
            )
            for unit in UNITS
        ]

        selected_units = questionary.checkbox(
            "Select units (space to toggle, enter to confirm):",
            choices=unit_choices,
        ).ask()

        if not selected_units:
            console.print("[yellow]No units selected. Exiting.[/yellow]")
            raise typer.Exit(1)

        # Get all topics from selected units
        for unit in UNITS:
            if unit.number in selected_units:
                for topic in unit.topics:
                    selected_topics.append((unit, topic))

    else:
        # Select specific topics
        # Group by unit for better UX
        all_choices = []
        for unit in UNITS:
            # Add unit as a separator (disabled choice)
            all_choices.append(questionary.Separator(f"── Unit {unit.number}: {unit.name} ──"))
            for topic in unit.topics:
                all_choices.append(questionary.Choice(
                    format_topic_display(unit, topic),
                    value=(unit.number, topic.id),
                ))

        selected = questionary.checkbox(
            "Select topics (space to toggle, enter to confirm):",
            choices=all_choices,
        ).ask()

        if not selected:
            console.print("[yellow]No topics selected. Exiting.[/yellow]")
            raise typer.Exit(1)

        # Convert selections to (Unit, Topic) tuples
        for unit_num, topic_id in selected:
            for unit in UNITS:
                if unit.number == unit_num:
                    for topic in unit.topics:
                        if topic.id == topic_id:
                            selected_topics.append((unit, topic))
                            break

    console.print(f"\n[green]Selected {len(selected_topics)} topics.[/green]")

    # Select length
    if length is None:
        length_choices = [
            questionary.Choice(
                f"Quick ({LENGTH_PRESETS['quick'][0]}-{LENGTH_PRESETS['quick'][1]} problems)",
                value="quick",
            ),
            questionary.Choice(
                f"Medium ({LENGTH_PRESETS['medium'][0]}-{LENGTH_PRESETS['medium'][1]} "
                "problems) - Recommended",
                value="medium",
            ),
            questionary.Choice(
                f"Full ({LENGTH_PRESETS['full'][0]}-{LENGTH_PRESETS['full'][1]} problems)",
                value="full",
            ),
        ]

        length = questionary.select(
            "Select problem set length:",
            choices=length_choices,
            default="medium",
        ).ask()

    if length is None:
        raise typer.Exit(1)

    # Generate problems
    console.print()

    output_dir = output or Path.cwd()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Generating problems with AI...", total=None)

        try:
            sections = asyncio.run(
                generate_problems(config, selected_topics, length, model_override=model)
            )
        except GenerationError as e:
            console.print(f"[red]{e}[/red]")
            raise typer.Exit(1)
        except Exception as e:
            console.print(f"[red]Unexpected error: {e}[/red]")
            raise typer.Exit(1)

        progress.update(task, description="Rendering LaTeX...")

        # Render LaTeX
        topics_header = generate_topics_header(selected_topics)
        topics_subtitle = generate_topics_subtitle(selected_topics)

        latex_content = render_template_manual(
            "",  # Template is built inside the function
            {
                "topics_header": topics_header,
                "topics_subtitle": topics_subtitle,
                "total_problems": sum(len(s.problems) for s in sections),
                "total_points": sum(s.points for s in sections),
                "sections": [
                    {
                        "title": s.title,
                        "subtitle": s.subtitle,
                        "points": s.points,
                        "problems": [
                            {
                                "number": p.number,
                                "title": p.title,
                                "points": p.points,
                                "content": p.content,
                                "parts": p.parts or [],
                                "tikz_graph": p.tikz_graph,
                            }
                            for p in s.problems
                        ],
                    }
                    for s in sections
                ],
            },
        )

        if tex_only:
            progress.update(task, description="Saving LaTeX...")
            out_path = output_dir / "BC_Practice.tex"
            out_path.write_text(latex_content)
        else:
            progress.update(task, description="Compiling PDF...")
            try:
                out_path = compile_pdf(latex_content, output_dir)
            except RuntimeError as e:
                console.print(f"[red]{e}[/red]")
                # Save LaTeX file as fallback
                tex_path = output_dir / "BC_Practice.tex"
                tex_path.write_text(latex_content)
                console.print(f"[yellow]LaTeX saved to: {tex_path}[/yellow]")
                raise typer.Exit(1)

    if tex_only:
        console.print("\n[green]LaTeX file generated successfully![/green]")
    else:
        console.print("\n[green]PDF generated successfully![/green]")
    console.print(f"[blue]{out_path}[/blue]")


@app.command()
def status():
    """Show configuration and system status."""
    config = load_config()
    provider = config.effective_provider()

    table = Table(show_header=False, box=None, pad_edge=False)
    table.add_column(style="bold")
    table.add_column()

    if provider is None:
        table.add_row("Provider", "[red]not configured[/red]")
        table.add_row("Auth source", "not configured")
        table.add_row("Model", "-")
    else:
        provider_display = provider
        if config.provider is None:
            provider_display += " (inferred from environment)"
        table.add_row("Provider", provider_display)
        table.add_row("Auth source", config.auth_source())
        model_display = config.effective_model() or "-"
        if config.model is None:
            model_display += " (default)"
        table.add_row("Model", model_display)

    pdflatex_path = shutil.which("pdflatex")
    table.add_row("pdflatex", pdflatex_path or "[yellow]not found[/yellow]")
    config_file_display = str(CONFIG_FILE)
    if not CONFIG_FILE.exists():
        config_file_display += " (not created)"
    table.add_row("Config file", config_file_display)

    console.print(Panel(table, title="bcpractice status", border_style="blue"))

    if pdflatex_path is None:
        console.print(PDFLATEX_INSTALL_HELP)

    if provider == "claude-code":
        if os.environ.get("ANTHROPIC_API_KEY"):
            console.print(
                "[yellow]ANTHROPIC_API_KEY is set: Claude Code will bill that API key "
                "instead of your Claude account.[/yellow]"
            )
        with console.status("Checking Claude Code authentication..."):
            error = asyncio.run(validate_claude_code())
        if error:
            console.print(f"[red]Claude Code auth: {error}[/red]")
        else:
            console.print("[green]Claude Code auth: verified[/green]")


@app.command()
def topics():
    """List all available topics."""
    for unit in UNITS:
        bc_tag = " [BC Only]" if unit.bc_only else ""
        console.print(f"\n[bold blue]Unit {unit.number}: {unit.name}{bc_tag}[/bold blue]")
        for topic in unit.topics:
            bc_tag = " [BC]" if topic.bc_only else ""
            console.print(f"  {topic.id} {topic.name}{bc_tag}")


@app.command()
def update():
    """Update bcpractice to the latest released version."""
    with console.status("Checking for updates..."):
        try:
            latest = fetch_latest_version()
        except RuntimeError as e:
            console.print(f"[red]{e}[/red]")
            raise typer.Exit(1)

    if parse_version(latest) <= parse_version(__version__):
        console.print(f"bcpractice {__version__} is up to date (latest release: {latest}).")
        return

    console.print(f"Update available: {__version__} -> {latest}")

    method = detect_install_method()
    if method == "source":
        console.print(
            "This bcpractice runs from a source checkout, so there is nothing to "
            "download: update it with 'git pull' in the repository."
        )
        return

    if method == "pipx" and not shutil.which("pipx"):
        console.print(
            "[red]This install is managed by pipx, but the pipx command was not "
            "found. Update with: pipx upgrade bcpractice[/red]"
        )
        raise typer.Exit(1)

    command = upgrade_command(method)
    console.print(f"Running: {' '.join(command)}")
    result = subprocess.run(command)
    if result.returncode != 0:
        console.print("[red]The upgrade command failed. See the output above.[/red]")
        raise typer.Exit(1)

    console.print(f"[green]Updated to bcpractice {latest}.[/green]")


@app.command()
def reset():
    """Remove the saved configuration."""
    confirm = questionary.confirm(
        "Are you sure you want to reset your configuration?",
        default=False,
    ).ask()

    if confirm:
        clear_config()
        console.print("[green]Configuration reset.[/green]")
    else:
        console.print("[yellow]Cancelled.[/yellow]")


def main():
    """Entry point for the CLI."""
    app()


if __name__ == "__main__":
    main()
