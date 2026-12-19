"""Running every test over a decision table and collecting the verdicts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

from tellwatch.decisions import CHANNELS, DecisionTable
from tellwatch.stats import bh_qvalues, changepoint, hidden_residual, normal_sf, score_terms


@dataclass
class Settings:
    flag_z: float = 4.0
    """Calibrated z at or above which a player is flagged for review."""
    watch_z: float = 2.5
    min_decisions: int = 150
    """Below this a player's score is shown but not judged."""
    pair_min_decisions: int = 40
    pair_q: float = 0.001
    pair_min_z: float = 4.5
    change_q: float = 0.01
    change_min_z: float = 4.0
    permutations: int = 300
    seed: int = 1


@dataclass
class PairResult:
    player: str
    opponent: str
    decisions: int
    z: float
    q: float
    flagged: bool


@dataclass
class PlayerResult:
    player: str
    hands: int
    decisions: int
    win_bb100: float | None
    z: float
    """Raw score: about standard normal for an honest player."""
    z_calibrated: float
    """The same score measured against this population's own spread."""
    p: float
    channel_z: dict[str, float]
    status: str
    """flag, watch, clear, or too-few-decisions."""
    reasons: list[str] = field(default_factory=list)
    change_start_time: float | None = None
    change_z: float = 0.0
    change_q: float = 1.0


@dataclass
class Report:
    hands_read: int
    hands_used: int
    decisions: int
    real_time: bool
    calibration_rate: float
    """Population signal per unit of information, the honest baseline."""
    calibration_scale: float
    settings: Settings
    players: list[PlayerResult]
    pairs: list[PairResult]

    def to_dict(self) -> dict:
        return asdict(self)


def _weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    order = np.argsort(values)
    cum = np.cumsum(weights[order])
    return float(values[order][np.searchsorted(cum, cum[-1] / 2)])


def _z(u: np.ndarray, var: np.ndarray) -> float:
    total = var.sum()
    return float(u.sum() / np.sqrt(total)) if total > 0 else 0.0


def analyse(d: DecisionTable, settings: Settings | None = None) -> Report:
    s = settings or Settings()
    rng = np.random.default_rng(s.seed)
    r = hidden_residual(d)
    terms = score_terms(d, r)

    raw: list[dict] = []
    for i, name in enumerate(d.players):
        idx = np.flatnonzero(d.player == i)
        ch = {
            CHANNELS[c]: round(
                _z(terms.u[idx[d.channel[idx] == c]], terms.var[idx[d.channel[idx] == c]]), 3
            )
            for c in range(len(CHANNELS))
        }
        raw.append(
            {"i": i, "name": name, "idx": idx, "z": _z(terms.u[idx], terms.var[idx]), "ch": ch}
        )

    # Calibration. Real players read the table better than any model of what
    # is visible, so honest players show a small positive signal per unit of
    # information, and in z-units that grows with volume. Calibrating the rate
    # (signal per unit of information) instead keeps a busy honest regular from
    # drifting up the list just because he played more.
    for x in raw:
        x["S"], x["V"] = float(terms.u[x["idx"]].sum()), float(terms.var[x["idx"]].sum())
    elig = [x for x in raw if len(x["idx"]) >= s.min_decisions and x["V"] > 0]
    if len(elig) >= 10:
        rates = np.array([x["S"] / x["V"] for x in elig])
        weights = np.array([x["V"] for x in elig])
        center = _weighted_median(rates, weights)
        resid = np.array([(x["S"] - center * x["V"]) / np.sqrt(x["V"]) for x in elig])
        # Never shrink the spread below the theoretical 1: calibration may only
        # make the test more cautious than its null distribution, not less.
        scale = max(1.0, float(1.4826 * np.median(np.abs(resid - np.median(resid)))))
    else:
        center, scale = 0.0, 1.0

    # Changepoints first, so that their p-values can be adjusted together.
    changes: list[tuple[int, float, float]] = []
    for x in raw:
        idx = x["idx"]
        order = idx[np.argsort(d.time[idx], kind="stable")]
        x["order"] = order
        if len(idx) >= s.min_decisions:
            min_var = max(terms.var[order].sum() * 0.1, 1e-9)
            changes.append(
                changepoint(terms.u[order], terms.var[order], min_var, rng, s.permutations)
            )
        else:
            changes.append((-1, 0.0, 1.0))
    change_q = bh_qvalues(np.array([c[2] for c in changes]))

    players: list[PlayerResult] = []
    for x, (k, cz, _), cq in zip(raw, changes, change_q, strict=True):
        name, idx, order = x["name"], x["idx"], x["order"]
        totals = d.totals.get(name)
        win = (
            (100 * totals.net_bb / totals.hands_with_net)
            if totals and totals.hands_with_net
            else None
        )
        z_cal = (x["S"] - center * x["V"]) / np.sqrt(x["V"]) / scale if x["V"] > 0 else 0.0
        reasons: list[str] = []
        if len(idx) < s.min_decisions:
            status = "too-few-decisions"
        elif z_cal >= s.flag_z:
            status = "flag"
            reasons.append(f"choices track hidden cards: z = {z_cal:.1f} against this population")
        else:
            status = "clear"
        if status != "too-few-decisions" and cq <= s.change_q and cz >= s.change_min_z:
            reasons.append(
                f"signal rises from decision {k + 1} of {len(order)} on: z = {cz:.1f}, q = {cq:.4f}"
                + ("" if d.real_time else " (hand order only; the input has no clock)")
            )
            if status == "clear":
                status = "flag"
        if status == "clear" and z_cal >= s.watch_z:
            status = "watch"
            reasons.append(f"above the watch line: z = {z_cal:.1f}")
        players.append(
            PlayerResult(
                player=name,
                hands=totals.hands if totals else 0,
                decisions=int(len(idx)),
                win_bb100=None if win is None else round(win, 2),
                z=round(x["z"], 3),
                z_calibrated=round(z_cal, 3),
                p=float(normal_sf(np.array([z_cal]))[0]),
                channel_z=x["ch"],
                status=status,
                reasons=reasons,
                change_start_time=float(d.time[order][k]) if k >= 0 else None,
                change_z=round(cz, 3),
                change_q=round(float(cq), 4),
            )
        )

    pairs = _pairs(d, terms, s)
    for pr in pairs:
        if pr.flagged:
            for p in players:
                if p.player == pr.player:
                    p.reasons.append(
                        f"choices track {pr.opponent}'s cards far more than other opponents': "
                        f"z = {pr.z:.1f}, q = {pr.q:.2g}"
                    )
                    if p.status in ("clear", "watch", "too-few-decisions"):
                        p.status = "flag"
    rank = {"flag": 0, "watch": 1, "clear": 2, "too-few-decisions": 3}
    players.sort(key=lambda p: (rank[p.status], -p.z_calibrated))
    return Report(
        hands_read=d.hands_read,
        hands_used=d.hands_used,
        decisions=len(d),
        real_time=d.real_time,
        calibration_rate=round(center, 5),
        calibration_scale=round(scale, 3),
        settings=s,
        players=players,
        pairs=pairs,
    )


def _pairs(d: DecisionTable, terms, s: Settings) -> list[PairResult]:
    """Is a player's signal against one opponent far above their signal against the rest?

    That is the pattern of a player who sees one victim's cards (a colluding
    partner, a compromised account). Comparing with the player's own rate
    elsewhere cancels any offset the player has everywhere.
    """
    n = len(d.players)
    player_u = np.bincount(d.player, weights=terms.u, minlength=n)
    player_v = np.bincount(d.player, weights=terms.var, minlength=n)
    hu = d.opponent >= 0
    keys = d.player[hu].astype(np.int64) * n + d.opponent[hu]
    uniq, inv, counts = np.unique(keys, return_inverse=True, return_counts=True)
    su = np.bincount(inv, weights=terms.u[hu])
    sv = np.bincount(inv, weights=terms.var[hu])
    owner = uniq // n
    rest_u, rest_v = player_u[owner] - su, player_v[owner] - sv
    keep = (counts >= s.pair_min_decisions) & (sv > 0) & (rest_v > 0)
    if not keep.any():
        return []
    z = (su[keep] / sv[keep] - rest_u[keep] / rest_v[keep]) / np.sqrt(
        1.0 / sv[keep] + 1.0 / rest_v[keep]
    )
    q = bh_qvalues(normal_sf(z))
    out = []
    for key, count, zi, qi in zip(uniq[keep], counts[keep], z, q, strict=True):
        a, b = divmod(int(key), n)
        out.append(
            PairResult(
                player=d.players[a],
                opponent=d.players[b],
                decisions=int(count),
                z=round(float(zi), 3),
                q=float(qi),
                flagged=bool(qi <= s.pair_q and zi >= s.pair_min_z),
            )
        )
    out.sort(key=lambda x: x.q)
    return out
