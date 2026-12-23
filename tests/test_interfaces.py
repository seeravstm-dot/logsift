from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from textual.widgets import DataTable, Input
from typer.testing import CliRunner

from logsift.analysis import Tally, summarise
from logsift.cli import app
from logsift.demo import generate
from logsift.drain import Drain
from logsift.events import Event, parse_lines
from logsift.render import sparkline
from logsift.report import html_report
from logsift.tail import watch
from logsift.tui import Browser

runner = CliRunner()


def write_log(path: Path, *, broken: bool, lines: int = 3000) -> Path:
    path.write_text(
        "\n".join(line for _, line in generate(lines, broken=broken)) + "\n", encoding="utf-8"
    )
    return path


def test_scan_prints_templates(tmp_path: Path) -> None:
    log = write_log(tmp_path / "a.log", broken=False)
    result = runner.invoke(app, ["scan", str(log)])
    assert result.exit_code == 0, result.output
    assert "3,000 lines, 9 templates" in result.output
    assert "cache hit for key product:<num>" in result.output


def test_scan_json_is_parseable_and_complete(tmp_path: Path) -> None:
    log = write_log(tmp_path / "a.log", broken=False)
    data = json.loads(runner.invoke(app, ["scan", str(log), "--json"]).stdout)
    assert data["total"] == 3000
    assert sum(row["count"] for row in data["templates"]) == 3000


def test_scan_reads_stdin() -> None:
    result = runner.invoke(app, ["scan", "-", "--json"], input="user 1 in\nuser 2 in\n")
    assert json.loads(result.stdout)["templates"][0]["template"] == "user <num> in"


def test_diff_can_gate_a_release(tmp_path: Path) -> None:
    good, bad = write_log(tmp_path / "a", broken=False), write_log(tmp_path / "b", broken=True)
    assert runner.invoke(app, ["diff", str(good), str(bad)]).exit_code == 0
    assert runner.invoke(app, ["diff", str(good), str(bad), "--fail-on-new"]).exit_code == 1
    assert runner.invoke(app, ["diff", str(good), str(good), "--fail-on-new"]).exit_code == 0


def test_learn_then_diff_against_the_baseline(tmp_path: Path) -> None:
    good, bad = write_log(tmp_path / "a", broken=False), write_log(tmp_path / "b", broken=True)
    base = tmp_path / "base.json"
    assert runner.invoke(app, ["learn", str(good), "-o", str(base)]).exit_code == 0
    result = runner.invoke(app, ["diff", str(base), str(bad), "--json"])
    assert [c["change"] for c in json.loads(result.stdout)["changes"]][:2] == ["new", "new"]


def test_html_escapes_what_the_log_says(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    log.write_text("<script>alert(1)</script> requested\n")
    page = tmp_path / "x.html"
    assert runner.invoke(app, ["scan", str(log), "--html", str(page)]).exit_code == 0
    text = page.read_text(encoding="utf-8")
    assert "<script>alert" not in text
    assert "&lt;script&gt;alert" in text


def test_the_report_requests_nothing() -> None:
    tally = Tally(Drain()).extend(parse_lines(["a 1", "a 2"]))
    page = html_report("t", 2, summarise(tally), [])
    assert "http://" not in page
    assert "https://" not in page


def test_sparkline_never_hides_a_single_event() -> None:
    assert sparkline([1000, 1, 0]) == "█▁ "
    assert sparkline([]) == sparkline([0, 0]) == ""


@pytest.mark.parametrize(
    ("args", "env", "message"),
    [
        (["scan", "missing.log"], {}, "error: cannot read missing.log"),
        (["tail", "missing.log"], {}, "error: cannot follow missing.log"),
        (["scan", "x"], {"LOGSIFT_SIMILARITY": "7"}, "error: LOGSIFT_SIMILARITY"),
    ],
)
def test_mistakes_exit_with_2_and_no_traceback(
    args: list[str], env: dict[str, str], message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    done = subprocess.run(
        [sys.executable, "-m", "logsift", *args], capture_output=True, text=True, check=False
    )
    assert done.returncode == 2
    assert message in done.stderr
    assert "Traceback" not in done.stderr


async def test_tail_reports_an_unknown_template_once(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    path.write_bytes(b"user 1 in\n")
    known = Tally(Drain()).extend(parse_lines(["user 1 in"]))
    seen: list[str] = []

    def note(_path: Path, template: str, _event: Event) -> None:
        seen.append(template)

    async def writer() -> None:
        await asyncio.sleep(0.2)
        for chunk in (b"user 2 in\npool exh", b"austed now\n", b"pool exhausted now\n"):
            with path.open("ab") as handle:
                handle.write(chunk)
            await asyncio.sleep(0.15)

    found, _ = await asyncio.gather(
        watch([path], known, note, interval=0.02, seconds=1.2), writer()
    )
    assert found == 1
    assert seen == ["pool exhausted now"]


async def test_tail_survives_truncation(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    path.write_bytes(b"old line here\n" * 50)
    seen: list[str] = []

    async def rotate() -> None:
        await asyncio.sleep(0.2)
        path.write_bytes(b"fresh file begins\n")

    await asyncio.gather(
        watch([path], Tally(Drain()), lambda _p, t, _e: seen.append(t), interval=0.02, seconds=0.8),
        rotate(),
    )
    assert seen == ["fresh file begins"]


async def test_the_browser_filters_and_sorts() -> None:
    tally = Tally(Drain()).extend(parse_lines(line for _, line in generate(3000, broken=True)))
    rows = summarise(tally)
    app_ = Browser(rows, "demo")
    async with app_.run_test(size=(120, 40)) as pilot:
        table = app_.query_one(DataTable)
        assert table.row_count == len(rows)
        await pilot.press("e")
        assert table.row_count == sum(row.level == "error" for row in rows) == 2
        await pilot.press("e", "slash")
        assert app_.focused is app_.query_one(Input)
        await pilot.press(*"cache")
        assert table.row_count == 2
        await pilot.press("escape", "s")
        assert table.row_count == len(rows)
        assert app_.shown[0].count == min(row.count for row in rows)
