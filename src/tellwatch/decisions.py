"""Turning hands into decisions, each with what the player could see and what was true.

A decision is any voluntary action. It falls in one of three channels:

* FACE: facing a bet, the player folds (y = 0) or continues (y = 1);
* RAISE: facing a bet and continuing, the player calls (0) or raises (1);
* OPEN: not facing a bet, the player checks (0) or bets (1).

For each decision two equities are computed. The *visible* one is the hand's
equity against as many random hands as there are live opponents: what anyone
in the seat knows. The *true* one is its equity against the opponents' actual
cards. An honest player cannot react to the gap between the two; a player who
sees hidden cards can.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

import numpy as np

from tellwatch.equity import MAX_KNOWN, EquityRequest, compute_equity
from tellwatch.hand import Hand, Kind

FACE, RAISE, OPEN = 0, 1, 2
CHANNELS = ("face", "raise", "open")


@dataclass
class PlayerTotals:
    hands: int = 0
    net_bb: float = 0.0
    hands_with_net: int = 0


@dataclass
class DecisionTable:
    players: list[str]
    player: np.ndarray  # int32, index into players
    opponent: np.ndarray  # int32, the single live opponent, or -1 in multiway spots
    hand: np.ndarray  # int32, index of the hand in reading order
    time: np.ndarray  # float64
    street: np.ndarray  # int8
    channel: np.ndarray  # int8
    y: np.ndarray  # int8
    pot_odds: np.ndarray  # float64, to_call / (pot + to_call); 0 when not facing
    bet_to_pot: np.ndarray  # float64, size of the bet faced relative to the pot before it
    n_opp: np.ndarray  # int8
    raises: np.ndarray  # int8, bets and raises already made on this street
    opp_aggression: np.ndarray  # int8, bets and raises by opponents earlier in the hand
    initiative: np.ndarray  # int8, 1 if the player made the last bet or raise before now
    pot_bb: np.ndarray  # float64, pot before the action in big blinds
    visible: np.ndarray = field(default_factory=lambda: np.zeros(0))
    true: np.ndarray = field(default_factory=lambda: np.zeros(0))
    totals: dict[str, PlayerTotals] = field(default_factory=dict)
    hands_read: int = 0
    hands_used: int = 0
    real_time: bool = True

    def __len__(self) -> int:
        return len(self.y)


# Noise in the visible equity is not harmless: an honest player reacts to the
# real visible equity, and the part of it our estimate misses also predicts the
# truth, so a noisy estimate makes honest players look informed. Hence many
# draws for the visible side, exact river values, and a precomputed preflop
# table; the true side is mostly exact already.
VISIBLE_SAMPLES = 1500
PREFLOP_SAMPLES = 20000


def _preflop_key(hole: list[int], n_opp: int) -> tuple[int, int, bool, int]:
    hi, lo = sorted((hole[0] >> 2, hole[1] >> 2), reverse=True)
    return hi, lo, (hole[0] & 3) == (hole[1] & 3), n_opp


def _preflop_table(keys: set, seed: int) -> dict:
    """Equity of each starting-hand class against random hands, once per class."""
    reps = []
    for hi, lo, suited, n_opp in sorted(keys):
        hole = [hi * 4, lo * 4 + (0 if suited else 1)]
        reps.append(EquityRequest(hole, [], [], n_opp))
    values = compute_equity(reps, samples=PREFLOP_SAMPLES, seed=seed)
    return dict(zip(sorted(keys), values, strict=True))


def extract(
    hands: Iterable[Hand], samples: int = 400, seed: int = 1, visible_samples: int = VISIBLE_SAMPLES
) -> DecisionTable:
    names: dict[str, int] = {}
    cols: dict[str, list] = {
        k: []
        for k in (
            "action",
            "player",
            "opponent",
            "hand",
            "time",
            "street",
            "channel",
            "y",
            "pot_odds",
            "bet_to_pot",
            "n_opp",
            "raises",
            "opp_aggression",
            "initiative",
            "pot_bb",
        )
    }
    vis_req: list[EquityRequest] = []
    true_req: list[EquityRequest] = []
    totals: dict[str, PlayerTotals] = {}
    hands_read = hands_used = 0
    real_time = True

    def pid(name: str) -> int:
        return names.setdefault(name, len(names))

    for h_index, hand in enumerate(hands):
        hands_read += 1
        real_time = real_time and hand.timed
        for p in hand.players:
            t = totals.setdefault(p, PlayerTotals())
            t.hands += 1
            if p in hand.net and hand.big_blind > 0:
                t.net_bb += hand.net[p] / hand.big_blind
                t.hands_with_net += 1
        used = False
        live = list(hand.players)
        pot_before_street = sum(hand.antes.values())
        contrib = dict(hand.blinds)
        level = max(contrib.values(), default=0.0)
        street = 0
        raises = 1 if contrib else 0  # the big blind counts as the opening bet
        aggression: dict[str, int] = {}
        last_aggressor = ""
        for a in hand.actions:
            if a.street != street:
                pot_before_street += sum(contrib.values())
                contrib, level, raises, street = {}, 0.0, 0, int(a.street)
            have = contrib.get(a.player, 0.0)
            pot = pot_before_street + sum(contrib.values())
            to_call = max(level - have, 0.0)
            opps = [p for p in live if p != a.player]
            hero = hand.holes.get(a.player)
            usable = (
                a.player in live
                and hero is not None
                and 1 <= len(opps) <= MAX_KNOWN
                and all(p in hand.holes for p in opps)
            )
            if usable:
                board = hand.board[: (0, 3, 4, 5)[street]]
                if to_call > 0:
                    channels = [(FACE, int(a.kind != Kind.FOLD))]
                    if a.kind != Kind.FOLD:
                        channels.append((RAISE, int(a.kind == Kind.RAISE)))
                else:
                    channels = [(OPEN, int(a.kind in (Kind.BET, Kind.RAISE)))]
                bet_faced = to_call
                action_row = len(vis_req)
                vis_req.append(EquityRequest(hero, board, [], len(opps)))
                true_req.append(EquityRequest(hero, board, [hand.holes[p] for p in opps], 0))
                for channel, y in channels:
                    cols["action"].append(action_row)
                    cols["player"].append(pid(a.player))
                    cols["opponent"].append(pid(opps[0]) if len(opps) == 1 else -1)
                    cols["hand"].append(h_index)
                    cols["time"].append(hand.time)
                    cols["street"].append(street)
                    cols["channel"].append(channel)
                    cols["y"].append(y)
                    cols["pot_odds"].append(to_call / (pot + to_call) if to_call > 0 else 0.0)
                    cols["bet_to_pot"].append(bet_faced / max(pot - bet_faced, 1e-9))
                    cols["n_opp"].append(len(opps))
                    cols["raises"].append(min(raises, 4))
                    cols["opp_aggression"].append(min(sum(aggression.get(p, 0) for p in opps), 6))
                    cols["initiative"].append(int(last_aggressor == a.player))
                    cols["pot_bb"].append(pot / hand.big_blind if hand.big_blind > 0 else 0.0)
                used = True
            # Apply the action.
            if a.kind == Kind.FOLD:
                if a.player in live:
                    live.remove(a.player)
            else:
                contrib[a.player] = max(have, a.to_amount)
                if a.kind in (Kind.BET, Kind.RAISE):
                    raises += 1
                    aggression[a.player] = aggression.get(a.player, 0) + 1
                    last_aggressor = a.player
                    level = max(level, a.to_amount)
        hands_used += used

    # One equity per action; an action that feeds two channels shares it.
    arr = {k: np.asarray(v, dtype=np.int64 if k == "action" else None) for k, v in cols.items()}
    pre = [i for i, r in enumerate(vis_req) if not r.board]
    post = [i for i, r in enumerate(vis_req) if r.board]
    action_visible = np.zeros(len(vis_req))
    table = _preflop_table(
        {_preflop_key(list(vis_req[i].hero), vis_req[i].n_random) for i in pre}, seed
    )
    for i in pre:
        action_visible[i] = table[_preflop_key(list(vis_req[i].hero), vis_req[i].n_random)]
    action_visible[post] = compute_equity(
        [vis_req[i] for i in post], samples=visible_samples, seed=seed
    )
    visible = action_visible[arr["action"]]
    true = compute_equity(true_req, samples=samples, seed=seed + 7919)[arr["action"]]
    return DecisionTable(
        players=list(names),
        player=arr["player"].astype(np.int32),
        opponent=arr["opponent"].astype(np.int32),
        hand=arr["hand"].astype(np.int32),
        time=arr["time"].astype(np.float64),
        street=arr["street"].astype(np.int8),
        channel=arr["channel"].astype(np.int8),
        y=arr["y"].astype(np.int8),
        pot_odds=arr["pot_odds"].astype(np.float64),
        bet_to_pot=arr["bet_to_pot"].astype(np.float64),
        n_opp=arr["n_opp"].astype(np.int8),
        raises=arr["raises"].astype(np.int8),
        opp_aggression=arr["opp_aggression"].astype(np.int8),
        initiative=arr["initiative"].astype(np.int8),
        pot_bb=arr["pot_bb"].astype(np.float64),
        visible=visible,
        true=true,
        totals=totals,
        hands_read=hands_read,
        hands_used=hands_used,
        real_time=real_time,
    )
