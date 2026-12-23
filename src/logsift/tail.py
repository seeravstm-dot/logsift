"""Follow growing files and speak up only for a template nobody has seen."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import structlog

from logsift.analysis import Tally
from logsift.events import Event, parse_lines

log = structlog.get_logger()


async def follow(path: Path, *, interval: float) -> AsyncIterator[list[str]]:
    """Yield batches of complete lines appended to a file.

    Survives truncation and rotation: a file that shrinks, or whose identity
    changes, is read again from the start.
    """
    position, identity = _stat(path)
    pending = b""
    while True:
        try:
            size, inode = _stat(path)
        except FileNotFoundError:
            # Between a rename and the new file. It will be back.
            await asyncio.sleep(interval)
            continue
        if size < position or inode != identity:
            log.info("file was rotated", path=str(path))
            position, identity, pending = 0, inode, b""
        if size > position:
            chunk = await asyncio.to_thread(_read_from, path, position)
            position += len(chunk)
            *complete, pending = (pending + chunk).split(b"\n")
            if complete:
                yield [line.decode("utf-8", "replace") for line in complete]
        await asyncio.sleep(interval)


def _stat(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_size, stat.st_ino


def _read_from(path: Path, position: int) -> bytes:
    with path.open("rb") as handle:
        handle.seek(position)
        return handle.read(4 << 20)


async def watch(
    paths: list[Path],
    known: Tally,
    on_new: Callable[[Path, str, Event], None],
    *,
    interval: float,
    seconds: float | None = None,
) -> int:
    """Report each unknown template once. Returns how many there were."""
    found = 0

    async def one(path: Path) -> None:
        nonlocal found
        async for lines in follow(path, interval=interval):
            for event in parse_lines(lines):
                before = len(known.stats)
                cluster = known.add(event)
                if len(known.stats) > before:
                    found += 1
                    on_new(path, cluster.template, event)

    try:
        async with asyncio.timeout(seconds), asyncio.TaskGroup() as group:
            for path in paths:
                group.create_task(one(path))
    except TimeoutError:
        pass
    return found
