"""Reader for PokerStars-style text hand histories (no-limit hold'em, cash games).

Many sites and tools export this layout. Hole cards of every player must be
present ("Dealt to NAME [..]" or shown at showdown) for a hand to be useful;
hands that lack them are still read, and later skipped by the analysis.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterator
from pathlib import Path

from tellwatch.cards import parse_cards
from tellwatch.hand import Action, Hand, Kind, Street

_HEADER = re.compile(
    r"^(?:PokerStars )?Hand #(\S+?):.*?\(([^)]*)\).*?(\d{4}/\d{2}/\d{2} \d{1,2}:\d{2}:\d{2})"
)
_TABLE = re.compile(r"^Table '([^']*)'")
_SEAT = re.compile(r"^Seat \d+: (.+?) \(\D?([\d.,]+) in chips")
_DEALT = re.compile(r"^Dealt to (.+?) \[([^\]]+)\]")
_SHOWS = re.compile(r"^(.+?): shows \[([^\]]+)\]")
_STREET = re.compile(r"^\*\*\* (FLOP|TURN|RIVER) \*\*\*.*\[([^\]]+)\]\s*$")
_UNCALLED = re.compile(r"^Uncalled bet \(\D?([\d.,]+)\) returned to (.+)$")
_COLLECTED = re.compile(r"^(.+?) collected \D?([\d.,]+)")
_STREETS = {"FLOP": Street.FLOP, "TURN": Street.TURN, "RIVER": Street.RIVER}


class PokerStarsError(ValueError):
    pass


def _num(text: str) -> float:
    return float(text.replace(",", "").lstrip("$€£"))


def read_pokerstars(path: Path) -> Iterator[Hand]:
    block: list[str] = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = line.rstrip()
        if _HEADER.match(line) and block:
            yield _hand(block, path)
            block = []
        if line or block:
            block.append(line)
    if block:
        yield _hand(block, path)


def _hand(lines: list[str], path: Path) -> Hand:
    m = _HEADER.match(lines[0])
    if not m:
        raise PokerStarsError(f"{path}: hand does not start with a header: {lines[0]!r}")
    hand_id = m.group(1)
    stakes = [s for s in re.split(r"[/ ]", m.group(2)) if re.fullmatch(r"\D?[\d.,]+", s)]
    big_blind = _num(stakes[1]) if len(stakes) >= 2 else 1.0
    when = dt.datetime.strptime(m.group(3), "%Y/%m/%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)

    table = ""
    players: list[str] = []
    holes: dict[str, list[int]] = {}
    blinds: dict[str, float] = {}
    antes: dict[str, float] = {}
    board: list[int] = []
    actions: list[Action] = []
    invested: dict[str, float] = {}
    collected: dict[str, float] = {}
    street = Street.PREFLOP
    contrib: dict[str, float] = {}
    in_summary = False

    def actor_of(line: str) -> tuple[str, str] | None:
        # Names can contain ": ", so match against the seated names, longest first.
        for name in sorted(players, key=len, reverse=True):
            if line.startswith(name + ": "):
                return name, line[len(name) + 2 :]
        return None

    for line in lines[1:]:
        if line.startswith("*** SUMMARY"):
            in_summary = True
        if in_summary:
            continue
        if t := _TABLE.match(line):
            table = t.group(1)
            continue
        if not actions and not holes and (s := _SEAT.match(line)):
            players.append(s.group(1))
            continue
        if d := _DEALT.match(line):
            holes[d.group(1)] = parse_cards(d.group(2))
            continue
        if st := _STREET.match(line):
            street = _STREETS[st.group(1)]
            board = (
                parse_cards(st.group(2))
                if street == Street.FLOP
                else board + parse_cards(st.group(2))
            )
            contrib = {}
            continue
        if u := _UNCALLED.match(line):
            name = u.group(2)
            invested[name] = invested.get(name, 0.0) - _num(u.group(1))
            continue
        if sh := _SHOWS.match(line):
            holes.setdefault(sh.group(1), parse_cards(sh.group(2)))
            continue
        hit = actor_of(line)
        if hit is None:
            if c := _COLLECTED.match(line):
                collected[c.group(1)] = collected.get(c.group(1), 0.0) + _num(c.group(2))
            continue
        name, rest = hit
        rest = rest.replace(" and is all-in", "")
        have = contrib.get(name, 0.0)
        words = rest.split()
        verb = words[0] if words else ""
        if rest.startswith("posts the ante"):
            amount = _num(words[-1])
            antes[name] = antes.get(name, 0.0) + amount
            invested[name] = invested.get(name, 0.0) + amount
        elif rest.startswith("posts"):
            amount = _num(words[-1])
            blinds[name] = blinds.get(name, 0.0) + amount
            contrib[name] = have + amount
            invested[name] = invested.get(name, 0.0) + amount
        elif verb == "folds":
            actions.append(Action(street, name, Kind.FOLD, have))
        elif verb == "checks":
            actions.append(Action(street, name, Kind.CHECK, have))
        elif verb == "calls":
            amount = _num(words[1])
            contrib[name] = have + amount
            invested[name] = invested.get(name, 0.0) + amount
            actions.append(Action(street, name, Kind.CALL, contrib[name]))
        elif verb == "bets":
            amount = _num(words[1])
            contrib[name] = have + amount
            invested[name] = invested.get(name, 0.0) + amount
            actions.append(Action(street, name, Kind.BET, contrib[name]))
        elif verb == "raises":
            to = _num(words[3])
            invested[name] = invested.get(name, 0.0) + (to - have)
            contrib[name] = to
            actions.append(Action(street, name, Kind.RAISE, to))
        # Anything else (chat, "doesn't show hand", time-outs) carries no decision.

    net = {p: collected.get(p, 0.0) - invested.get(p, 0.0) for p in players}
    return Hand(
        hand_id=hand_id,
        time=when.timestamp(),
        players=players,
        big_blind=big_blind,
        blinds=blinds,
        antes=antes,
        holes=holes,
        board=board,
        actions=actions,
        net=net,
        table=table,
    )
