"""A browser for the templates of one log."""

from __future__ import annotations

from collections.abc import Sequence
from typing import ClassVar

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import VerticalScroll
from textual.widgets import DataTable, Footer, Header, Input, Static

from logsift.analysis import TemplateRow
from logsift.render import LEVEL_STYLE, highlight, sparkline


class Browser(App[None]):
    CSS = """
    DataTable { height: 1fr; }
    #detail { height: 9; border-top: solid $primary; padding: 0 1; }
    Input { dock: top; display: none; }
    Input.open { display: block; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("slash", "filter", "Filter"),
        Binding("e", "errors", "Errors only"),
        Binding("s", "sort", "Sort by count / rarity"),
        Binding("escape", "clear", "Clear"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, rows: Sequence[TemplateRow], title: str) -> None:
        super().__init__()
        self.rows = list(rows)
        self.title = title
        self.needle = ""
        self.only_errors = False
        self.rare_first = False

    def compose(self) -> ComposeResult:
        yield Header()
        yield Input(placeholder="Filter templates, Enter to keep, Esc to clear")
        yield DataTable(cursor_type="row", zebra_stripes=True)
        with VerticalScroll(id="detail"):
            yield Static()
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Count", "Level", "Over time", "Template")
        self.refill()
        table.focus()

    @property
    def shown(self) -> list[TemplateRow]:
        rows = [
            row
            for row in self.rows
            if self.needle in row.template.lower()
            and (not self.only_errors or row.level == "error")
        ]
        return rows[::-1] if self.rare_first else rows

    def refill(self) -> None:
        table = self.query_one(DataTable)
        table.clear()
        rows = self.shown
        for row in rows:
            table.add_row(
                Text(f"{row.count:,}", justify="right"),
                Text(row.level, style=LEVEL_STYLE[row.level]),
                sparkline(row.timeline),
                highlight(row.template),
            )
        self.sub_title = f"{len(rows)} of {len(self.rows)} templates"
        if not rows:
            self.query_one(Static).update("Nothing matches.")

    @on(DataTable.RowHighlighted)
    def show_detail(self, event: DataTable.RowHighlighted) -> None:
        rows = self.shown
        if 0 <= event.cursor_row < len(rows):
            row = rows[event.cursor_row]
            text = Text(f"{row.count:,} lines, {row.share:.2%} of the log\n\n", style="bold")
            text.append(highlight(row.template))
            text.append(f"\n\nFirst seen as: {row.example}", style="dim")
            self.query_one(Static).update(text)

    @on(Input.Changed)
    def narrow(self, event: Input.Changed) -> None:
        self.needle = event.value.lower()
        self.refill()

    @on(Input.Submitted)
    def keep_filter(self) -> None:
        self.query_one(DataTable).focus()

    def action_filter(self) -> None:
        box = self.query_one(Input)
        box.add_class("open")
        box.focus()

    def action_errors(self) -> None:
        self.only_errors = not self.only_errors
        self.refill()

    def action_sort(self) -> None:
        self.rare_first = not self.rare_first
        self.refill()

    def action_clear(self) -> None:
        box = self.query_one(Input)
        box.value = ""
        box.remove_class("open")
        self.only_errors = False
        self.refill()
        self.query_one(DataTable).focus()
