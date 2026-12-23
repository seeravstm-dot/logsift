from __future__ import annotations

import random
from collections import Counter
from pathlib import Path

import pytest

from logsift.analysis import Baseline, Tally, compare, g_test, summarise, timeline
from logsift.demo import generate
from logsift.drain import Drain
from logsift.errors import LogsiftError
from logsift.events import Event, parse_lines


def tallies(before: list[str], after: list[str]) -> tuple[Tally, Tally]:
    drain = Drain()
    return Tally(drain).extend(parse_lines(before)), Tally(drain).extend(parse_lines(after))


def demo_side(*, broken: bool, seed: int = 7) -> list[str]:
    return [line for _, line in generate(20_000, broken=broken, seed=seed)]


def test_the_demo_deploy_is_diagnosed() -> None:
    rows = compare(*tallies(demo_side(broken=False), demo_side(broken=True)))
    found = [(row.change, row.template.split("<")[0].strip()) for row in rows]
    assert found == [
        ("new", "ERROR connection pool exhausted,"),
        ("new", "ERROR price service returned malformed currency for product"),
        ("more", "DEBUG cache miss for key product:"),
        ("gone", "INFO legacy price export written to /var/spool/prices/"),
    ]


@pytest.mark.parametrize("seed", range(8))
def test_two_healthy_logs_have_no_differences(seed: int) -> None:
    rows = compare(
        *tallies(demo_side(broken=False, seed=seed), demo_side(broken=False, seed=seed + 100))
    )
    assert rows == []


def test_more_traffic_alone_is_not_a_change() -> None:
    lines = demo_side(broken=False)
    assert compare(*tallies(lines[:4_000], lines)) == []


def test_a_rare_line_missing_by_chance_is_not_gone() -> None:
    rows = compare(*tallies(["common"] * 1000 + ["rare thing happened"], ["common"] * 1000))
    assert rows == []


def test_g_test_agrees_with_a_simulation() -> None:
    # Both sides drawn from the same rate: p < 0.05 should happen about 5% of the time.
    rng = random.Random(1)
    n = 400
    hits = 0
    for _ in range(1000):
        k1, k2 = (sum(rng.random() < 0.3 for _ in range(n)) for _ in range(2))
        hits += g_test(k1, n, k2, n) < 0.05
    assert 30 <= hits <= 72


@pytest.mark.parametrize("args", [(0, 0, 5, 10), (0, 10, 0, 10), (10, 10, 10, 10)])
def test_g_test_degenerate_input(args: tuple[int, int, int, int]) -> None:
    assert g_test(*args) == 1.0


def test_a_baseline_survives_a_round_trip(tmp_path: Path) -> None:
    drain = Drain()
    tally = Tally(drain).extend(parse_lines(demo_side(broken=False)))
    path = tmp_path / "baseline.json"
    path.write_text(Baseline.of(tally).model_dump_json(), encoding="utf-8")

    fresh = Drain()
    restored = Baseline.load(path).restore(fresh)
    assert restored.total == tally.total
    rows = compare(restored, Tally(fresh).extend(parse_lines(demo_side(broken=True))))
    assert [row.change for row in rows] == ["new", "new", "more", "gone"]


@pytest.mark.parametrize("text", ["", "{}", '{"total": -1, "templates": []}', "[1]"])
def test_a_damaged_baseline_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "b.json"
    path.write_text(text)
    with pytest.raises(LogsiftError, match="not a logsift baseline"):
        Baseline.load(path)


def test_tallies_from_different_trees_cannot_be_compared() -> None:
    with pytest.raises(ValueError, match="share"):
        compare(Tally(Drain()), Tally(Drain()))


def test_summary_counts_and_shares_add_up() -> None:
    tally, _ = tallies(demo_side(broken=True), [])
    rows = summarise(tally)
    assert sum(row.count for row in rows) == tally.total == 20_000
    assert sum(row.share for row in rows) == pytest.approx(1)
    assert all(sum(row.timeline) == row.count for row in rows)


def test_timeline_covers_the_edges() -> None:
    assert timeline(Counter({0: 1, 59: 2}), 0, 59, 6) == [1, 0, 0, 0, 0, 2]
    assert timeline(Counter({5: 3}), 5, 5, 4) == [3, 0, 0, 0]


def test_events_without_time_have_no_timeline() -> None:
    tally = Tally(Drain())
    tally.add(Event("hello"))
    assert summarise(tally)[0].timeline == []
