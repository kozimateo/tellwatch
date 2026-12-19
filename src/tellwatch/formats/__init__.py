"""Reading hand histories from files and folders, whatever their format."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from pathlib import Path

from tellwatch.formats.phh import read_phh
from tellwatch.formats.pokerstars import read_pokerstars
from tellwatch.hand import Hand

PHH_SUFFIXES = {".phh", ".phhs"}
TEXT_SUFFIXES = {".txt", ".log"}


def _natural(path: Path) -> list:
    # "10.phh" sorts after "9.phh", so hands keep their order inside a session.
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", str(path))]


def hand_files(paths: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files.extend(
                f for f in p.rglob("*") if f.is_file() and f.suffix in PHH_SUFFIXES | TEXT_SUFFIXES
            )
        elif p.is_file():
            files.append(p)
        else:
            raise FileNotFoundError(p)
    return sorted(set(files), key=_natural)


def read_hands(paths: Iterable[Path]) -> Iterator[Hand]:
    """Every hand in the given files and folders, in file order.

    PHH hands without a date get their position in this order as their time,
    so "earlier" and "later" still mean something; the report says so.
    """
    index = 0
    for f in hand_files(paths):
        if f.suffix in PHH_SUFFIXES:
            for hand in read_phh(f, fallback_time=float(index)):
                index += 1
                yield hand
        else:
            for hand in read_pokerstars(f):
                index += 1
                yield hand
