"""Colorful terminal rendering of a review result using `rich`. Verified findings are
the whole point of this project, so they get the most visual weight — green panels
with a checkmark and the actual proof (repro output / caller list / taint trace) shown
inline, not just a one-line claim like a typical AI review bot would print."""
from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

CATEGORY_COLORS = {
    "logic_bug": "red",
    "cross_file_break": "yellow",
    "security": "magenta",
    "style": "cyan",
}

CATEGORY_ICONS = {
    "logic_bug": "🐛",
    "cross_file_break": "🔗",
    "security": "🔒",
    "style": "💅",
}


def _finding_header(finding: dict) -> Text:
    category = finding.get("category", "unknown")
    color = CATEGORY_COLORS.get(category, "white")
    icon = CATEGORY_ICONS.get(category, "•")
    location = finding.get("file", "?")
    if finding.get("line"):
        location += f":{finding['line']}"
    header = Text()
    header.append(f"{icon} ", style="bold")
    header.append(f"{category.upper()}", style=f"bold {color}")
    header.append("  ")
    header.append(location, style="dim")
    return header


def render_terminal_report(review_result: dict, console: Console | None = None):
    console = console or Console()
    verified = review_result["verified_findings"]
    unverified = review_result["unverified_findings"]
    rejected = review_result["rejected_findings"]
    cost = review_result["cost"]

    console.print()
    console.rule("[bold white on blue] VERIFYING CODE REVIEW AGENT [/]", style="blue")
    console.print()

    summary = Table.grid(padding=(0, 3))
    summary.add_column(justify="right")
    summary.add_column()
    summary.add_row("[bold green]✅ Verified[/]", str(len(verified)))
    summary.add_row("[bold yellow]💭 Unverified opinions[/]", str(len(unverified)))
    summary.add_row("[bold dim]🗑️  Rejected (false positives caught)[/]", str(len(rejected)))
    console.print(Panel(summary, title="Summary", border_style="blue", expand=False))
    console.print()

    if verified:
        console.print("[bold green]VERIFIED FINDINGS[/] — confirmed by execution, not just LLM opinion\n")
        for f in verified:
            body = Text()
            body.append(f.get("description", ""), style="white")
            body.append("\n\n")
            body.append("✓ ", style="bold green")
            body.append(f.get("verification_note", ""), style="green italic")

            panel_content = [body]
            if f.get("repro_output"):
                panel_content.append(Text("\nRepro output:", style="bold dim"))
                panel_content.append(Syntax(f["repro_output"].strip()[:800], "pytb", theme="monokai", word_wrap=True))
            if f.get("callers_found"):
                panel_content.append(Text("\nReal callers found:", style="bold dim"))
                for c in f["callers_found"][:5]:
                    panel_content.append(Text(f"  {c['file']}:{c['line']}  {c['text']}", style="dim"))
            if f.get("data_flow_explanation"):
                panel_content.append(Text(f"\nSource: {f.get('source', '?')}", style="dim"))
                panel_content.append(Text(f"Sink: {f.get('sink', '?')}", style="dim"))
                panel_content.append(Text(f"\n{f['data_flow_explanation']}", style="dim italic"))

            color = CATEGORY_COLORS.get(f.get("category"), "green")
            console.print(Panel(
                Table.grid().add_row(*[]) if False else _stack(panel_content),
                title=_finding_header(f),
                border_style=color,
                padding=(1, 2),
            ))
            console.print()

    if unverified:
        console.print("[bold yellow]UNVERIFIED OPINIONS[/] — style/subjective, can't be mechanically checked\n")
        for f in unverified:
            console.print(Panel(
                Text(f.get("description", ""), style="white"),
                title=_finding_header(f),
                border_style="yellow dim",
                padding=(0, 2),
            ))
        console.print()

    if not verified and not unverified:
        console.print(Panel("[bold green]No issues found.[/] Clean diff.", border_style="green"))
        console.print()

    cost_line = Text()
    cost_line.append("💰 ", style="bold")
    cost_line.append(f"{cost['input_tokens'] + cost['output_tokens']} tokens", style="cyan")
    cost_line.append("  •  ", style="dim")
    cost_line.append(f"${cost['estimated_cost_usd']:.4f}", style="bold green" if cost["estimated_cost_usd"] == 0 else "yellow")
    cost_line.append(f"  •  {cost['model']}", style="dim")
    console.print(cost_line)
    console.print()


def _stack(items: list) -> Table:
    grid = Table.grid()
    grid.add_column()
    for item in items:
        grid.add_row(item)
    return grid
