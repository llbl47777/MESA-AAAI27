#!/usr/bin/env python3
"""Regenerate the breadth-study headline figure for a chosen MESA arm.

Left panel : median delay vs N on the 5-map protocol spine, MAPF-LNS2 host,
             original host (dashed) vs MESA (solid). Shaded band = original median
             projected through the per-cell paired-effect 95% BCa CI:
             band = stock_median * (1 - bt_ci/100), with bt_ci taken verbatim
             from the released per-cell aggregate (A_allarms.json). No new
             bootstrap is run by this script.
Right panel: per-cell true-percent reductions bt_hl for the chosen arm across
             the 57 official cells of each host (dots + violin), orange bar =
             host median. Values verbatim from A_allarms.json.

Arm selection (--arm): rr5_v5 = MESA-Band5, full = MESA-Auto.

Usage:
  python3 regen_fig_headline.py runlevel_all.csv.gz A_allarms.json \
      --arm rr5_v5 --outdir ../figs
"""
import argparse
import csv
import gzip
import json
import math
import os
from collections import defaultdict

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe

plt.rcParams.update({
    "pdf.fonttype": 42, "ps.fonttype": 42,
    "font.family": "serif", "font.serif": ["DejaVu Serif"], "mathtext.fontset": "dejavuserif",
    "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "axes.linewidth": 0.6, "legend.frameon": False,
    "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "xtick.major.size": 2.5, "ytick.major.size": 2.5, "lines.solid_capstyle": "round",
})
# Okabe-Ito
C = {"blue": "#0072B2", "orange": "#E69F00", "green": "#009E73", "verm": "#D55E00",
     "sky": "#56B4E9", "purple": "#CC79A7", "grey": "#8a8a8a"}
HALO = [pe.withStroke(linewidth=1.8, foreground="white")]

SPINE = ["ost003d", "den520d", "Paris_1_256", "warehouse-20-40-10-2-2", "random-32-32-20"]
SHORT = {"random-32-32-20": "random-32", "warehouse-20-40-10-2-2": "warehouse",
         "Paris_1_256": "Paris", "den520d": "den520d", "ost003d": "ost003d"}
COL = {"random-32-32-20": C["blue"], "warehouse-20-40-10-2-2": C["verm"],
       "Paris_1_256": C["green"], "den520d": C["orange"], "ost003d": C["purple"]}
HOSTS = ["lns2", "balance", "address", "tackle", "tackle_alns"]
HLAB = ["LNS2", "BALANCE", "ADDRESS", "TACKLE", "ALNS rep."]
ARMNAME = {"rr5_v5": "MESA-Band5", "full": "MESA-Auto"}


def nospines(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def repel(ys, gap):
    order = np.argsort(ys)
    out = np.array(ys, float)
    for k in range(1, len(order)):
        i, j = order[k - 1], order[k]
        if out[j] - out[i] < gap:
            out[j] = out[i] + gap
    return out


def build_left(runlevel_path, allarms, arm):
    """map -> [{N, stock, mesa, mesa_lo, mesa_hi}] on the lns2 host."""
    D = defaultdict(dict)   # (map,N) -> arm -> [delays]
    with gzip.open(runlevel_path, "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if (r["batch"] == "A" and r["host"] == "lns2" and r["status"] == "ok"
                    and r["delay"] and r["map"] in SPINE and r["arm"] in ("stock", arm)):
                D[(r["map"], int(r["N"]))].setdefault(r["arm"], []).append(float(r["delay"]))
    out = {}
    for mp in SPINE:
        rows = []
        for (m, N) in sorted(k for k in D if k[0] == mp):
            stock_med = float(np.median(D[(m, N)]["stock"]))
            mesa_med = float(np.median(D[(m, N)][arm]))
            a = allarms["lns2"][f"{m}.N{N}"]["arms"][arm]
            bt_lo, bt_hi = a["bt_ci"]          # bt scale: hi = larger reduction
            rows.append({"N": N, "stock": stock_med, "mesa": mesa_med,
                         "mesa_lo": stock_med * (1.0 - bt_hi / 100.0),
                         "mesa_hi": stock_med * (1.0 - bt_lo / 100.0)})
        out[mp] = rows
    return out


def build_right(allarms, arm):
    """host -> list of per-cell bt_hl (57 official cells)."""
    out = {}
    for h in HOSTS:
        vals = [c["arms"][arm]["bt_hl"] for c in allarms[h].values()
                if c["arms"].get(arm, {}).get("bt_hl") is not None]
        out[h] = sorted(vals, reverse=True)
    return out


def draw(H, R, armlabel, outdirs):
    fig, (axL, axR) = plt.subplots(1, 2, figsize=(6.9, 2.2),
                                   gridspec_kw={"width_ratios": [1.18, 1.0]},
                                   constrained_layout=True)
    ends = []
    for mp in SPINE:
        c = COL[mp]
        r = H[mp]
        N = [x["N"] for x in r]
        stock = [x["stock"] for x in r]
        mesa = [x["mesa"] for x in r]
        lo = [x["mesa_lo"] for x in r]
        hi = [x["mesa_hi"] for x in r]
        axL.fill_between(N, lo, hi, color=c, alpha=0.13, lw=0, zorder=1)
        axL.plot(N, stock, ls=(0, (4, 2)), color=c, lw=1.0, marker="o", ms=2.6,
                 mfc="white", mew=0.9, zorder=2)
        axL.plot(N, mesa, ls="-", color=c, lw=1.8, marker="o", ms=3.0, zorder=3)
        ends.append((N[-1], mesa[-1], SHORT[mp], c))
    axL.set_xscale("log")
    axL.set_yscale("log")
    logy = repel([np.log10(y) for _, y, _, _ in ends], gap=0.085)
    for (xN, _, lab, c), ly in zip(ends, logy):
        axL.text(xN * 1.07, 10 ** ly, lab, color=c, fontsize=7, va="center",
                 ha="left", fontweight="bold", path_effects=HALO)
    axL.set_xlim(105, 1275)
    axL.set_xlabel("agents $N$")
    axL.set_ylabel("median delay")
    axL.set_xticks([120, 200, 400, 700, 1000])
    axL.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
    axL.set_xticklabels(["120", "200", "400", "700", "1000"], fontsize=7)
    axL.grid(axis="y", alpha=0.25, lw=0.5)
    from matplotlib.lines import Line2D
    axL.legend([Line2D([0], [0], color="k", lw=1.6, ls="-"),
                Line2D([0], [0], color="k", lw=1.0, ls=(0, (4, 2)))],
               [armlabel, "original"], loc="lower right", frameon=False,
               handlelength=1.6, fontsize=7, borderpad=0.2)
    nospines(axL)

    data = [np.array(R[h]) for h in HOSTS]
    pos = np.arange(len(HOSTS))
    parts = axR.violinplot(data, positions=pos, showextrema=False, widths=0.82)
    for pc in parts["bodies"]:
        pc.set_facecolor(C["sky"])
        pc.set_edgecolor("#5a5a5a")
        pc.set_alpha(0.35)
        pc.set_linewidth(0.5)
    rng = np.random.default_rng(0)
    for i, d in enumerate(data):
        axR.scatter(pos[i] + rng.uniform(-0.12, 0.12, len(d)), d, s=2,
                    color=C["blue"], alpha=0.5, lw=0, zorder=3)
        m = np.median(d)
        axR.plot([pos[i] - 0.30, pos[i] + 0.30], [m, m], color=C["orange"], lw=1.5, zorder=4)
        axR.text(pos[i], -7.6, f"{m:.1f}", ha="center", fontsize=7, color=C["orange"])
    axR.axhline(0, color="#777", lw=0.8, ls=(0, (3, 3)))
    axR.set_xticks(pos)
    axR.set_xticklabels(HLAB, rotation=16, fontsize=8)
    axR.set_ylabel("per-setting delay reduction (%)")
    axR.set_ylim(-9, 66)
    axR.grid(axis="y", alpha=0.25, lw=0.5)
    nospines(axR)

    for od in outdirs:
        os.makedirs(od, exist_ok=True)
        fig.savefig(os.path.join(od, "fig_headline.pdf"), bbox_inches="tight", pad_inches=0.02)
        fig.savefig(os.path.join(od, "fig_headline.png"), bbox_inches="tight",
                    pad_inches=0.02, dpi=300)
        print("wrote fig_headline.{pdf,png} ->", od)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runlevel", nargs="?", default="runlevel_all.csv.gz")
    ap.add_argument("allarms", nargs="?", default="A_allarms.json")
    ap.add_argument("--arm", choices=["rr5_v5", "full"], default="rr5_v5")
    ap.add_argument("--outdir", action="append", default=None,
                    help="output dir(s); repeatable (default: ../figs)")
    args = ap.parse_args()
    outdirs = args.outdir or [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "figs")]
    allarms = json.load(open(args.allarms, encoding="utf-8"))

    H = build_left(args.runlevel, allarms, args.arm)
    R = build_right(allarms, args.arm)
    # audit dump: the exact numbers behind the figure
    for mp in SPINE:
        for x in H[mp]:
            print(f"  {mp:24s} N{x['N']:<5d} original {x['stock']:9.1f}  MESA {x['mesa']:9.1f}  "
                  f"band [{x['mesa_lo']:9.1f},{x['mesa_hi']:9.1f}]")
    for h in HOSTS:
        v = np.array(R[h])
        print(f"  right {h:12s} n={len(v)} median {np.median(v):5.2f}%  "
              f"min {v.min():6.2f}%  max {v.max():5.2f}%")
    draw(H, R, ARMNAME[args.arm], outdirs)


if __name__ == "__main__":
    main()




