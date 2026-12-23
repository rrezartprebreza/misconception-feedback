#!/usr/bin/env python3
"""Plot F1 per model and per misconception from result JSON files.
Usage: python3 scripts/plot_results.py RESULTS_DIR [--title "..."]"""
import argparse, glob, json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

p = argparse.ArgumentParser()
p.add_argument("results_dir")
p.add_argument("--title", default="Synthetic (AI-written) answers")
a = p.parse_args()
runs = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(a.results_dir, "*.json")))]
if not runs:
    raise SystemExit("No result files in " + a.results_dir)
names = [f"{r['model']} ({r['language']})" for r in runs]

fig, ax = plt.subplots(figsize=(8, 0.5 * len(runs) + 1.5))
bars = ax.barh(names, [r["micro"]["f1"] for r in runs], color="#2a78d6")
ax.bar_label(bars, fmt="%.2f")
ax.set(xlim=(0, 1.08), xlabel="Micro F1", title=a.title)
ax.invert_yaxis()
fig.tight_layout()
fig.savefig(os.path.join(a.results_dir, "f1_by_model.png"), dpi=200)

ids = sorted({i for r in runs for i in r["perMisconception"]})
h = 0.8 / len(runs)
fig, ax = plt.subplots(figsize=(8, 0.25 * len(ids) * len(runs) + 1.8))
for k, (r, name) in enumerate(zip(runs, names)):
    ax.barh([j + k * h for j in range(len(ids))],
            [r["perMisconception"].get(i, {}).get("f1", 0) for i in ids], h, label=name)
ax.set_yticks([j + 0.4 - h / 2 for j in range(len(ids))], ids)
ax.set(xlim=(0, 1), xlabel="F1", title=a.title)
ax.invert_yaxis()
ax.legend(fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.15))
fig.savefig(os.path.join(a.results_dir, "f1_by_misconception.png"), dpi=200, bbox_inches="tight")
print("Saved 2 graphs in", a.results_dir)
