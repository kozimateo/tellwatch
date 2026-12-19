"""A small no-limit hold'em simulator with planted cheaters, for demos and tests.

The bots are simple on purpose: each decides from its hand's equity, its own
style and some noise. Honest bots see only their equity against random hands;
a planted cheater, on a share of its decisions, uses its equity against the
cards it can see. The output is PHH, the same format real hand histories come
in, plus an answer key the detector never reads.

Because honest bots here decide from exactly the visible equity that tellwatch
models, this simulator is the easy case. The harder evidence comes from hands
the tool did not generate (see the README).
"""

from __future__ import annotations

import datetime as dt
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tellwatch.cards import card_str
from tellwatch.equity import EquityRequest, compute_equity

BIG_BLIND = 100
STACK = 100 * BIG_BLIND


@dataclass
class Bot:
    name: str
    looseness: float  # lowers the equity needed to continue
    aggression: float  # lowers the equity needed to bet or raise
    noise: float  # how far from its rule a decision strays
    cheat: str = ""  # "", "table" (sees everyone) or "victim" (sees one player)
    share: float = 0.0  # share of decisions on which the cheater uses what it sees
    victim: str = ""
    from_day: int = 0


@dataclass
class Plan:
    days: int = 20
    hands_per_day: int = 1000
    players: int = 40
    seed: int = 7
    plants: list[dict] = field(
        default_factory=lambda: [
            {"kind": "table", "share": 1.0},
            {"kind": "table", "share": 0.3},
            {"kind": "victim", "share": 1.0},
            {"kind": "table", "share": 1.0, "start": 0.6},
        ]
    )


def _bots(plan: Plan, rng: random.Random) -> list[Bot]:
    bots = [
        Bot(
            name=f"player{i:03d}",
            looseness=rng.uniform(-0.05, 0.12),
            aggression=rng.uniform(-0.05, 0.15),
            noise=rng.uniform(0.02, 0.12),
        )
        for i in range(plan.players)
    ]
    for k, spec in enumerate(plan.plants):
        b = bots[k]
        b.cheat = spec["kind"]
        b.share = spec.get("share", 1.0)
        # "start" is the share of the period that passes before cheating begins.
        b.from_day = int(spec.get("start", 0.0) * plan.days)
        if b.cheat == "victim":
            b.victim = bots[len(bots) - 1 - k].name
    return bots


class _Table:
    """One hand: blinds, four betting rounds, showdown."""

    def __init__(self, seats: list[Bot], rng: random.Random, day: int, seed: int):
        self.seats, self.rng, self.day, self.seed = seats, rng, day, seed
        deck = list(range(52))
        rng.shuffle(deck)
        self.holes = {b.name: [deck.pop(), deck.pop()] for b in seats}
        self.full_board = [deck.pop() for _ in range(5)]
        self.actions: list[str] = [
            f"d dh p{i + 1} {card_str(h[0])}{card_str(h[1])}"
            for i, h in enumerate(self.holes[b.name] for b in seats)
        ]
        self.live = [b.name for b in seats]
        self.invested = {b.name: 0 for b in seats}

    def equity(self, bot: Bot, board: list[int]) -> float:
        opps = [p for p in self.live if p != bot.name]
        cheating = (
            bot.cheat
            and self.day >= bot.from_day
            and self.rng.random() < bot.share
            and (bot.cheat == "table" or bot.victim in opps)
        )
        if cheating:
            seen = opps if bot.cheat == "table" else [bot.victim]
            req = EquityRequest(
                self.holes[bot.name], board, [self.holes[p] for p in seen], len(opps) - len(seen)
            )
        else:
            req = EquityRequest(self.holes[bot.name], board, [], len(opps))
        self.seed += 1
        return float(compute_equity([req], samples=150, seed=self.seed)[0])

    def play(self) -> dict[str, int]:
        names = [b.name for b in self.seats]
        bots = {b.name: b for b in self.seats}
        index = {n: i for i, n in enumerate(names)}
        for street, n_board in enumerate((0, 3, 4, 5)):
            board = self.full_board[:n_board]
            if street:
                new = board[(0, 3, 4, 5)[street - 1] :]
                self.actions.append("d db " + "".join(card_str(c) for c in new))
            contrib = {n: 0 for n in names}
            if street == 0:
                contrib[names[0]], contrib[names[1]] = BIG_BLIND // 2, BIG_BLIND
            level = max(contrib.values())
            raises = 1 if street == 0 else 0
            # Heads-up the small blind acts first before the flop, as in real play.
            order = names[2:] + names[:2] if street == 0 and len(names) > 2 else names
            to_act = [n for n in order if n in self.live]
            while to_act and len(self.live) > 1:
                n = to_act.pop(0)
                if n not in self.live:
                    continue
                bot = bots[n]
                stack_left = STACK - self.invested[n] - contrib[n]
                if stack_left <= 0:
                    continue
                pot = sum(self.invested.values()) + sum(contrib.values())
                to_call = level - contrib[n]
                e = self.equity(bot, board) + self.rng.gauss(0, bot.noise)
                multi = 0.04 * (len(self.live) - 2)
                if to_call > 0:
                    odds = to_call / (pot + to_call)
                    if e < odds - bot.looseness + multi:
                        self.actions.append(f"p{index[n] + 1} f")
                        self.live.remove(n)
                        continue
                    if raises < 3 and e > 0.72 - bot.aggression + multi:
                        target = min(level * 3, contrib[n] + stack_left)
                        if target > level:
                            self.actions.append(f"p{index[n] + 1} cbr {target}")
                            contrib[n], level, raises = target, target, raises + 1
                            to_act = [p for p in self._after(order, n) if p in self.live]
                            continue
                    contrib[n] = min(level, contrib[n] + stack_left)
                    self.actions.append(f"p{index[n] + 1} cc")
                else:
                    if e > 0.6 - bot.aggression + multi and stack_left > 0:
                        size = max(BIG_BLIND, int(pot * 0.66))
                        target = min(contrib[n] + size, contrib[n] + stack_left)
                        self.actions.append(f"p{index[n] + 1} cbr {target}")
                        contrib[n], level, raises = target, target, raises + 1
                        to_act = [p for p in self._after(order, n) if p in self.live]
                        continue
                    self.actions.append(f"p{index[n] + 1} cc")
            for p, c in contrib.items():
                self.invested[p] += c
            if len(self.live) == 1:
                break
        return self._settle()

    @staticmethod
    def _after(order: list[str], n: str) -> list[str]:
        i = order.index(n)
        return order[i + 1 :] + order[:i]

    def _settle(self) -> dict[str, int]:
        from tellwatch import _equity

        pot = sum(self.invested.values())
        if len(self.live) == 1:
            winners = self.live
        else:
            scores = {p: _equity.eval7(bytes(self.holes[p] + self.full_board)) for p in self.live}
            best = max(scores.values())
            winners = [p for p, s in scores.items() if s == best]
            for p in self.live:
                h = self.holes[p]
                i = [b.name for b in self.seats].index(p)
                self.actions.append(f"p{i + 1} sm {card_str(h[0])}{card_str(h[1])}")
        net = {p: -v for p, v in self.invested.items()}
        for w in winners:
            net[w] += pot // len(winners)
        return net


def simulate(plan: Plan, out: Path) -> dict:
    rng = random.Random(plan.seed)
    bots = _bots(plan, rng)
    out.mkdir(parents=True, exist_ok=True)
    epoch = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    seed = plan.seed * 1_000_003
    for day in range(plan.days):
        lines: list[str] = []
        for h in range(plan.hands_per_day):
            size = rng.choice((2, 2, 3, 6, 6))
            seats = rng.sample(bots, size)
            table = _Table(seats, rng, day, seed)
            net = table.play()
            seed = table.seed + 1
            when = epoch + dt.timedelta(days=day, seconds=int(h * 86400 / plan.hands_per_day))
            lines.append(_phh(table, net, when, f"{day:03d}-{h:05d}"))
        (out / f"day{day:03d}.phhs").write_text("\n".join(lines), encoding="utf-8")
    key = {
        "about": "Answer key for the simulated hands. tellwatch never reads this file.",
        "plan": asdict(plan),
        "cheaters": [asdict(b) for b in bots if b.cheat],
    }
    (out / "answer_key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    return key


def _phh(table: _Table, net: dict[str, int], when: dt.datetime, hand_id: str) -> str:
    names = [b.name for b in table.seats]
    blinds = [BIG_BLIND // 2, BIG_BLIND] + [0] * (len(names) - 2)
    finishing = [STACK + net[n] for n in names]
    actions = ",\n  ".join(json.dumps(a) for a in table.actions)
    return (
        f"[{hand_id}]\n"
        "variant = 'NT'\n"
        f"antes = {[0] * len(names)}\n"
        f"blinds_or_straddles = {blinds}\n"
        f"min_bet = {BIG_BLIND}\n"
        f"starting_stacks = {[STACK] * len(names)}\n"
        f"actions = [\n  {actions},\n]\n"
        f"players = {json.dumps(names)}\n"
        f"finishing_stacks = {finishing}\n"
        f"year = {when.year}\nmonth = {when.month}\nday = {when.day}\n"
        f"time = {when.strftime('%H:%M:%S')}\n"
    )
