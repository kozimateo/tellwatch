import json
from pathlib import Path

import numpy as np
import pytest

from tellwatch.analysis import Settings, analyse
from tellwatch.cli import main
from tellwatch.decisions import extract
from tellwatch.formats import read_hands
from tellwatch.simulate import Plan, simulate
from tellwatch.stats import bh_qvalues


@pytest.fixture(scope="module")
def sim(tmp_path_factory):
    out = tmp_path_factory.mktemp("sim")
    plan = Plan(
        days=6,
        hands_per_day=700,
        players=24,
        seed=3,
        plants=[
            {"kind": "table", "share": 1.0},
            {"kind": "table", "share": 0.5},
        ],
    )
    key = simulate(plan, out)
    table = extract(read_hands([out]), samples=200)
    return out, key, table, analyse(table, Settings(permutations=100))


def test_planted_cheaters_are_flagged_and_honest_players_are_not(sim):
    _, key, _, report = sim
    cheaters = {c["name"] for c in key["cheaters"]}
    status = {p.player: p.status for p in report.players}
    assert all(status[c] == "flag" for c in cheaters)
    assert not [p for p, s in status.items() if s == "flag" and p not in cheaters]


def test_honest_scores_look_like_noise(sim):
    # When honest players decide from visible equity only, the raw score is
    # close to standard normal: no calibration is needed for it to be fair.
    _, key, _, report = sim
    cheaters = {c["name"] for c in key["cheaters"]}
    z = np.array([p.z for p in report.players if p.player not in cheaters])
    assert abs(np.median(z)) < 1.0
    assert z.std() < 1.6


def test_winning_alone_is_not_flagged(sim):
    _, key, _, report = sim
    cheaters = {c["name"] for c in key["cheaters"]}
    honest = [p for p in report.players if p.player not in cheaters and p.win_bb100 is not None]
    best = max(honest, key=lambda p: p.win_bb100)
    assert best.status != "flag"


def test_cli_writes_reports_and_scores_them(sim, tmp_path, capsys):
    out, _, _, _ = sim
    assert main(["-q", "analyse", str(out), "--out", str(tmp_path), "--samples", "200"]) == 0
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["hands_read"] == 6 * 700
    assert (tmp_path / "report.md").read_text().startswith("# tellwatch report")
    assert main(["score", str(tmp_path / "report.json"), str(out / "answer_key.json")]) == 0
    assert "caught 2 of 2" in capsys.readouterr().out


def test_cli_fail_on_flag_sets_exit_code(sim):
    out, _, _, _ = sim
    assert main(["-q", "analyse", str(out), "--samples", "200", "--fail-on-flag"]) == 1


def test_cli_reports_missing_input(tmp_path, capsys):
    assert main(["analyse", str(tmp_path)]) == 2
    assert "no hand history files" in capsys.readouterr().err


def test_bh_qvalues_match_hand_computation():
    q = bh_qvalues(np.array([0.01, 0.04, 0.03, 0.2]))
    assert np.allclose(q, [0.04, 0.16 / 3, 0.16 / 3, 0.2])


def test_hands_without_all_cards_are_skipped(tmp_path):
    f = tmp_path / "h.phh"
    f.write_text(
        "variant = 'NT'\nantes = [0, 0]\nblinds_or_straddles = [1, 2]\nmin_bet = 2\n"
        "starting_stacks = [200, 200]\n"
        "actions = ['d dh p1 AsKs', 'd dh p2 ????', 'p1 cbr 6', 'p2 f']\n"
    )
    table = extract(read_hands([Path(f)]))
    assert len(table) == 0 and table.hands_read == 1
