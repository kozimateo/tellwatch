"""The tests: does a player's choice track the part of the truth nobody could see?

For every decision we know the visible equity `v`, the true equity `t` and
the visible context (street, pot odds, bet size, opponents, raises). Two
models are fitted:

1. A population model of `t` from everything visible. Its residual `r` is
   the hidden part of the truth: how much better or worse the hand really was
   than the table could tell.
2. For each player and channel, a ridge logistic model of their choice from
   the visible context alone. This is their style: tight, loose, aggressive.

Under honesty a player's choice, given what is visible, is independent of
`r`. The efficient score statistic for adding `r` to their style model is

    S = sum((y - p) * r*),  Var(S) = sum(p * (1 - p) * r*^2)

where `r*` is `r` with the part explainable by their own style model taken
out. z = S / sqrt(Var) is close to standard normal for an honest player,
whatever their style or skill, and grows with every informed decision of a
player who sees hidden cards. The test measures use of hidden information,
not winning: a strong honest player and a losing cheater are judged on the
same scale.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tellwatch.decisions import CHANNELS, DecisionTable

RIDGE = 1.0


def _context(d: DecisionTable, idx: np.ndarray, with_truth_terms: bool) -> np.ndarray:
    v = d.visible[idx]
    street = d.street[idx]
    cols = [
        np.ones(len(idx)),
        v,
        v * v,
        d.pot_odds[idx],
        np.minimum(d.bet_to_pot[idx], 3.0),
        np.minimum(d.n_opp[idx], 3) - 1.0,
        d.raises[idx].astype(float),
        d.opp_aggression[idx].astype(float),
        d.initiative[idx].astype(float),
        np.log1p(d.pot_bb[idx]),
    ]
    for s in (1, 2, 3):
        on = (street == s).astype(float)
        cols.append(on)
        if with_truth_terms:
            # Visible equity means different things on different streets.
            cols.append(on * v)
            cols.append(on * v * v)
    if with_truth_terms:
        cols.append(v * d.pot_odds[idx])
        cols.append(v * np.minimum(d.bet_to_pot[idx], 3.0))
        cols.append(v * d.opp_aggression[idx])
        cols.append(v * np.log1p(d.pot_bb[idx]))
        cols.append(d.opp_aggression[idx] * np.log1p(d.pot_bb[idx]))
    return np.column_stack(cols)


def hidden_residual(d: DecisionTable) -> np.ndarray:
    """True equity minus what the visible context predicts, per channel."""
    r = np.zeros(len(d))
    for c in range(len(CHANNELS)):
        idx = np.flatnonzero(d.channel == c)
        if len(idx) == 0:
            continue
        x = _context(d, idx, with_truth_terms=True)
        beta, *_ = np.linalg.lstsq(x, d.true[idx], rcond=None)
        r[idx] = d.true[idx] - x @ beta
    return r


def _logistic_ridge(x: np.ndarray, y: np.ndarray, iters: int = 25) -> np.ndarray:
    beta = np.zeros(x.shape[1])
    penalty = RIDGE * np.eye(x.shape[1])
    penalty[0, 0] = 0.0  # leave the intercept free
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-np.clip(x @ beta, -30, 30)))
        w = p * (1 - p) + 1e-9
        grad = x.T @ (y - p) - penalty @ beta
        hess = (x * w[:, None]).T @ x + penalty
        step = np.linalg.solve(hess, grad)
        beta += step
        if np.max(np.abs(step)) < 1e-8:
            break
    return beta


@dataclass
class Contributions:
    """Per-decision terms of the score test; sums of these give every statistic."""

    u: np.ndarray  # (y - p) * r*
    var: np.ndarray  # p (1 - p) r*^2


def score_terms(d: DecisionTable, r: np.ndarray) -> Contributions:
    u = np.zeros(len(d))
    var = np.zeros(len(d))
    for player in range(len(d.players)):
        for c in range(len(CHANNELS)):
            idx = np.flatnonzero((d.player == player) & (d.channel == c))
            if len(idx) < 5:
                continue
            x = _context(d, idx, with_truth_terms=False)
            y = d.y[idx].astype(float)
            beta = _logistic_ridge(x, y)
            p = 1.0 / (1.0 + np.exp(-np.clip(x @ beta, -30, 30)))
            w = p * (1 - p)
            # Remove from r what the player's own style model could already
            # explain, so that fitting the style does not leak into the test.
            penalty = RIDGE * np.eye(x.shape[1])
            penalty[0, 0] = 0.0
            ri = r[idx]
            gamma = np.linalg.solve(
                (x * w[:, None]).T @ x + penalty + 1e-9 * np.eye(x.shape[1]),
                (x * w[:, None]).T @ ri,
            )
            r_star = ri - x @ gamma
            u[idx] = (y - p) * r_star
            var[idx] = w * r_star * r_star
    return Contributions(u, var)


def bh_qvalues(p: np.ndarray) -> np.ndarray:
    """Benjamini-Hochberg adjusted p-values."""
    n = len(p)
    if n == 0:
        return p
    order = np.argsort(p)
    ranked = p[order] * n / np.arange(1, n + 1)
    q = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(n)
    out[order] = np.minimum(q, 1.0)
    return out


def normal_sf(z: np.ndarray) -> np.ndarray:
    """One-sided upper tail of the standard normal."""
    from math import erfc, sqrt

    return np.array([0.5 * erfc(v / sqrt(2)) for v in np.atleast_1d(z)])


def _split_z(cu_suf, cv_suf, cu_all, cv_all):
    """z for "the late stretch differs from what came before it"."""
    cu_pre, cv_pre = cu_all - cu_suf, cv_all - cv_suf
    rate_suf = cu_suf / cv_suf
    rate_pre = cu_pre / cv_pre
    return (rate_suf - rate_pre) / np.sqrt(1.0 / cv_suf + 1.0 / cv_pre)


def best_split(u: np.ndarray, var: np.ndarray, min_var: float) -> tuple[int, float]:
    """Index where the strongest rise in signal begins, and its z.

    The late stretch is compared with the stretch before it, not with zero, so
    a constant offset shared by the whole record (an honest player who reads
    the table a little better than the model) cancels out.
    """
    cu = np.cumsum(u[::-1])[::-1]
    cv = np.cumsum(var[::-1])[::-1]
    total_u, total_v = float(u.sum()), float(var.sum())
    ks = np.flatnonzero((cv >= min_var) & (total_v - cv >= min_var))
    if len(ks) == 0:
        return -1, 0.0
    z = _split_z(cu[ks], cv[ks], total_u, total_v)
    j = int(np.argmax(z))
    return int(ks[j]), float(z[j])


def changepoint(
    u: np.ndarray,
    var: np.ndarray,
    min_var: float,
    rng: np.random.Generator,
    permutations: int = 300,
) -> tuple[int, float, float]:
    """Best split point, its z, and a p-value for "the signal begins later".

    Shuffling the order keeps every decision but destroys any time pattern,
    which is the null this test needs: the max over all split points is
    compared with the same max under random orders. Few shuffles cannot
    resolve very small p-values, so when the observed value is beyond most of
    them the tail comes from a Gumbel fit (the limit law of maxima) to the
    shuffled maxima.
    """
    k, z = best_split(u, var, min_var)
    if k < 0:
        return -1, 0.0, 1.0
    null = np.array(
        [
            best_split(u[o], var[o], min_var)[1]
            for o in (rng.permutation(len(u)) for _ in range(permutations))
        ]
    )
    hits = int((null >= z).sum())
    if hits >= 10:
        return k, z, (hits + 1) / (permutations + 1)
    beta = max(float(null.std()) * np.sqrt(6) / np.pi, 1e-9)
    mode = float(null.mean()) - 0.5772 * beta
    return k, z, float(-np.expm1(-np.exp(-(z - mode) / beta)))
