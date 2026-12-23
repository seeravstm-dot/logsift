"""A generated shop backend, before and after a deploy that broke something.

Every line remembers which statement printed it, so the tests can measure how
well the miner recovers the statements from the text alone.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta

Statement = tuple[str, float, Callable[[random.Random], str]]


def _ip(r: random.Random) -> str:
    return f"10.{r.randrange(4)}.{r.randrange(256)}.{r.randrange(1, 255)}"


def _hex(r: random.Random, size: int) -> str:
    return f"{r.getrandbits(size * 4):0{size}x}"


def _uuid(r: random.Random) -> str:
    raw = _hex(r, 32)
    return "-".join((raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:]))


_NORMAL: list[Statement] = [
    ("request", 40, lambda r: f"INFO http request {_uuid(r)} from {_ip(r)} completed in {r.randrange(3, 900)}ms"),
    ("hit", 25, lambda r: f"DEBUG cache hit for key product:{r.randrange(9999)}"),
    ("miss", 2, lambda r: f"DEBUG cache miss for key product:{r.randrange(9999)}, loading from database"),
    ("order", 8, lambda r: f"INFO order {r.randrange(10**6)} placed by user {r.randrange(10**5)} total {r.randrange(5, 400)}.{r.randrange(100):02d} EUR"),
    ("mail", 5, lambda r: f"INFO confirmation mail queued for user{r.randrange(10**5)}@example.com"),
    ("slow", 1, lambda r: f"WARNING slow query took {r.randrange(1000, 4000)}ms rows={r.randrange(5000)}"),
    ("login", 0.6, lambda r: f"WARNING failed login for user {r.randrange(10**5)} from {_ip(r)}"),
    ("sync", 1.5, lambda r: f"INFO warehouse sync finished, {r.randrange(900)} items updated in {r.randrange(2, 40)}s"),
    ("legacy", 1, lambda r: f"INFO legacy price export written to /var/spool/prices/{_hex(r, 12)}"),
]  # fmt: skip
_BROKEN: list[Statement] = [
    ("pool", 1.2, lambda r: f"ERROR connection pool exhausted, {r.randrange(20, 60)} waiters on db-primary"),
    ("price", 0.4, lambda r: f"ERROR price service returned malformed currency for product {r.randrange(9999)}"),
]  # fmt: skip


def generate(lines: int, *, broken: bool, seed: int = 7) -> Iterator[tuple[str, str]]:
    """Yield (statement name, log line)."""
    rng = random.Random(f"{seed}:{broken}")
    statements = list(_NORMAL)
    if broken:
        # The deploy: two new failures, a cache that stopped working, and the
        # legacy exporter no longer called.
        statements = [s for s in statements if s[0] != "legacy"] + _BROKEN
        statements = [(n, 14.0 if n == "miss" else w, f) for n, w, f in statements]
    names = {name: make for name, _, make in statements}
    weights = [weight for _, weight, _ in statements]
    start = datetime(2026, 3, 2, 15 if broken else 9, tzinfo=UTC)
    step = timedelta(hours=6) / max(lines, 1)
    for index, name in enumerate(rng.choices(list(names), weights, k=lines)):
        stamp = (start + step * index).isoformat(timespec="milliseconds")
        yield name, f"{stamp} {names[name](rng)}"
