"""Terminal output."""

from __future__ import annotations

from collections.abc import Sequence

from rich.console import Console
from rich.table import Table
from rich.text import Text

from logsift.analysis import ChangeRow, TemplateRow
from logsift.events import Level

LEVEL_STYLE: dict[Level, str] = {
    "error": "bold red",
    "warning": "yellow",
    "info": "green",
    "debug": "dim",
    "none": "dim",
}
_CHANGE_STYLE = {"new": "bold red", "more": "yellow", "gone": "cyan", "less": "blue"}
_BARS = " ▁▂▃▄▅▆▇█"


def sparkline(values: Sequence[int]) -> str:
    peak = max(values, default=0)
    if not peak:
        return ""
    # Any non-zero slice gets at least the smallest bar: one error is not zero.
    return "".join(_BARS[0 if not v else max(1, round(v / peak * 8))] for v in values)


def highlight(template: str) -> Text:
    text = Text(template, overflow="fold")
    text.highlight_regex(r"<[a-z*]+>", "cyan")
    return text


def print_summary(console: Console, rows: Sequence[TemplateRow], total: int, limit: int) -> None:
    table = Table(box=None, pad_edge=False, header_style="dim")
    table.add_column("COUNT", justify="right")
    table.add_column("SHARE", justify="right")
    table.add_column("LEVEL")
    has_time = any(row.timeline for row in rows)
    if has_time:
        table.add_column("OVER TIME", no_wrap=True)
    table.add_column("TEMPLATE", ratio=1)
    for row in rows[:limit]:
        cells: list[str | Text] = [
            f"{row.count:,}",
            f"{row.share:.1%}",
            Text(row.level if row.level != "none" else "-", style=LEVEL_STYLE[row.level]),
        ]
        if has_time:
            cells.append(Text(sparkline(row.timeline), style=LEVEL_STYLE[row.level]))
        table.add_row(*cells, highlight(row.template))
    console.print(f"[bold]{total:,}[/] lines, [bold]{len(rows):,}[/] templates\n")
    console.print(table)
    if len(rows) > limit:
        console.print(f"\n[dim]{len(rows) - limit:,} more; raise --limit to see them[/]")


def print_changes(
    console: Console, rows: Sequence[ChangeRow], before: int, after: int, limit: int
) -> None:
    console.print(f"[bold]{before:,}[/] lines before, [bold]{after:,}[/] after\n")
    if not rows:
        console.print("[green]No new templates, and no rate changed more than chance allows.[/]")
        return
    table = Table(box=None, pad_edge=False, header_style="dim")
    table.add_column("CHANGE")
    table.add_column("BEFORE", justify="right")
    table.add_column("AFTER", justify="right")
    table.add_column("RATE", justify="right")
    table.add_column("LEVEL")
    table.add_column("TEMPLATE", ratio=1)
    for row in rows[:limit]:
        table.add_row(
            Text(row.change.upper(), style=_CHANGE_STYLE[row.change]),
            f"{row.before:,}",
            f"{row.after:,}",
            f"x{row.ratio:.1f}" if row.ratio is not None else "-",
            Text(row.level if row.level != "none" else "-", style=LEVEL_STYLE[row.level]),
            highlight(row.template),
        )
    console.print(table)
    if len(rows) > limit:
        console.print(f"\n[dim]{len(rows) - limit:,} more; raise --limit to see them[/]")
