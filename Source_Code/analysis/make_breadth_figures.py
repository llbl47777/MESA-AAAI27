#!/usr/bin/env python3
"""Regenerate the two empirical breadth-study figures used by the main paper.

``fig_gmaze`` is rebuilt from the run-level G batch, including the paper's
map-level Hodges--Lehmann aggregation.  ``fig_anytime`` uses the released
checkpoint summary, which ``check_paper_data.py`` independently recomputes from
the 7,500 B-batch rows. The conceptual overview has its own source script.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.colors import to_rgb
import numpy as np


plt.rcParams.update({
    "pdf.fonttype": 42, "ps.fonttype": 42,
    "font.family": "serif", "font.serif": ["Times New Roman", "Times", "DejaVu Serif"], "mathtext.fontset": "dejavuserif",
    "font.size": 10, "axes.labelsize": 10, "xtick.labelsize": 9.5, "ytick.labelsize": 9.5,
    "legend.fontsize": 9.5, "axes.linewidth": 0.6, "legend.frameon": False,
})
C = {"blue": "#0072B2", "orange": "#E69F00", "green": "#009E73", "verm": "#D55E00",
     "sky": "#56B4E9", "purple": "#CC79A7", "black": "#000000"}
HALO = [pe.withStroke(linewidth=1.8, foreground="white")]


def save(fig, outdir: Path, name: str) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    fig.savefig(outdir / f"{name}.pdf", bbox_inches="tight", pad_inches=0.02)
    fig.savefig(outdir / f"{name}.png", bbox_inches="tight", pad_inches=0.02, dpi=600)
    plt.close(fig)
    print(f"wrote {name}.pdf/.png")


def nospines(ax) -> None:
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)


def repel(values, gap):
    order = np.argsort(values)
    adjusted = np.array(values, dtype=float)
    for position in range(1, len(order)):
        previous, current = order[position - 1], order[position]
        if adjusted[current] - adjusted[previous] < gap:
            adjusted[current] = adjusted[previous] + gap
    return adjusted


def hodges_lehmann(values: list[float]) -> float:
    walsh = [(values[i] + values[j]) / 2.0
             for i in range(len(values)) for j in range(i, len(values))]
    return float(statistics.median(walsh))


def generated_ecdf(runlevel: Path) -> dict[str, list[float]]:
    paired = defaultdict(dict)
    with gzip.open(runlevel, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["batch"] != "G" or row["arm"] not in {"stock", "rr5_v5"} or row["status"] != "ok":
                continue
            if not row.get("delay"):
                continue
            key = (row["host"], row["map"], row["N"], row["scen"], row["rep"])
            paired[key][row["arm"]] = float(row["delay"])
    grouped = defaultdict(list)
    for (host, map_name, _agents, _scenario, _rep), arms in paired.items():
        if "stock" in arms and "rr5_v5" in arms:
            grouped[(host, map_name)].append(
                100.0 * math.log((arms["rr5_v5"] + 1.0) / (arms["stock"] + 1.0))
            )
    output = defaultdict(list)
    for (_host, map_name), values in grouped.items():
        for family in ("gmazeb", "gmaze", "gpogm", "gpogr", "grandom", "groom", "gtiles", "gware"):
            if map_name.startswith(family):
                output[family].append(hodges_lehmann(values))
                break
    if sum(map(len, output.values())) != 890:
        raise SystemExit("generated-map figure expected 890 host-map estimates")
    return {family: sorted(values) for family, values in output.items()}


def fig_anytime(figdata: dict, outdir: Path) -> None:
    checkpoints = [60, 120, 180, 240, 300]
    data = figdata["anytime50"]["agg"]
    styles = {
        "stock": (C["black"], 1.2, (0, (4, 2)), "original"),
        "rr50_v5": (C["verm"], 1.6, "-", r"$\delta=50$"),
        "rr20_v5": (C["orange"], 1.4, "-", r"$\delta=20$"),
        "full": (C["blue"], 1.9, "-", "MESA-Auto"),
        "spsa_20": (C["purple"], 1.2, "-", "SPSA-only"),
        "rr5_v5": (C["green"], 2.2, "-", "MESA-Band5"),
    }
    fig, ax = plt.subplots(figsize=(3.35, 2.65))
    order = ["rr50_v5", "rr20_v5", "stock", "spsa_20", "full", "rr5_v5"]
    for arm in order:
        color, width, linestyle, _label = styles[arm]
        values = [data[arm][str(t)]["med"] for t in checkpoints]
        if arm in {"rr50_v5", "rr5_v5"}:
            lower = [data[arm][str(t)]["lo"] for t in checkpoints]
            upper = [data[arm][str(t)]["hi"] for t in checkpoints]
            ax.fill_between(checkpoints, lower, upper, color=color, alpha=0.10, lw=0)
        ax.plot(checkpoints, values, color=color, lw=width, ls=linestyle, marker="o", ms=2.5)
    final_values = [data[arm]["300"]["med"] for arm in order]
    adjusted = repel(final_values, 0.028)
    for arm, value, label_y in zip(order, final_values, adjusted):
        color, _width, _linestyle, label = styles[arm]
        ax.plot([300, 314], [value, label_y], color=color, lw=0.55, clip_on=False)
        ax.text(318, label_y, label, color=color, va="center", fontsize=6.6, clip_on=False,
                fontweight="bold" if arm == "rr5_v5" else "normal")
    ax.set_xlabel("wall-clock budget (s)")
    ax.set_ylabel("median cellwise delay ratio\nto the original host")
    ax.set_xlim(55, 300); ax.set_ylim(0.73, 1.03); ax.set_xticks(checkpoints)
    ax.grid(axis="y", alpha=0.25, lw=0.5); nospines(ax)
    fig.tight_layout()
    save(fig, outdir, "fig_anytime")


def fig_gmaze(figdata: dict, runlevel: Path, outdir: Path) -> None:
    """Plot only the frozen MESA-Band5 generated-map battery.

    The earlier version placed a historical MESA-Auto braid control beside the
    frozen Band5 result. Keeping one experimental generation in this figure
    makes its estimand and pairing unambiguous.
    """
    del figdata  # retained in the signature for the shared command-line entry point
    ecdf = generated_ecdf(runlevel)
    # Compact single-column distribution view.  Individual estimates are
    # circular points; only the family median is encoded by a vertical line.
    fig, ax = plt.subplots(figsize=(3.32, 2.52), constrained_layout=True)
    order = ["grandom", "gpogr", "gtiles", "gware", "gmazeb", "gpogm", "groom", "gmaze"]
    labels = {
        "grandom": "open random", "gpogr": "POGEMA random", "gtiles": "city tiles",
        "gware": "warehouse", "gmazeb": "braided maze", "gpogm": "POGEMA maze",
        "groom": "rooms", "gmaze": "perfect maze",
    }
    colors = {
        "grandom": C["blue"], "gpogr": C["verm"], "gtiles": C["green"],
        "gware": C["orange"], "gmazeb": C["sky"], "gpogm": C["purple"],
        "groom": "#A6761D", "gmaze": "#333333",
    }
    rng = np.random.default_rng(1)
    positions = list(range(len(order) - 1, -1, -1))
    for family, y in zip(order, positions):
        values = np.asarray(ecdf[family])
        point = float(np.median(values))
        color = colors[family]
        median_color = tuple(0.62 * channel for channel in to_rgb(color))
        reduction = 100.0 * (1.0 - math.exp(point / 100.0))
        ax.plot([-70, 32], [y, y], color="#E1E1E1", lw=0.55, zorder=0)
        ax.scatter(values, y + rng.uniform(-0.18, 0.18, len(values)), s=8,
                   color=color, marker="o", alpha=0.48, linewidth=0, zorder=1)
        ax.plot([point, point], [y - 0.28, y + 0.28], color=median_color,
                lw=1.65, solid_capstyle="butt", zorder=3)
        ax.text(31.2, y, f"{reduction:.1f}%", color=median_color,
                ha="right", va="center", fontsize=9.0, fontweight="semibold",
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.88, "pad": 0.45},
                zorder=4)
    ax.axvline(0, color="#888888", lw=0.75, ls=(0, (2, 2)))
    ax.set_yticks(positions)
    ax.set_yticklabels([labels[name] for name in order], fontsize=9.0)
    ax.set_xlim(-70, 32)
    ax.set_ylim(-0.65, 7.65)
    ax.text(0.988, 1.012, "median", transform=ax.transAxes, ha="right",
            va="bottom", fontsize=9.0, color="#555555")
    ax.set_xlabel("map–host effect $\\ell$ (<0 favors MESA-Band5)", fontsize=9.0)
    ax.tick_params(axis="x", labelsize=9.0)
    ax.tick_params(axis="y", length=0)
    nospines(ax)
    save(fig, outdir, "fig_gmaze")

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data_release"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    breadth = args.data_root / "breadth"
    figdata = json.loads((breadth / "figure_inputs/figdata.json").read_text(encoding="utf-8"))
    fig_anytime(figdata, args.out)
    fig_gmaze(figdata, breadth / "runlevel_all.csv.gz", args.out)


if __name__ == "__main__":
    main()
