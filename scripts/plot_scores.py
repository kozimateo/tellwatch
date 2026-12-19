"""Draw every player's calibrated score from a report, planted cheaters on their own rows.

Usage: python scripts/plot_scores.py REPORT.json ANSWER_KEY.json OUT TITLE
OUT may end in .png or .webp. Needs matplotlib and Pillow, which tellwatch
itself does not depend on.
"""

import io
import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image  # noqa: E402

GROUND, INK, DIM, LINE, ACCENT = "#0b0c0d", "#efefee", "#8a8a8e", "#2e3034", "#ff7855"

report_path, key_path, out, title = sys.argv[1:5]
report = json.load(open(report_path))
players = report["players"]
key = json.load(open(key_path))
if "cheaters" in key:
    planted = {c["name"]: f"{c['cheat']}, {c['share']:.0%}" for c in key["cheaters"]}
else:
    planted = {p["player"]: p["plant_id"] for p in key["plants"]}
flag_z = report["settings"]["flag_z"]

cheaters = sorted(
    (p for p in players if p["player"] in planted), key=lambda p: p["z_calibrated"]
)
honest = [p["z_calibrated"] for p in players if p["player"] not in planted]

plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK, "axes.labelcolor": DIM,
                     "xtick.color": DIM, "ytick.color": INK})
fig, ax = plt.subplots(figsize=(10, 0.55 * (len(cheaters) + 2) + 1.4), dpi=160)
fig.patch.set_facecolor(GROUND)
ax.set_facecolor(GROUND)
rows = [f"{len(honest)} honest players"] + [planted[p["player"]] for p in cheaters]
jitter = [((i * 7919) % 100) / 100 * 0.5 - 0.25 for i in range(len(honest))]
ax.scatter(honest, jitter, s=14, color=DIM, alpha=0.9, linewidths=0)
for row, p in enumerate(cheaters, start=1):
    caught = p["status"] == "flag"
    ax.scatter([p["z_calibrated"]], [row], s=44, marker="s", color=ACCENT if caught else DIM)
    ax.text(p["z_calibrated"] + 0.4, row, f"{p['z_calibrated']:.1f}", va="center", fontsize=9,
            color=INK if caught else DIM)
ax.axvline(flag_z, color=INK, lw=0.8, alpha=0.6)
ax.text(flag_z + 0.25, len(rows) - 0.45, f"flag line, z = {flag_z:g}", fontsize=8.5, color=DIM)
ax.set_yticks(range(len(rows)), rows, fontsize=9)
ax.set_ylim(-0.6, len(rows) - 0.2)
ax.set_xlabel("calibrated z  (0 = typical player)   orange = flagged by tellwatch", fontsize=9)
ax.set_title(title, fontsize=11, loc="left", color=INK, pad=12)
ax.grid(axis="x", color=LINE, lw=0.6)
ax.set_axisbelow(True)
for side in ("top", "right", "left"):
    ax.spines[side].set_visible(False)
ax.spines["bottom"].set_color(LINE)
ax.tick_params(axis="y", length=0)
fig.tight_layout()
buf = io.BytesIO()
fig.savefig(buf, format="png", facecolor=GROUND)
Image.open(buf).save(out, **({"quality": 92} if out.endswith(".webp") else {}))
