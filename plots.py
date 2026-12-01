# plots.py -- figures for the report and slides.
#
# Reads:  data/*.csv and data/beebs/*.csv   (written by extract.py)
# Writes: results/class_sizes.png          per program: % of landing-pad functions by class size
#         results/baseline_vs_largest.png  lpad 0's one class (N) vs func-sig's largest and typical class
#         results/erasure.png              LevelDB's methods grouped three ways (as in erasure.md)
#         results/beebs_vs_real.png        landing-pad functions per program: BEEBS vs real programs
#
# Numbers come from analyze.py's analyze() and erasure.py's group_methods()/group_stats(),
# so they match results/metrics.md and results/erasure.md. "Typical class" is the
# function-weighted median: the size of the class the median landing-pad function is in.

import glob
import os
import statistics

import matplotlib
matplotlib.use("Agg")                        # write files only, no window
import matplotlib.pyplot as plt

from analyze import analyze, load_rows
from erasure import group_methods, group_stats

OUT_DIR = "results"
ORDER = ["sqlite", "redis", "leveldb", "nginx"]       # corpus order
NAMES = {"sqlite": "SQLite", "redis": "Redis", "leveldb": "LevelDB", "nginx": "nginx"}
BEEBS_GLOB = "data/beebs/*.csv"
# Categorical slots 1-2 of a colorblind-checked palette, plus neutral inks.
BLUE = "#257de0"
ORANGE = "#f47230"
INK = "#191919"
INK2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"


def fmt(value):
    if value == int(value):
        return "{:,}".format(int(value))
    return "%g" % value


def style(ax):
    for side in ["top", "right"]:
        ax.spines[side].set_visible(False)
    for side in ["left", "bottom"]:
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)


def log_axis(ax, ticks):
    # Log x axis with plain-number tick labels (1, 10, 1,000) instead of powers of ten.
    ax.set_xscale("log")
    ax.minorticks_off()
    labels = []
    for t in ticks:
        labels.append(fmt(t))
    ax.set_xticks(ticks)
    ax.set_xticklabels(labels)


def dot(ax, x, y, color, label=None):
    # A dot with a white ring, and its value printed above it.
    ax.plot(x, y, "o", color=color, markersize=10, markeredgecolor="white",
            markeredgewidth=2, zorder=3)
    if label:
        ax.annotate(label, (x, y), xytext=(0, 9), textcoords="offset points",
                    ha="center", fontsize=9, color=INK)


def save(fig, name):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, name)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", path)


def class_sizes(results):
    # One panel per program: % of landing-pad functions whose class has <= x members.
    fig, axes = plt.subplots(2, 2, figsize=(9, 5.5), sharex=True, sharey=True)
    for i in range(len(ORDER)):
        m = results[ORDER[i]]
        ax = axes[i // 2][i % 2]
        weighted = []                # one entry per function: the size of its class
        for lab in m["classes"]:
            weighted.extend([len(m["classes"][lab])] * len(m["classes"][lab]))
        weighted.sort()
        xs = [1]
        ys = [0]
        for j in range(len(weighted)):
            if j + 1 == len(weighted) or weighted[j + 1] != weighted[j]:
                xs.append(weighted[j])
                ys.append(100 * (j + 1) / len(weighted))
        style(ax)
        ax.step(xs, ys, where="post", color=BLUE, linewidth=2)
        dot(ax, m["weighted_median"], 50, BLUE)
        ax.annotate("half are in classes of %s or fewer" % fmt(m["weighted_median"]),
                    (m["weighted_median"], 50), xytext=(8, -14), textcoords="offset points",
                    fontsize=9, color=INK)
        ax.annotate("largest: %s" % fmt(m["largest"]), (m["largest"], 100), xytext=(0, 4),
                    textcoords="offset points", ha="right", va="bottom", fontsize=9, color=INK)
        ax.set_title("%s: N = %s landing-pad functions" % (NAMES[ORDER[i]], fmt(m["N"])),
                     fontsize=10, color=INK, loc="left")
        log_axis(ax, [1, 3, 10, 30, 100, 300])
        ax.set_ylim(0, 116)
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
    fig.supxlabel("Class size: functions sharing one func-sig label (log scale)", fontsize=10,
                  color=INK2)
    fig.supylabel("Landing-pad functions in a class this size or smaller", fontsize=10,
                  color=INK2)
    fig.tight_layout()
    save(fig, "class_sizes.png")


def rows_chart(rows, xlabel, legend, name, ticks):
    # rows: [(row label, [(value, color), ...])], first row on top; values on one axis.
    # ticks: tick values for a log axis, or None for a linear axis from 0.
    fig, ax = plt.subplots(figsize=(9, 0.9 * len(rows) + 1.4))
    style(ax)
    ax.grid(True, axis="x", color=GRID, linewidth=1)
    ax.grid(False, axis="y")
    for i in range(len(rows)):
        y = len(rows) - 1 - i
        values = []
        for value, color in rows[i][1]:
            values.append(value)
            dot(ax, value, y, color, fmt(value))
        ax.plot([min(values), max(values)], [y, y], color=AXIS, linewidth=2, zorder=1)
    labels = []
    for i in range(len(rows) - 1, -1, -1):
        labels.append(rows[i][0])
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels(labels, fontsize=10, color=INK)
    ax.set_ylim(-0.6, len(rows) - 0.4)
    if ticks:
        log_axis(ax, ticks)
    else:
        ax.set_xlim(0, None)
    ax.set_xlabel(xlabel, fontsize=10, color=INK2)
    for text, color in legend:
        ax.plot([], [], "o", color=color, markersize=9, label=text)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=len(legend), frameon=False,
              fontsize=9, labelcolor=INK)
    save(fig, name)


def baseline(results):
    rows = []
    for prog in ORDER:
        m = results[prog]
        rows.append((NAMES[prog], [(m["weighted_median"], BLUE), (m["largest"], ORANGE),
                                   (m["N"], INK2)]))
    legend = [("Typical func-sig class", BLUE), ("Largest func-sig class", ORANGE),
              ("lpad 0: one class of all N", INK2)]
    rows_chart(rows, "Functions an indirect call can reach (log scale)", legend,
               "baseline_vs_largest.png", [3, 10, 30, 100, 300, 1000, 3000])


def erasure(path):
    lpad_rows = []
    for row in load_rows(path):
        if row["kind"] == "define" and row["has_lpad"] == "1":
            lpad_rows.append(row)
    by_label, by_safe, by_label_class, classes_of_label = group_methods(lpad_rows)
    groupings = [("func-sig today (class erased)", by_label),
                 ("Keep class where safe (non-virtual)", by_safe),
                 ("Keep class everywhere (upper bound)", by_label_class)]
    rows = []
    for name, groups in groupings:
        count, largest, typical = group_stats(groups)[:3]
        rows.append(("%s\n%d groups" % (name, count), [(typical, BLUE), (largest, ORANGE)]))
    legend = [("Typical group", BLUE), ("Largest group", ORANGE)]
    rows_chart(rows, "Methods per group (LevelDB's 377 instance methods with a landing pad)",
               legend, "erasure.png", None)


def beebs(results):
    fig, ax = plt.subplots(figsize=(9, 2.6))
    style(ax)
    ax.grid(False, axis="y")
    sizes = []
    for path in sorted(glob.glob(BEEBS_GLOB)):
        sizes.append(analyze(load_rows(path))["N"])
    for i in range(len(sizes)):          # spread the 80 dots over 5 lanes so they stay visible
        ax.plot(sizes[i], 1 + (i % 5 - 2) * 0.09, "o", color=BLUE, markersize=7,
                markeredgecolor="white", markeredgewidth=1.5)
    # SQLite (636) and LevelDB (647) nearly coincide: nudge them apart, label one below.
    nudge = {"sqlite": 0.1, "redis": 0, "leveldb": -0.1, "nginx": 0}
    for prog in ORDER:
        y = nudge[prog]
        ax.plot(results[prog]["N"], y, "o", color=BLUE, markersize=10, markeredgecolor="white",
                markeredgewidth=2, zorder=3)
        offset = -16 if y < 0 else 9
        ax.annotate(NAMES[prog], (results[prog]["N"], y), xytext=(0, offset),
                    textcoords="offset points", ha="center", fontsize=9, color=INK)
    ax.annotate("median %s" % fmt(statistics.median(sizes)), (statistics.median(sizes), 1.3),
                ha="center", va="bottom", fontsize=9, color=INK)
    ax.set_yticks([0, 1])
    ax.set_yticklabels(["Real programs", "BEEBS (%d benchmarks)" % len(sizes)], fontsize=10,
                       color=INK)
    ax.set_ylim(-0.6, 1.6)
    log_axis(ax, [5, 10, 30, 100, 300, 1000, 3000])
    ax.set_xlabel("Landing-pad functions per program (log scale)", fontsize=10, color=INK2)
    save(fig, "beebs_vs_real.png")


def main():
    results = {}
    for prog in ORDER:
        results[prog] = analyze(load_rows("data/%s.csv" % prog))
    class_sizes(results)
    baseline(results)
    erasure("data/leveldb.csv")
    beebs(results)


main()
