import random

import numpy as np
import pytest

from tellwatch import _equity
from tellwatch.cards import card_str, parse_cards
from tellwatch.equity import EquityRequest, compute_equity

phevaluator = pytest.importorskip("phevaluator")


def _score(cards):
    return _equity.eval7(bytes(cards))


def test_evaluator_orders_hands_like_reference():
    # phevaluator is an independent, widely used evaluator (lower rank = better).
    rng = random.Random(7)
    for _ in range(20000):
        deck = rng.sample(range(52), 9)
        board, a, b = deck[:5], deck[5:7], deck[7:9]
        ours = np.sign(_score(a + board) - _score(b + board))
        ref_a = phevaluator.evaluate_cards(*[card_str(c) for c in a + board])
        ref_b = phevaluator.evaluate_cards(*[card_str(c) for c in b + board])
        assert ours == np.sign(ref_b - ref_a), [card_str(c) for c in board + a + b]


@pytest.mark.parametrize(
    "better, worse",
    [
        ("AhKhQhJhTh2c3d", "9s9h9d9c2h3c4d"),  # royal flush > quads
        ("5h4h3h2hAh9c9d", "AsKsQsJs9s2c3d"),  # steel wheel > ace-high flush
        ("AsAhAdKcKh2c3d", "AsAhAdQcQh2c3d"),  # aces full of kings > of queens
        ("6c5d4h3s2c9d9h", "5c4d3h2sAcKdKh"),  # six-high straight > wheel
        ("AsAhKdKc4h3c2d", "AsAhKdKc3h2c2d"),  # two pair kicker
    ],
)
def test_known_rankings(better, worse):
    assert _score(parse_cards(better)) > _score(parse_cards(worse))


def test_river_equity_against_known_hand_is_exact():
    req = EquityRequest(
        hero=parse_cards("AhAd"),
        board=parse_cards("2c7d9hJsKc"),
        known=[parse_cards("KhKd")],
        n_random=0,
    )
    assert compute_equity([req])[0] == 0.0


def test_turn_equity_matches_brute_force():
    # Flush draw against a set: checked against a direct count over every river.
    req = EquityRequest(
        hero=parse_cards("AhQh"),
        board=parse_cards("2h7h9cJs"),
        known=[parse_cards("9s9d")],
        n_random=0,
    )
    deck = [c for c in range(52) if c not in parse_cards("AhQh2h7h9cJs9s9d")]
    wins = 0
    for river in deck:
        hero = _score(parse_cards("AhQh2h7h9cJs") + [river])
        opp = _score(parse_cards("9s9d2h7h9cJs") + [river])
        wins += hero > opp
    assert compute_equity([req])[0] == pytest.approx(wins / len(deck))


def test_preflop_aces_against_random_hand():
    req = EquityRequest(hero=parse_cards("AsAc"), board=[], known=[], n_random=1)
    eq = compute_equity([req], samples=20000)[0]
    assert eq == pytest.approx(0.852, abs=0.01)


def test_monte_carlo_is_reproducible():
    rng = random.Random(3)
    reqs = []
    for _ in range(50):
        cards = rng.sample(range(52), 5)
        reqs.append(EquityRequest(hero=cards[:2], board=cards[2:5], known=[], n_random=2))
    first = compute_equity(reqs, samples=300, seed=11)
    assert np.array_equal(first, compute_equity(reqs, samples=300, seed=11))
    assert not np.array_equal(first, compute_equity(reqs, samples=300, seed=12))


def test_rejects_repeated_cards():
    req = EquityRequest(hero=parse_cards("AhAh"), board=[], known=[], n_random=1)
    with pytest.raises(ValueError):
        compute_equity([req])
