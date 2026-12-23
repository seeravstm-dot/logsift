"""Count templates, and decide which differences between two logs are real."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from logsift.drain import Cluster, Drain
from logsift.errors import LogsiftError
from logsift.events import Event, Level

Change = Literal["new", "gone", "more", "less"]


@dataclass(slots=True)
class Stats:
    count: int = 0
    levels: Counter[Level] = field(default_factory=Counter)
    minutes: Counter[int] = field(default_factory=Counter)
    example: str = ""

    @property
    def level(self) -> Level:
        return self.levels.most_common(1)[0][0] if self.levels else "none"


class Tally:
    """The counts for one log. Several tallies can share one template tree."""

    def __init__(self, drain: Drain) -> None:
        self.drain = drain
        self.total = 0
        self.stats: dict[int, Stats] = {}

    def add(self, event: Event) -> Cluster:
        cluster = self.drain.add(event.message)
        stats = self.stats.get(cluster.id)
        if stats is None:
            stats = self.stats[cluster.id] = Stats(example=event.message)
        stats.count += 1
        stats.levels[event.level] += 1
        if event.time is not None:
            stats.minutes[int(event.time // 60)] += 1
        self.total += 1
        return cluster

    def extend(self, events: Iterable[Event]) -> Tally:
        for event in events:
            self.add(event)
        return self


class TemplateRow(BaseModel):
    template: str
    count: int
    share: float
    level: Level
    example: str
    timeline: list[int] = Field(description="Counts in equal slices of the whole time range")


class ChangeRow(BaseModel):
    change: Change
    template: str
    level: Level
    before: int
    after: int
    ratio: float | None = Field(description="Change in share of all lines; null for new and gone")
    p_value: float
    example: str


class BaselineTemplate(BaseModel):
    template: str
    count: int = Field(ge=0)
    level: Level = "none"


class Baseline(BaseModel):
    version: Literal[1] = 1
    total: int = Field(ge=0)
    templates: list[BaselineTemplate]

    @classmethod
    def load(cls, path: Path) -> Baseline:
        try:
            return cls.model_validate_json(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise LogsiftError(f"cannot read {path}: {error.strerror}") from error
        except (ValidationError, UnicodeDecodeError) as error:
            raise LogsiftError(f"{path} is not a logsift baseline") from error

    @classmethod
    def of(cls, tally: Tally) -> Baseline:
        rows = sorted(tally.stats.items(), key=lambda item: -item[1].count)
        return cls(
            total=tally.total,
            templates=[
                BaselineTemplate(
                    template=tally.drain.clusters[key].template, count=s.count, level=s.level
                )
                for key, s in rows
            ],
        )

    def restore(self, drain: Drain) -> Tally:
        tally = Tally(drain)
        for row in self.templates:
            cluster = drain.seed(row.template)
            stats = tally.stats.setdefault(cluster.id, Stats(example=row.template))
            stats.count += row.count
            stats.levels[row.level] += row.count
        tally.total = self.total
        return tally


def timeline(minutes: Counter[int], first: int, last: int, slices: int = 24) -> list[int]:
    buckets = [0] * slices
    span = max(last - first + 1, 1)
    for minute, count in minutes.items():
        buckets[min((minute - first) * slices // span, slices - 1)] += count
    return buckets


def summarise(tally: Tally, *, slices: int = 24) -> list[TemplateRow]:
    seen = [minute for s in tally.stats.values() for minute in s.minutes]
    first, last = (min(seen), max(seen)) if seen else (0, 0)
    rows = [
        TemplateRow(
            template=tally.drain.clusters[key].template,
            count=s.count,
            share=s.count / tally.total,
            level=s.level,
            example=s.example,
            timeline=timeline(s.minutes, first, last, slices) if s.minutes else [],
        )
        for key, s in tally.stats.items()
    ]
    return sorted(rows, key=lambda row: (-row.count, row.template))


def g_test(k1: int, n1: int, k2: int, n2: int) -> float:
    """p-value that both shares are the same (likelihood ratio, one degree of freedom)."""
    if not n1 or not n2 or k1 + k2 in (0, n1 + n2):
        return 1.0
    pooled = (k1 + k2) / (n1 + n2)
    g = 0.0
    for k, n in ((k1, n1), (k2, n2)):
        for observed, expected in ((k, n * pooled), (n - k, n * (1 - pooled))):
            if observed:
                g += observed * math.log(observed / expected)
    return math.erfc(math.sqrt(max(g, 0.0)))


def compare(
    before: Tally, after: Tally, *, min_ratio: float = 2.0, alpha: float = 0.001
) -> list[ChangeRow]:
    """What is different in `after`. Both tallies must share a template tree.

    A new template is always reported. A changed rate has to pass two gates: it
    must be at least `min_ratio` times off, and too large to be chance after
    correcting for how many templates were compared.
    """
    if before.drain is not after.drain:
        raise ValueError("tallies must share a Drain instance")
    keys = before.stats.keys() | after.stats.keys()
    threshold = alpha / max(len(keys), 1)
    rows: list[ChangeRow] = []
    for key in keys:
        old, new = before.stats.get(key), after.stats.get(key)
        k1, k2 = old.count if old else 0, new.count if new else 0
        p = g_test(k1, before.total, k2, after.total)
        ratio: float | None = None
        change: Change
        if not k1:
            change = "new"
        elif not k2:
            if p > threshold:
                continue
            change = "gone"
        else:
            ratio = (k2 / after.total) / (k1 / before.total)
            if p > threshold or 1 / min_ratio < ratio < min_ratio:
                continue
            change = "more" if ratio > 1 else "less"
        source = new or old
        assert source is not None
        rows.append(
            ChangeRow(
                change=change,
                template=after.drain.clusters[key].template,
                level=source.level,
                before=k1,
                after=k2,
                ratio=ratio,
                p_value=p,
                example=source.example,
            )
        )
    order = {"new": 0, "more": 1, "gone": 2, "less": 3}
    severity = {"error": 0, "warning": 1, "info": 2, "none": 2, "debug": 3}
    rows.sort(key=lambda r: (order[r.change], severity[r.level], -max(r.before, r.after)))
    return rows
