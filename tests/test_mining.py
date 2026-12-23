from __future__ import annotations

from collections import defaultdict

import pytest

from logsift.demo import generate
from logsift.drain import Drain
from logsift.events import parse_line
from logsift.masking import mask


@pytest.mark.parametrize(
    ("line", "masked"),
    [
        ("took 41ms for 10.0.0.7:8080", "took <num>ms for <ip>"),
        ("id 6f1c2d3e-1111-4222-8333-abcdefabcdef done", "id <uuid> done"),
        ("commit 9f8e7d6c5b pushed", "commit <hex> pushed"),
        ("at 0x7ffee4 in main", "at <hex> in main"),
        ("mail to a.b+c@example.com", "mail to <email>"),
        ("until 2026-03-02T09:00:00Z", "until <time>"),
        ("balance -12.50 EUR", "balance <num> EUR"),
        ("python3 and utf8 stay", "python3 and utf8 stay"),
        ("the facade decoded", "the facade decoded"),
    ],
)
def test_masking(line: str, masked: str) -> None:
    assert mask(line) == masked


def test_values_become_wildcards_and_words_stay() -> None:
    drain = Drain()
    first = drain.add("login accepted for alice from office")
    second = drain.add("login accepted for bob from office")
    assert first is second
    assert first.template == "login accepted for <*> from office"


def test_known_limit_a_name_among_the_first_words_splits_the_template() -> None:
    # The first `depth` words route the line, so they have to be words.
    lines = ("user alice logged in from office", "user bob logged in from office")
    default, shallow = Drain(), Drain(depth=1)
    assert len({default.add(line).id for line in lines}) == 2
    assert len({shallow.add(line).id for line in lines}) == 1


def test_different_sentences_stay_apart() -> None:
    drain = Drain()
    a = drain.add("connection to database lost")
    b = drain.add("payment for order accepted")
    assert a is not b


def test_a_template_does_not_absorb_lines_through_its_wildcards_alone() -> None:
    drain = Drain(similarity=0.5)
    seeded = drain.seed("job <*> <*> <*> <*> finished cleanly")
    other = drain.add("job aa bb cc dd exploded badly")
    assert other is not seeded


def test_a_seeded_template_catches_its_lines() -> None:
    drain = Drain()
    seeded = drain.seed("order <num> placed by <*>")
    assert drain.add("order 17 placed by carol") is seeded


def test_the_tree_is_bounded_when_every_first_word_differs() -> None:
    drain = Drain(max_children=10, depth=1)
    for i in range(500):
        drain.add(f"{chr(97 + i % 26)}{chr(97 + i // 26)}word happened again today")
    (node,) = drain._by_length.values()
    assert len(node.children) <= 11


def test_an_empty_message_is_a_template_of_its_own() -> None:
    drain = Drain()
    assert drain.add("") is drain.add("   ")


@pytest.mark.parametrize("broken", [False, True])
def test_the_statements_behind_a_generated_log_are_recovered_exactly(broken: bool) -> None:
    drain = Drain()
    mined: dict[int, set[int]] = defaultdict(set)
    truth: dict[str, set[int]] = defaultdict(set)
    for index, (statement, line) in enumerate(generate(20_000, broken=broken)):
        mined[drain.add(parse_line(line).message).id].add(index)
        truth[statement].add(index)
    assert sorted(mined.values(), key=min) == sorted(truth.values(), key=min)
