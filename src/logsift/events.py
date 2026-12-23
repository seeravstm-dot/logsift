"""Turn raw lines into events: a time, a level and a message."""

from __future__ import annotations

import gzip
import json
import re
import sys
from collections.abc import Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from logsift.errors import LogsiftError

Level = Literal["error", "warning", "info", "debug", "none"]

_ISO = re.compile(
    r"^\W{0,2}(\d{4}[-/]\d\d[-/]\d\d[T ]\d\d:\d\d:\d\d"
    r"(?:[.,]\d{1,9})?(?:Z| ?[+-]\d\d:?\d\d)?)\W{0,2}"
)
_CLF = re.compile(r"\[(\d\d/[A-Z][a-z]{2}/\d{4}:\d\d:\d\d:\d\d [+-]\d{4})\]")
_SYSLOG = re.compile(r"^([A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d) ")
_LEVEL = re.compile(
    r"\b(FATAL|CRITICAL|CRIT|ERROR|ERR|SEVERE|WARNING|WARN|INFO|NOTICE|DEBUG|TRACE)\b", re.I
)
_CLF_STATUS = re.compile(r'" ([1-5])\d\d ')
_CONTINUES = re.compile(r"^(?:\s+\S|Traceback \(most recent|Caused by:|\.\.\. \d+ more)")
_EXCEPTION = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning))\b")

_LEVELS: dict[str, Level] = {
    "FATAL": "error", "CRITICAL": "error", "CRIT": "error", "ERROR": "error", "ERR": "error",
    "SEVERE": "error", "WARNING": "warning", "WARN": "warning", "INFO": "info", "NOTICE": "info",
    "DEBUG": "debug", "TRACE": "debug",
}  # fmt: skip
_MESSAGE_KEYS = ("message", "msg", "event", "log", "text")
_TIME_KEYS = ("timestamp", "time", "ts", "@timestamp", "asctime")
_LEVEL_KEYS = ("level", "severity", "levelname", "lvl")


@dataclass(slots=True)
class Event:
    message: str
    level: Level = "none"
    time: float | None = None


def _epoch(value: datetime) -> float:
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).timestamp()


def _iso(text: str) -> float | None:
    text = text.replace("/", "-").replace(",", ".").replace(" +", "+").replace(" -", "-")
    try:
        return _epoch(datetime.fromisoformat(text))
    except ValueError:
        return None


def _from_json(line: str) -> Event | None:
    try:
        record: Any = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    message = next((record[k] for k in _MESSAGE_KEYS if isinstance(record.get(k), str)), None)
    if message is None:
        return None
    raw_level = next((str(record[k]) for k in _LEVEL_KEYS if k in record), "")
    raw_time = next((record[k] for k in _TIME_KEYS if k in record), None)
    time: float | None = None
    if isinstance(raw_time, int | float) and not isinstance(raw_time, bool):
        time = raw_time / 1000 if raw_time > 1e11 else float(raw_time)
    elif isinstance(raw_time, str):
        time = _iso(raw_time)
    return Event(message=message, level=_LEVELS.get(raw_level.upper(), "none"), time=time)


def parse_line(line: str) -> Event:
    if line.startswith("{") and (event := _from_json(line)) is not None:
        return event
    time: float | None = None
    message = line
    if match := _ISO.match(line):
        time, message = _iso(match[1]), line[match.end() :]
    elif match := _CLF.search(line):
        with suppress(ValueError):
            time = _epoch(datetime.strptime(match[1], "%d/%b/%Y:%H:%M:%S %z"))
        message = line[: match.start()] + line[match.end() :].lstrip()
    elif match := _SYSLOG.match(line):
        # Syslog has no year. The current one keeps the order within a file.
        with suppress(ValueError):
            stamp = f"{datetime.now(UTC).year} {match[1]}"
            time = _epoch(datetime.strptime(stamp, "%Y %b %d %H:%M:%S"))
        message = line[match.end() :]

    level: Level = "none"
    if found := _LEVEL.search(message[:80]):
        level = _LEVELS[found[1].upper()]
    elif status := _CLF_STATUS.search(message):
        level = {"5": "error", "4": "warning"}.get(status[1], "info")  # type: ignore[assignment]
    return Event(message=message.strip(), level=level, time=time)


def parse_lines(lines: Iterable[str]) -> Iterator[Event]:
    """Fold stack traces into the line that produced them.

    The exception class joins the message, so the same "unhandled exception"
    line becomes one template per kind of failure rather than a single one.
    """
    current: Event | None = None
    in_trace = False
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        if current is not None and _CONTINUES.match(line):
            in_trace = True
            continue
        if current is not None and in_trace and (exception := _EXCEPTION.match(line)):
            current.message = f"{current.message} -> {exception[1]}"
            if current.level == "none":
                current.level = "error"
            in_trace = False
            continue
        if current is not None:
            yield current
        current, in_trace = parse_line(line), False
    if current is not None:
        yield current


def read_lines(path: str) -> Iterator[str]:
    """Lines of a file, a .gz file, or standard input for `-`."""
    if path == "-":
        yield from sys.stdin
        return
    source = Path(path)
    try:
        if source.suffix == ".gz":
            with gzip.open(source, "rt", encoding="utf-8", errors="replace") as handle:
                yield from handle
        else:
            with source.open(encoding="utf-8", errors="replace") as handle:
                yield from handle
    except (OSError, EOFError) as error:
        reason = getattr(error, "strerror", None) or str(error)
        raise LogsiftError(f"cannot read {path}: {reason}") from error
