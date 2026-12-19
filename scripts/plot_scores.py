"""Draw every player's calibrated score from a report, planted cheaters highlighted.

Usage: python scripts/plot_scores.py REPORT.json ANSWER_KEY.json OUT.png TITLE
Needs matplotlib, which tellwatch itself does not depend on.
"""

import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

report, key_path, out, title = sys.argv[1:5]
players = json.load(open(report))["players"]
key = json.load(open(key_path))
if "cheaters" in key:
    planted = {c["name"]: f"{c['cheat']}, {c['share']:.0%}" for c in key["cheaters"]}
else:
    planted = {p["player"]: p["plant_id"] for p in key["plants"]}
flag_z = json.load(open(report))["settings"]["flag_z"]

cheaters = sorted((p for p in players if p["player"] in planted), key=lambda p: p["z_calibrated"])
honest = [p["z_calibrated"] for p in players if p["player"] not in planted]

fig, ax = plt.subplots(figsize=(8, 0.5 * (len(cheaters) + 2) + 1), dpi=150)
rows = [f"{len(honest)} honest players"] + [planted[p["player"]] for p in cheaters]
jitter = [((i * 7919) % 100) / 100 * 0.5 - 0.25 for i in range(len(honest))]
ax.scatter(honest, jitter, s=14, color="#9a9a9a", alpha=0.8, linewidths=0)
for row, p in enumerate(cheaters, start=1):
    caught = p["status"] == "flag"
    ax.scatter([p["z_calibrated"]], [row], s=40, color="#1f5fbf" if caught else "#9a9a9a")
    ax.text(p["z_calibrated"] + 0.4, row, f"{p['z_calibrated']:.1f}", va="center", fontsize=8)
ax.axvline(flag_z, color="#333333", lw=1)
ax.text(flag_z + 0.2, len(rows) - 0.4, f"flag line, z = {flag_z:g}", fontsize=8, color="#333333")
ax.set_yticks(range(len(rows)), rows, fontsize=8)
ax.set_ylim(-0.6, len(rows) - 0.2)
ax.set_xlabel("calibrated z (0 = typical player); blue = flagged by tellwatch")
ax.set_title(title, fontsize=10, loc="left")
for side in ("top", "right", "left"):
    ax.spines[side].set_visible(False)
ax.tick_params(axis="y", length=0)
fig.tight_layout()
fig.savefig(out)
