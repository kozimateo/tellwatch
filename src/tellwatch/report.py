"""Writing a report as Markdown, JSON and CSV."""

from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

from tellwatch.analysis import Report

CAVEAT = (
    "A flag is a lead for a human reviewer, not proof of cheating. Innocent explanations "
    "include an unusually good reader of opponents, a small or unusual sample, players who "
    "share a computer or account, and errors in the hand histories (wrong cards, missing "
    "folds). Review the hands before acting."
)


def _when(t: float | None, real_time: bool) -> str:
    if t is None:
        return ""
    if not real_time:
        return f"hand {int(t) + 1}"
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")


def to_markdown(r: Report) -> str:
    flagged = [p for p in r.players if p.status == "flag"]
    watch = [p for p in r.players if p.status == "watch"]
    lines = [
        "# tellwatch report",
        "",
        f"{len(flagged)} of {len(r.players)} players flagged, {len(watch)} on the watch list. "
        f"{r.hands_read:,} hands read, {r.hands_used:,} with every live player's cards, "
        f"{r.decisions:,} decisions scored.",
        "",
        CAVEAT,
        "",
    ]
    if not r.real_time:
        lines += [
            'The input has no clock, so "later" below means later in file order.',
            "",
        ]
    if flagged or watch:
        lines += ["## Flagged and watched", ""]
        for p in flagged + watch:
            lines.append(f"### {p.player} ({p.status})")
            lines.append("")
            win = "n/a" if p.win_bb100 is None else f"{p.win_bb100:+.1f} bb/100"
            lines.append(f"{p.hands:,} hands, {p.decisions:,} decisions, result {win}.")
            lines.append("")
            for reason in p.reasons:
                lines.append(f"- {reason}")
            if p.change_start_time is not None and any("rises" in x for x in p.reasons):
                lines.append(f"- the rise starts around {_when(p.change_start_time, r.real_time)}")
            lines.append("")
    lines += [
        "## All players",
        "",
        "z is calibrated against this population: about 0 for a typical player, "
        f"{r.settings.flag_z:g} or more is flagged.",
        "",
        "| Player | Status | Hands | Decisions | Result (bb/100) | z "
        "| Fold-or-continue z | Bet-or-check z |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for p in r.players:
        win = "" if p.win_bb100 is None else f"{p.win_bb100:+.1f}"
        lines.append(
            f"| {p.player} | {p.status} | {p.hands:,} | {p.decisions:,} | {win} | "
            f"{p.z_calibrated:.2f} | {p.channel_z['face']:.2f} | {p.channel_z['open']:.2f} |"
        )
    flagged_pairs = [x for x in r.pairs if x.flagged]
    if flagged_pairs:
        lines += [
            "",
            "## Player against one opponent",
            "",
            "| Player | Opponent | Heads-up decisions | z | q |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
        for x in flagged_pairs:
            lines.append(f"| {x.player} | {x.opponent} | {x.decisions:,} | {x.z:.1f} | {x.q:.2g} |")
    lines += [
        "",
        "## Method",
        "",
        "For every decision tellwatch compares the hand's equity against random hands (what "
        "the player could know) with its equity against the opponents' real cards (what was "
        "true). A model of the whole population says how much of the truth the visible "
        "situation predicts; the rest is hidden. Each player's style is modelled from visible "
        "information alone, and a score test asks whether their choices also follow the hidden "
        "part. Scores are then calibrated against the population's own baseline "
        f"({r.calibration_rate:g} per unit of information, spread {r.calibration_scale:g}).",
        "",
    ]
    return "\n".join(lines)


def write(r: Report, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    md, js, cs = out / "report.md", out / "report.json", out / "players.csv"
    md.write_text(to_markdown(r), encoding="utf-8")
    js.write_text(json.dumps(r.to_dict(), indent=2), encoding="utf-8")
    with cs.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "player",
                "status",
                "hands",
                "decisions",
                "win_bb100",
                "z",
                "z_calibrated",
                "z_face",
                "z_raise",
                "z_open",
                "change_z",
                "change_q",
                "reasons",
            ]
        )
        for p in r.players:
            w.writerow(
                [
                    p.player,
                    p.status,
                    p.hands,
                    p.decisions,
                    p.win_bb100,
                    p.z,
                    p.z_calibrated,
                    p.channel_z["face"],
                    p.channel_z["raise"],
                    p.channel_z["open"],
                    p.change_z,
                    p.change_q,
                    " | ".join(p.reasons),
                ]
            )
    return [md, js, cs]
