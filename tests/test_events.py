from __future__ import annotations

import gzip
from datetime import UTC, datetime
from pathlib import Path

import pytest

from logsift.errors import LogsiftError
from logsift.events import Level, parse_line, parse_lines, read_lines

NINE = datetime(2026, 3, 2, 9, 0, 0, tzinfo=UTC).timestamp()


@pytest.mark.parametrize(
    ("line", "level", "message"),
    [
        ("2026-03-02T09:00:00Z ERROR disk full", "error", "ERROR disk full"),
        (
            "2026-03-02 09:00:00,000 - WARNING - low disk",
            "warning",
            "WARNING - low disk",
        ),
        ("[2026-03-02 10:00:00 +0100] [INFO] booted", "info", "[INFO] booted"),
        ('{"ts": 1772442000, "level": "error", "msg": "disk full"}', "error", "disk full"),
        ('{"time": 1772442000000, "severity": "INFO", "message": "ok"}', "info", "ok"),
        ('10.0.0.1 - - [02/Mar/2026:09:00:00 +0000] "GET / HTTP/1.1" 502 17', "error", None),
        ('10.0.0.1 - - [02/Mar/2026:09:00:00 +0000] "GET / HTTP/1.1" 404 17', "warning", None),
    ],
)
def test_common_formats(line: str, level: Level, message: str | None) -> None:
    event = parse_line(line)
    assert event.level == level
    assert event.time == NINE
    if message is not None:
        assert event.message == message


def test_syslog_time_is_read() -> None:
    event = parse_line("Mar  2 09:00:00 host sshd[17]: Accepted key")
    assert event.time is not None
    assert datetime.fromtimestamp(event.time, UTC).strftime("%m-%d %H:%M") == "03-02 09:00"
    assert event.message.startswith("host sshd")


def test_a_line_without_time_or_level_is_kept_whole() -> None:
    event = parse_line("just words")
    assert (event.message, event.level, event.time) == ("just words", "none", None)


def test_an_impossible_date_does_not_raise() -> None:
    assert parse_line("2026-13-45T99:00:00 nonsense").time is None


def test_json_that_is_not_a_log_record_is_text() -> None:
    assert parse_line('{"a": 1}').message == '{"a": 1}'
    assert parse_line("{broken").message == "{broken"


def test_a_python_traceback_joins_its_line() -> None:
    lines = [
        "ERROR unhandled exception",
        "Traceback (most recent call last):",
        '  File "app.py", line 3, in main',
        "    int(value)",
        "ValueError: invalid literal",
        "INFO next request",
    ]
    assert [e.message for e in parse_lines(lines)] == [
        "ERROR unhandled exception -> ValueError",
        "INFO next request",
    ]


def test_a_java_stack_trace_is_one_event() -> None:
    lines = [
        "ERROR request failed",
        "\tat com.example.Shop.pay(Shop.java:17)",
        "Caused by: java.io.IOException: broken pipe",
        "\t... 12 more",
    ]
    assert len(list(parse_lines(lines))) == 1


def test_gzip_is_read_transparently(tmp_path: Path) -> None:
    path = tmp_path / "app.log.gz"
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write("one\ntwo\n")
    assert [line.strip() for line in read_lines(str(path))] == ["one", "two"]


def test_unreadable_files_are_reported_not_raised_raw(tmp_path: Path) -> None:
    with pytest.raises(LogsiftError, match="cannot read"):
        list(read_lines(str(tmp_path / "missing.log")))
    fake = tmp_path / "fake.gz"
    fake.write_text("not gzip")
    with pytest.raises(LogsiftError, match="cannot read"):
        list(read_lines(str(fake)))
