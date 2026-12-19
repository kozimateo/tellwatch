"""A format-neutral record of one hand of no-limit hold'em."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Street(IntEnum):
    PREFLOP = 0
    FLOP = 1
    TURN = 2
    RIVER = 3


class Kind(IntEnum):
    FOLD = 0
    CHECK = 1
    CALL = 2
    BET = 3
    RAISE = 4


@dataclass(frozen=True)
class Action:
    street: Street
    player: str
    kind: Kind
    to_amount: float
    """The player's total contribution on this street after the action."""


@dataclass
class Hand:
    hand_id: str
    time: float
    """Seconds since the epoch, or a running index when the source has no clock."""
    players: list[str]
    """Everyone dealt in, in seat order."""
    big_blind: float
    blinds: dict[str, float]
    """Forced preflop contributions (blinds and straddles), not decisions."""
    antes: dict[str, float]
    holes: dict[str, list[int]]
    board: list[int]
    actions: list[Action]
    net: dict[str, float] = field(default_factory=dict)
    """Chips won or lost by each player, when the source says."""
    table: str = ""
    timed: bool = True
    """False when `time` is only the hand's position in the input."""
