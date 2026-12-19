"""Command line: `tellwatch analyse`, `tellwatch simulate`, `tellwatch score`."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from tellwatch import __version__
from tellwatch.analysis import Settings, analyse
from tellwatch.decisions import extract
from tellwatch.formats import hand_files, read_hands
from tellwatch.report import write
from tellwatch.simulate import Plan, simulate


def _log(msg: str, quiet: bool) -> None:
    if not quiet:
        print(msg, file=sys.stderr)


def cmd_analyse(a: argparse.Namespace) -> int:
    files = hand_files(a.paths)
    if not files:
        print("tellwatch: no hand history files (.phh, .phhs, .txt) found", file=sys.stderr)
        return 2
    _log(f"reading {len(files)} files", a.quiet)
    start = time.time()
    table = extract(read_hands(files), samples=a.samples, seed=a.seed)
    if len(table) == 0:
        print(
            "tellwatch: no usable decisions; the hands need every live player's hole cards",
            file=sys.stderr,
        )
        return 2
    _log(
        f"{table.hands_read:,} hands, {len(table):,} decisions in {time.time() - start:.1f}s",
        a.quiet,
    )
    settings = Settings(
        flag_z=a.flag_z, watch_z=a.watch_z, min_decisions=a.min_decisions, seed=a.seed
    )
    report = analyse(table, settings)
    if a.json:
        json.dump(report.to_dict(), sys.stdout, indent=2)
        print()
    else:
        flagged = [p for p in report.players if p.status in ("flag", "watch")]
        print(
            f"{sum(p.status == 'flag' for p in report.players)} flagged, "
            f"{sum(p.status == 'watch' for p in report.players)} watched, "
            f"{len(report.players)} players"
        )
        for p in flagged:
            print(f"  {p.status:5}  {p.player:20}  z={p.z_calibrated:6.1f}  {'; '.join(p.reasons)}")
    if a.out:
        for path in write(report, a.out):
            _log(f"wrote {path}", a.quiet)
    if a.fail_on_flag and any(p.status == "flag" for p in report.players):
        return 1
    return 0


def cmd_simulate(a: argparse.Namespace) -> int:
    plan = Plan(days=a.days, hands_per_day=a.hands_per_day, players=a.players, seed=a.seed)
    key = simulate(plan, a.out)
    _log(f"wrote {plan.days * plan.hands_per_day:,} hands and answer_key.json to {a.out}", a.quiet)
    for c in key["cheaters"]:
        _log(
            f"  planted {c['name']}: {c['cheat']}, share {c['share']}, from day {c['from_day']}",
            a.quiet,
        )
    return 0


def cmd_score(a: argparse.Namespace) -> int:
    """Compare a report with an answer key: ours, or a list of {"player": ...} plants."""
    report = json.loads(a.report.read_text())
    key = json.loads(a.answer_key.read_text())
    if "cheaters" in key:
        planted = {c["name"]: f"{c['cheat']} {c['share']}" for c in key["cheaters"]}
    else:
        planted = {p["player"]: p.get("plant_id", "planted") for p in key.get("plants", [])}
    players = sorted(report["players"], key=lambda p: -p["z_calibrated"])
    honest = [p for p in players if p["player"] not in planted]
    false_flags = [p["player"] for p in honest if p["status"] == "flag"]
    print("| Planted | Player | Status | z | Rank of all players |")
    print("| --- | --- | --- | ---: | ---: |")
    for rank, p in enumerate(players, 1):
        if p["player"] in planted:
            print(
                f"| {planted[p['player']]} | {p['player']} | {p['status']} | "
                f"{p['z_calibrated']:.2f} | {rank} |"
            )
    caught = sum(p["status"] == "flag" for p in players if p["player"] in planted)
    top = max((p["z_calibrated"] for p in honest), default=float("nan"))
    print(
        f"\ncaught {caught} of {len(planted)}; honest players flagged: {len(false_flags)} "
        f"of {len(honest)}; highest honest z: {top:.2f}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tellwatch",
        description="Find poker players whose decisions track cards they should not see.",
    )
    parser.add_argument("--version", action="version", version=f"tellwatch {__version__}")
    parser.add_argument("-q", "--quiet", action="store_true", help="no progress on stderr")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("analyse", aliases=["analyze"], help="score players in hand histories")
    p.add_argument("paths", nargs="+", type=Path, help="files or folders of .phh, .phhs or .txt")
    p.add_argument("-o", "--out", type=Path, help="write report.md, report.json, players.csv here")
    p.add_argument("--json", action="store_true", help="print the full report as JSON")
    p.add_argument("--flag-z", type=float, default=Settings.flag_z)
    p.add_argument("--watch-z", type=float, default=Settings.watch_z)
    p.add_argument("--min-decisions", type=int, default=Settings.min_decisions)
    p.add_argument("--samples", type=int, default=400, help="Monte Carlo draws per equity")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--fail-on-flag", action="store_true", help="exit 1 if anyone is flagged")
    p.set_defaults(func=cmd_analyse)

    s = sub.add_parser("simulate", help="write simulated hands with planted cheaters")
    s.add_argument("out", type=Path)
    s.add_argument("--days", type=int, default=Plan.days)
    s.add_argument("--hands-per-day", type=int, default=Plan.hands_per_day)
    s.add_argument("--players", type=int, default=Plan.players)
    s.add_argument("--seed", type=int, default=Plan.seed)
    s.set_defaults(func=cmd_simulate)

    c = sub.add_parser("score", help="compare a report.json with an answer key")
    c.add_argument("report", type=Path)
    c.add_argument("answer_key", type=Path)
    c.set_defaults(func=cmd_score)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError) as e:
        print(f"tellwatch: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
