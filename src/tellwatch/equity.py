"""Batch equity: the share of the pot a hand wins on average from a given spot."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from tellwatch import _equity

MAX_KNOWN = _equity.MAX_KNOWN_OPP


@dataclass(frozen=True)
class EquityRequest:
    hero: Sequence[int]
    board: Sequence[int]
    known: Sequence[Sequence[int]]
    """Opponents whose hole cards are fixed."""
    n_random: int
    """Further opponents dealt random hole cards."""


def compute_equity(
    requests: Sequence[EquityRequest], samples: int = 400, seed: int = 1
) -> np.ndarray:
    """Equity for each request, exact where cheap and Monte Carlo otherwise.

    Exact enumeration is used when every opponent is known and at most two
    board cards are still to come; other spots take `samples` random draws.
    """
    n = len(requests)
    hero = np.zeros((n, 2), dtype=np.int8)
    board = np.zeros((n, 5), dtype=np.int8)
    n_board = np.zeros(n, dtype=np.int8)
    known = np.zeros((n, MAX_KNOWN, 2), dtype=np.int8)
    n_known = np.zeros(n, dtype=np.int8)
    n_rand = np.zeros(n, dtype=np.int8)
    for i, r in enumerate(requests):
        if len(r.hero) != 2 or len(r.board) > 5 or len(r.known) > MAX_KNOWN:
            raise ValueError(f"request {i}: wrong number of cards or opponents")
        hero[i] = r.hero
        board[i, : len(r.board)] = r.board
        n_board[i] = len(r.board)
        for j, hole in enumerate(r.known):
            known[i, j] = hole
        n_known[i] = len(r.known)
        n_rand[i] = r.n_random
    out = np.zeros(n, dtype=np.float64)
    if n:
        _equity.equity(hero, board, n_board, known, n_known, n_rand, out, samples, seed)
    return out
