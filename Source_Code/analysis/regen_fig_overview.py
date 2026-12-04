#!/usr/bin/env python3
"""Draw the paper's color-accessible equal-cost plateau example."""
import argparse
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as path_effects
from matplotlib.patches import Circle, Rectangle, FancyArrowPatch

INK = "#222222"
BLUE = "#0072B2"
ORANGE = "#D55E00"
OLD = "#999999"
GRID = "#D8D8D8"
OBST = "#C7C9CC"
MESA_FILL = "#DCEEF8"
STRICT_FILL = "#F2F2F2"

plt.rcParams.update({
    "pdf.fonttype": 42, "ps.fonttype": 42,
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
    "mathtext.fontset": "dejavuserif", "font.size": 10.0,
})

OPEN = ({(x, 2) for x in range(7)} | {(x, 0) for x in range(7)} |
        {(0, 1), (6, 1), (3, 3), (3, 4)})
PATH_TOP = [(0, 1), (0, 2), (1, 2), (2, 2), (3, 2), (4, 2), (5, 2), (6, 2), (6, 1)]
PATH_BOTTOM = [(0, 1), (0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0), (6, 1)]
PATH_A2 = [(3, 4), (3, 3), (3, 2)]


def draw_grid(ax):
    for x in range(7):
        for y in range(5):
            if (x, y) in OPEN:
                ax.add_patch(Rectangle((x, y), 1, 1, facecolor="white", edgecolor=GRID, linewidth=.55))
            else:
                ax.add_patch(Rectangle((x + .04, y + .04), .92, .92, facecolor=OBST, edgecolor="none"))
    ax.set(xlim=(-.2, 7.2), ylim=(-.2, 5.2)); ax.set_aspect("equal"); ax.axis("off")


def draw_path(ax, cells, color, linestyle="-", marker="o", alpha=1.0):
    xs = [x + .5 for x, _ in cells]; ys = [y + .5 for _, y in cells]
    ax.plot(xs, ys, color=color, linewidth=2.0, linestyle=linestyle,
            marker=marker, markersize=3.0, markevery=[0, -1], alpha=alpha,
            solid_capstyle="round", zorder=4)


def endpoints(ax, start, goal, color, index, marker="o"):
    if marker == "s":
        ax.add_patch(Rectangle((start[0] + .36, start[1] + .36), .28, .28,
                               facecolor=color, edgecolor="white", linewidth=.6, zorder=5))
        ax.add_patch(Rectangle((goal[0] + .32, goal[1] + .32), .36, .36,
                               facecolor="white", edgecolor=color, linewidth=1.4, zorder=5))
    else:
        ax.add_patch(Circle((start[0] + .5, start[1] + .5), .16,
                            facecolor=color, edgecolor="white", linewidth=.6, zorder=5))
        ax.add_patch(Circle((goal[0] + .5, goal[1] + .5), .19,
                            facecolor="white", edgecolor=color, linewidth=1.4, zorder=5))
    if marker == "s":
        ax.text(start[0] + .83, start[1] + .5, rf"$s_{index}$", ha="left", va="center", fontsize=10.0)
        goal_label = ax.text(goal[0] + 1.02, goal[1] + .18, rf"$g_{index}$",
                             ha="left", va="center", fontsize=10.0, zorder=7)
        goal_label.set_path_effects([
            path_effects.Stroke(linewidth=2.2, foreground="white"),
            path_effects.Normal(),
        ])
    else:
        ax.text(start[0] + .5, start[1] + .1, rf"$s_{index}$", ha="center", va="top", fontsize=10.0)
        ax.text(goal[0] + .5, goal[1] + .1, rf"$g_{index}$", ha="center", va="top", fontsize=10.0)


def title(ax, tag, label, delay=None):
    ax.text(0, 1.03, rf"({tag}) {label}", transform=ax.transAxes, ha="left", va="bottom", fontsize=10.0)
    if delay is not None:
        ax.text(1, 1.03, rf"delay {delay}", transform=ax.transAxes, ha="right", va="bottom",
                fontsize=10.0, weight="bold")


def save(fig, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    for suffix in ("pdf", "png"):
        kwargs = {"dpi": 600} if suffix == "png" else {}
        fig.savefig(out_dir / f"fig_overview.{suffix}", bbox_inches="tight", pad_inches=.02,
                    facecolor="white", **kwargs)


def build(out_dir: Path):
    fig, axes = plt.subplots(1, 4, figsize=(7.0, 2.32), gridspec_kw={"width_ratios": [1, 1, 1.02, 1]})
    ax = axes[0]; draw_grid(ax); title(ax, "a", "current plan", 3)
    draw_path(ax, PATH_TOP, BLUE, marker="o"); draw_path(ax, PATH_A2, ORANGE, linestyle="-.", marker="s")
    endpoints(ax, (0, 1), (6, 1), BLUE, 1); endpoints(ax, (3, 4), (3, 2), ORANGE, 2, "s")
    ax.text(.98, .93, r"$a_2$: wait $=3$", transform=ax.transAxes, ha="right", fontsize=10.0, color=ORANGE)

    ax = axes[1]; draw_grid(ax); title(ax, "b", r"repair $a_1$: tie", 3)
    draw_path(ax, PATH_TOP, OLD, linestyle="--", alpha=.9)
    draw_path(ax, PATH_BOTTOM, BLUE, marker="o"); draw_path(ax, PATH_A2, ORANGE, linestyle="-.", marker="s")
    endpoints(ax, (0, 1), (6, 1), BLUE, 1); endpoints(ax, (3, 4), (3, 2), ORANGE, 2, "s")
    ax.text(.98, .93, r"$a_2$: wait $=3$", transform=ax.transAxes, ha="right", fontsize=10.0, color=ORANGE)

    ax = axes[2]; ax.set(xlim=(0, 1), ylim=(0, 1)); ax.axis("off"); title(ax, "c", "acceptance choice")
    ax.text(.5, .9, r"equal-cost candidate $Q$", ha="center", va="center", fontsize=10.0, weight="bold")
    ax.add_patch(FancyArrowPatch((.5, .84), (.27, .70), arrowstyle="-|>", mutation_scale=9, color=INK, lw=.9))
    ax.add_patch(FancyArrowPatch((.5, .84), (.73, .70), arrowstyle="-|>", mutation_scale=9, color=BLUE, lw=.9))
    ax.add_patch(Rectangle((.02, .32), .46, .36, facecolor=STRICT_FILL, edgecolor="#666666", linewidth=.9))
    ax.add_patch(Rectangle((.52, .32), .46, .36, facecolor=MESA_FILL, edgecolor=BLUE, linewidth=1.0))
    ax.text(.25, .58, "strict", ha="center", va="center", fontsize=10.0, weight="bold")
    ax.text(.25, .43, r"reject $Q$", ha="center", va="center", fontsize=10.0)
    ax.text(.25, .35, r"$P_{\tau+1}=P_\tau$", ha="center", va="center", fontsize=10.0)
    ax.text(.75, .58, "MESA", ha="center", va="center", fontsize=10.0, weight="bold", color=BLUE)
    ax.text(.75, .43, r"retain $Q$", ha="center", va="center", fontsize=10.0)
    ax.text(.75, .35, r"$P_{\tau+1}=Q$", ha="center", va="center", fontsize=10.0)

    ax = axes[3]; draw_grid(ax); title(ax, "d", r"next repair: $a_2$", 0)
    draw_path(ax, PATH_BOTTOM, BLUE, marker="o"); draw_path(ax, PATH_A2, ORANGE, linestyle="-.", marker="s")
    endpoints(ax, (0, 1), (6, 1), BLUE, 1); endpoints(ax, (3, 4), (3, 2), ORANGE, 2, "s")
    ax.text(.98, .93, r"$a_2$: wait $=0$", transform=ax.transAxes, ha="right", fontsize=10.0, color=ORANGE)

    # Keep the earlier paper's named LNS stages visible.  The blue boxes mark
    # the two post-destroy interfaces changed by MESA; destruction and the
    # best-incumbent return contract remain host controlled.
    stages = [
        ("DESTROY", "host rule; unchanged", STRICT_FILL, "#777777"),
        ("REPAIR", "complete PP + order", MESA_FILL, BLUE),
        ("ACCEPT", "retain tie / band", MESA_FILL, BLUE),
        ("RETURN", "best incumbent", STRICT_FILL, "#777777"),
    ]
    left, width, gap, y, height = .015, .225, .026, .018, .115
    for idx, (name, detail, fill, edge) in enumerate(stages):
        x = left + idx * (width + gap)
        fig.add_artist(Rectangle((x, y), width, height, transform=fig.transFigure,
                                 facecolor=fill, edgecolor=edge, linewidth=.9,
                                 clip_on=False))
        fig.text(x + width / 2, y + .074, name, ha="center", va="center",
                 fontsize=10.0, weight="bold", color=BLUE if idx in {1, 2} else INK)
        fig.text(x + width / 2, y + .029, detail, ha="center", va="center",
                 fontsize=9.8, color=INK)
        if idx < len(stages) - 1:
            fig.add_artist(FancyArrowPatch((x + width + .002, y + height / 2),
                                           (x + width + gap - .002, y + height / 2),
                                           transform=fig.transFigure, arrowstyle="-|>",
                                           mutation_scale=7.5, color="#666666", lw=.75,
                                           clip_on=False))

    fig.subplots_adjust(left=.01, right=.995, top=.86, bottom=.165, wspace=.18)
    # Panel (c) does not use an equal-aspect grid, so Matplotlib otherwise
    # leaves its title and decision block visibly higher than panels (a,b,d).
    # Translate the complete panel until its title line matches panel (a).
    c_pos = axes[2].get_position()
    reference_pos = axes[0].get_position()
    c_shift = reference_pos.y1 - c_pos.y1
    axes[2].set_position([c_pos.x0, c_pos.y0 + c_shift, c_pos.width, c_pos.height])
    save(fig, out_dir); plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(); build(args.out)


if __name__ == "__main__": main()
