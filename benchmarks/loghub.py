"""Grouping accuracy on Loghub-2k: real logs whose templates were labelled by hand.

    uv run python benchmarks/loghub.py

Downloads 2 000 labelled lines per system from github.com/logpai/loghub. A line
counts as correct only if its group holds exactly the lines the labels put
together, which is the metric used in the Drain literature.
"""

from __future__ import annotations

import csv
import io
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from logsift.drain import Drain

SYSTEMS = (
    "Android", "Apache", "BGL", "HDFS", "HPC", "Hadoop", "HealthApp", "Linux",
    "Mac", "OpenSSH", "OpenStack", "Proxifier", "Spark", "Thunderbird", "Windows", "Zookeeper",
)  # fmt: skip
URL = "https://raw.githubusercontent.com/logpai/loghub/master/{0}/{0}_2k.log_structured.csv"


def fetch(system: str) -> list[tuple[str, str]]:
    with urllib.request.urlopen(URL.format(system), timeout=60) as response:
        text = response.read().decode("utf-8", "replace")
    return [(row["Content"], row["EventId"]) for row in csv.DictReader(io.StringIO(text))]


def accuracy(rows: list[tuple[str, str]], drain: Drain) -> tuple[float, int, int]:
    mined: dict[int, set[int]] = defaultdict(set)
    truth: dict[str, set[int]] = defaultdict(set)
    for index, (content, label) in enumerate(rows):
        mined[drain.add(content).id].add(index)
        truth[label].add(index)
    exact = {frozenset(group) for group in truth.values()}
    right = sum(len(group) for group in mined.values() if frozenset(group) in exact)
    return right / len(rows), len(mined), len(truth)


def main() -> None:
    with ThreadPoolExecutor(8) as pool:
        data = dict(zip(SYSTEMS, pool.map(fetch, SYSTEMS), strict=True))
    scores = []
    print(f"{'system':<12} {'accuracy':>8} {'mined':>6} {'labelled':>8}")
    for system, rows in data.items():
        score, mined, labelled = accuracy(rows, Drain())
        scores.append(score)
        print(f"{system:<12} {score:>8.3f} {mined:>6} {labelled:>8}")
    print(f"{'mean':<12} {sum(scores) / len(scores):>8.3f}")


if __name__ == "__main__":
    main()
