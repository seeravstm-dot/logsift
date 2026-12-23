"""Online template mining, after Drain (He et al., ICWS 2017).

A line is routed by its token count, then by its first few tokens, and only
then compared with the handful of templates in that leaf. The cost per line
therefore does not grow with the number of templates already found.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from logsift.masking import WILDCARD, mask


@dataclass(slots=True)
class Cluster:
    id: int
    tokens: list[str]

    @property
    def template(self) -> str:
        return " ".join(self.tokens)


@dataclass(slots=True)
class _Node:
    children: dict[str, _Node] = field(default_factory=dict)
    clusters: list[Cluster] = field(default_factory=list)


class Drain:
    def __init__(self, *, similarity: float = 0.5, depth: int = 2, max_children: int = 100) -> None:
        self.similarity = similarity
        self.depth = depth
        self.max_children = max_children
        self.clusters: list[Cluster] = []
        self._by_length: dict[int, _Node] = {}
        # Masked lines repeat far more often than they differ. An exact hit
        # skips the tree, and stays correct because a cluster only ever widens.
        self._seen: dict[str, Cluster] = {}

    def add(self, message: str) -> Cluster:
        masked = mask(message)
        hit = self._seen.get(masked)
        if hit is not None:
            return hit
        cluster = self._place(masked.split())
        if len(self._seen) < 200_000:
            self._seen[masked] = cluster
        return cluster

    def seed(self, template: str) -> Cluster:
        """Restore a template that was mined earlier, for instance from a baseline."""
        return self._place(template.split())

    def _place(self, tokens: list[str]) -> Cluster:
        leaf = self._leaf(tokens)
        best = self._closest(leaf.clusters, tokens)
        if best is None:
            best = Cluster(id=len(self.clusters), tokens=tokens)
            self.clusters.append(best)
            leaf.clusters.append(best)
        else:
            for index, token in enumerate(tokens):
                if best.tokens[index] != token:
                    best.tokens[index] = WILDCARD
        return best

    def _leaf(self, tokens: Sequence[str]) -> _Node:
        node = self._by_length.setdefault(len(tokens), _Node())
        for token in tokens[: self.depth]:
            # A token with a digit or a mask in it is likely a value. Branching
            # on values would give every request its own leaf.
            key = WILDCARD if "<" in token or any(c.isdigit() for c in token) else token
            if key not in node.children and len(node.children) >= self.max_children:
                key = WILDCARD
            node = node.children.setdefault(key, _Node())
        return node

    def _closest(self, clusters: Sequence[Cluster], tokens: Sequence[str]) -> Cluster | None:
        best: Cluster | None = None
        best_rank = (0.0, 0)
        for cluster in clusters:
            same = sum(a == b != WILDCARD for a, b in zip(cluster.tokens, tokens, strict=True))
            wild = cluster.tokens.count(WILDCARD)
            score = (same + wild) / len(tokens) if tokens else 1.0
            # Wildcards alone must not attract a line: ask for real agreement
            # on what is left of the template.
            fixed = len(tokens) - wild
            if fixed and same / fixed < self.similarity:
                continue
            rank = (score, same)
            if score >= self.similarity and rank > best_rank:
                best, best_rank = cluster, rank
        return best
