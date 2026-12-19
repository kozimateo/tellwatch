"""Reader for the Poker Hand History (PHH) format, https://phh.readthedocs.io.

Only no-limit hold'em ("NT") hands are read. A `.phh` file holds one hand; a
`.phhs` file holds many, each under its own `[n]` table.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import tomllib

from tellwatch.cards import parse_cards
from tellwatch.hand import Action, Hand, Kind, Street


class PHHError(ValueError):
    pass


def read_phh(path: Path, fallback_time: float = 0.0) -> Iterator[Hand]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if path.suffix == ".phhs":
        for key in sorted(data, key=lambda k: (len(k), k)):
            yield _hand(data[key], f"{path}#{key}", fallback_time)
    else:
        yield _hand(data, str(path), fallback_time)


def _time(d: dict, fallback: float) -> float:
    if all(k in d for k in ("year", "month", "day")):
        t = d.get("time", dt.time(0))
        if isinstance(t, str):
            t = dt.time.fromisoformat(t)
        stamp = dt.datetime(
            d["year"], d["month"], d["day"], t.hour, t.minute, t.second, tzinfo=dt.timezone.utc
        )
        return stamp.timestamp()
    return fallback


def _hand(d: dict, source: str, fallback_time: float) -> Hand:
    if d.get("variant") != "NT":
        raise PHHError(f"{source}: only no-limit hold'em (variant 'NT') is supported")
    names = list(d.get("players") or [f"p{i + 1}" for i in range(len(d["starting_stacks"]))])
    seat = {f"p{i + 1}": name for i, name in enumerate(names)}
    blinds_list = d.get("blinds_or_straddles", [])
    antes_list = d.get("antes", [])
    blinds = {names[i]: float(b) for i, b in enumerate(blinds_list) if b}
    antes = {names[i]: float(a) for i, a in enumerate(antes_list) if a}
    big_blind = float(max(blinds_list)) if blinds_list else float(d.get("min_bet", 1))

    holes: dict[str, list[int]] = {}
    board: list[int] = []
    actions: list[Action] = []
    street = Street.PREFLOP
    contrib = dict(blinds)  # street contributions, blinds count on the first street
    level = max(contrib.values(), default=0.0)

    for raw in d["actions"]:
        text = raw.split("#", 1)[0].strip()
        if not text:
            continue
        parts = text.split()
        if parts[0] == "d":
            if parts[1] == "dh":
                cards = parts[3] if len(parts) > 3 else ""
                if cards and "?" not in cards:
                    holes[seat[parts[2]]] = parse_cards(cards)
            elif parts[1] == "db":
                board.extend(parse_cards(parts[2]))
                street = Street(min(int(street) + 1, 3))
                contrib, level = {}, 0.0
            continue
        actor = seat.get(parts[0])
        if actor is None:
            raise PHHError(f"{source}: unknown actor in {raw!r}")
        verb = parts[1]
        have = contrib.get(actor, 0.0)
        if verb == "f":
            actions.append(Action(street, actor, Kind.FOLD, have))
        elif verb == "cc":
            if level > have:
                actions.append(Action(street, actor, Kind.CALL, level))
                contrib[actor] = level
            else:
                actions.append(Action(street, actor, Kind.CHECK, have))
        elif verb == "cbr":
            amount = float(parts[2])
            kind = Kind.RAISE if level > 0 else Kind.BET
            actions.append(Action(street, actor, kind, amount))
            contrib[actor] = amount
            level = max(level, amount)
        elif verb in ("sm", "sd"):  # show or muck at showdown, not a decision
            if len(parts) > 2 and "?" not in parts[2]:
                holes.setdefault(actor, parse_cards(parts[2]))
        else:
            raise PHHError(f"{source}: unsupported action {raw!r}")

    net: dict[str, float] = {}
    if "finishing_stacks" in d:
        for i, name in enumerate(names):
            net[name] = float(d["finishing_stacks"][i]) - float(d["starting_stacks"][i])

    return Hand(
        hand_id=source,
        time=_time(d, fallback_time),
        players=names,
        big_blind=big_blind,
        blinds=blinds,
        antes=antes,
        holes=holes,
        board=board,
        actions=actions,
        net=net,
        table=str(d.get("table", "")),
        timed=all(k in d for k in ("year", "month", "day")),
    )
