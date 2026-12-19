from pathlib import Path

import pytest

from tellwatch.cards import parse_cards
from tellwatch.formats import read_hands
from tellwatch.formats.phh import PHHError, read_phh
from tellwatch.hand import Kind, Street

FIXTURES = Path(__file__).parent / "fixtures"


def test_pokerstars_reads_actions_cards_and_results():
    hands = list(read_hands([FIXTURES / "two_hands.txt"]))
    assert len(hands) == 2
    h = hands[0]
    assert h.players == ["Ann: B", "Bob", "Cy"]  # a name containing ": " survives
    assert h.big_blind == 1.0
    assert h.holes["Bob"] == parse_cards("7c7d")
    assert h.board == parse_cards("Ks7h2d9c")
    kinds = [(a.street, a.player, a.kind, a.to_amount) for a in h.actions]
    assert kinds[:3] == [
        (Street.PREFLOP, "Cy", Kind.FOLD, 0.0),
        (Street.PREFLOP, "Ann: B", Kind.RAISE, 3.0),
        (Street.PREFLOP, "Bob", Kind.CALL, 3.0),
    ]
    assert (Street.FLOP, "Bob", Kind.RAISE, 12.0) in kinds
    assert h.net == {"Ann: B": -15.0, "Bob": 15.0, "Cy": 0.0}
    assert hands[1].timed and hands[1].time - h.time == 60


def test_phh_single_hand(tmp_path):
    f = tmp_path / "h.phh"
    f.write_text(
        "variant = 'NT'\nantes = [0, 0]\nblinds_or_straddles = [1, 2]\nmin_bet = 2\n"
        "starting_stacks = [200, 200]\n"
        "actions = ['d dh p1 AsKs', 'd dh p2 QhQd', 'p1 cbr 6', 'p2 cc', 'd db 2c3d4h',"
        " 'p2 cc', 'p1 cbr 8', 'p2 f']\n"
        "players = ['x', 'y']\nfinishing_stacks = [212, 194]\n"
    )
    (h,) = read_phh(f)
    assert not h.timed
    assert h.blinds == {"x": 1.0, "y": 2.0}
    assert [(a.player, a.kind) for a in h.actions] == [
        ("x", Kind.RAISE),
        ("y", Kind.CALL),
        ("y", Kind.CHECK),
        ("x", Kind.BET),
        ("y", Kind.FOLD),
    ]
    assert h.net == {"x": 12.0, "y": -6.0}


def test_phh_rejects_other_variants(tmp_path):
    f = tmp_path / "h.phh"
    f.write_text("variant = 'FT'\nstarting_stacks = [1, 1]\nactions = []\n")
    with pytest.raises(PHHError):
        list(read_phh(f))
