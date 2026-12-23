"""Command line. Results go to stdout, everything else to stderr."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from logsift import __version__, logs
from logsift.analysis import Baseline, Tally, compare, summarise
from logsift.demo import generate
from logsift.drain import Drain
from logsift.errors import LogsiftError
from logsift.events import Event, parse_lines, read_lines
from logsift.render import highlight, print_changes, print_summary
from logsift.report import html_report
from logsift.settings import Settings
from logsift.tail import watch as watch_files

app = typer.Typer(
    no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False, help=__doc__
)

Files = Annotated[list[str], typer.Argument(help="Log files, .gz files, or - for stdin.")]
Limit = Annotated[int, typer.Option(min=1, help="Rows to print.")]
Json = Annotated[bool, typer.Option("--json", help="Print JSON instead of a table.")]
Html = Annotated[Path | None, typer.Option("--html", help="Also write an HTML report here.")]


def _drain(settings: Settings) -> Drain:
    return Drain(
        similarity=settings.similarity, depth=settings.depth, max_children=settings.max_children
    )


def _events(paths: list[str]) -> Iterator[Event]:
    for path in paths:
        yield from parse_lines(read_lines(path))


def _write(path: Path, text: str) -> None:
    try:
        path.write_text(text, encoding="utf-8", newline="\n")
    except OSError as error:
        raise LogsiftError(f"cannot write {path}: {error.strerror}") from error
    Console(stderr=True).print(f"Wrote {path}", style="dim", highlight=False)


def _emit(value: object) -> None:
    # Not through rich: it would wrap long lines, and the output is for parsers.
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _load_side(path: str, drain: Drain) -> Tally:
    """A side of a comparison is either a saved baseline or a log."""
    if path.endswith(".json"):
        return Baseline.load(Path(path)).restore(drain)
    return Tally(drain).extend(_events([path]))


@app.command()
def scan(files: Files, limit: Limit = 30, as_json: Json = False, html: Html = None) -> None:
    """Collapse logs into templates and count them."""
    tally = Tally(_drain(Settings())).extend(_events(files))
    rows = summarise(tally)
    if html:
        _write(html, html_report(", ".join(files), tally.total, rows))
    if as_json:
        _emit({"total": tally.total, "templates": [row.model_dump() for row in rows]})
    else:
        print_summary(Console(), rows, tally.total, limit)


@app.command()
def diff(
    before: Annotated[str, typer.Argument(help="A log, or a baseline saved with `learn`.")],
    after: Annotated[str, typer.Argument(help="The log to judge.")],
    min_ratio: Annotated[
        float, typer.Option(min=1.0, help="Ignore rates that changed less than this many times.")
    ] = 2.0,
    fail_on_new: Annotated[
        bool, typer.Option(help="Exit with 1 if an error or warning template is new.")
    ] = False,
    limit: Limit = 30,
    as_json: Json = False,
    html: Html = None,
) -> None:
    """Show what a second log has that the first one did not."""
    drain = _drain(Settings())
    old, new = _load_side(before, drain), _load_side(after, drain)
    rows = compare(old, new, min_ratio=min_ratio)
    if html:
        _write(html, html_report(f"{before} -> {after}", new.total, summarise(new), rows))
    if as_json:
        _emit(
            {
                "before": old.total,
                "after": new.total,
                "changes": [row.model_dump() for row in rows],
            }
        )
    else:
        print_changes(Console(), rows, old.total, new.total, limit)
    if fail_on_new and any(r.change == "new" and r.level in ("error", "warning") for r in rows):
        raise typer.Exit(1)


@app.command()
def learn(
    files: Files,
    output: Annotated[Path, typer.Option("--output", "-o", help="Where to save it.")] = Path(
        "baseline.json"
    ),
) -> None:
    """Save the templates of a healthy log, for `diff` and `tail` to compare with."""
    tally = Tally(_drain(Settings())).extend(_events(files))
    _write(output, Baseline.of(tally).model_dump_json(indent=2) + "\n")


@app.command()
def tail(
    files: Annotated[list[Path], typer.Argument(help="Files to follow.")],
    baseline: Annotated[
        Path | None,
        typer.Option(help="Known templates. Without it, what is already in the files is known."),
    ] = None,
    seconds: Annotated[
        float | None, typer.Option("--for", min=0.1, help="Stop after this many seconds.")
    ] = None,
    fail_on_new: Annotated[
        bool, typer.Option(help="Exit with 1 if anything new was printed.")
    ] = False,
) -> None:
    """Follow logs and print a line only when its template has never been seen."""
    for path in files:
        if not path.is_file():
            raise LogsiftError(f"cannot follow {path}: not a file")
    settings = Settings()
    drain = _drain(settings)
    known = (
        Baseline.load(baseline).restore(drain)
        if baseline
        else Tally(drain).extend(_events([str(path) for path in files]))
    )
    console = Console()
    Console(stderr=True).print(
        f"{len(known.stats)} templates known. Watching for others.", style="dim", highlight=False
    )

    def announce(path: Path, template: str, event: Event) -> None:
        console.print(f"[bold red]NEW[/] [dim]{path.name}[/]", highlight(template))
        console.print(f"    {event.message}", style="dim", markup=False, highlight=False)

    found = asyncio.run(
        watch_files(files, known, announce, interval=settings.poll_interval, seconds=seconds)
    )
    if fail_on_new and found:
        raise typer.Exit(1)


@app.command()
def browse(files: Files) -> None:
    """Explore the templates in a full-screen interface."""
    from logsift.tui import Browser

    tally = Tally(_drain(Settings())).extend(_events(files))
    Browser(summarise(tally), ", ".join(files)).run()


@app.command()
def demo(
    lines: Annotated[int, typer.Option(min=100, help="Lines per side.")] = 100_000,
    html: Html = None,
) -> None:
    """Generate a shop's log before and after a bad deploy, and find the difference."""
    console = Console()
    sides = [[line for _, line in generate(lines, broken=broken)] for broken in (False, True)]
    drain = _drain(Settings())
    started = time.perf_counter()
    old, new = (Tally(drain).extend(parse_lines(side)) for side in sides)
    rows = compare(old, new)
    elapsed = time.perf_counter() - started
    print_changes(console, rows, old.total, new.total, 30)
    console.print(
        f"\n[dim]{2 * lines:,} generated lines read in {elapsed:.1f} s "
        f"({2 * lines / elapsed:,.0f} lines/s)[/]",
        highlight=False,
    )
    if html:
        _write(html, html_report("Demo deploy", new.total, summarise(new), rows))


def _version(value: bool) -> None:
    if value:
        typer.echo(f"logsift {__version__}")
        raise typer.Exit


@app.callback()
def _options(
    _: Annotated[bool, typer.Option("--version", callback=_version, is_eager=True)] = False,
) -> None:
    settings = Settings()
    logs.configure(settings.log_level, json_logs=settings.json_logs)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        # A Windows console may still default to a legacy code page.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        app()
    except LogsiftError as error:
        Console(stderr=True).print(f"error: {error}", style="red", markup=False, highlight=False)
        sys.exit(2)
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"])
        sys.stderr.write(f"error: LOGSIFT_{field.upper()}: {first['msg']}\n")
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)
