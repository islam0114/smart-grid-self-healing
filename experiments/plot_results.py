"""Generate 300-DPI publication charts strictly from benchmark CSV outputs.

Reads only:
  - ``experiments/outputs/benchmark_summary.csv``
  - ``experiments/outputs/ablation_demo.csv``

Writes 300-DPI PNG files to ``experiments/outputs/``:
  - ``solve_time.png``
  - ``steps_backtracks.png``
  - ``switch_changes.png``
  - ``success_rate_tight.png``
  - ``ablation_demo.png``
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

OUTPUT_DIR = Path(__file__).resolve().parent / "outputs"
SUMMARY_CSV = OUTPUT_DIR / "benchmark_summary.csv"
ABLATION_CSV = OUTPUT_DIR / "ablation_demo.csv"

SOLVER_ORDER = ["backtracking", "forward_checking", "smart_csp", "min_conflicts"]
SOLVER_LABELS = {
    "backtracking": "Plain Backtracking",
    "forward_checking": "Forward Checking",
    "smart_csp": "Smart CSP (AC-3+MRV+DH+LCV)",
    "min_conflicts": "Min-Conflicts (p=0.05)",
}
SOLVER_COLORS = {
    "backtracking": "#d95f02",
    "forward_checking": "#7570b3",
    "smart_csp": "#1b9e77",
    "min_conflicts": "#e7298a",
}
SOLVER_MARKERS = {
    "backtracking": "o",
    "forward_checking": "s",
    "smart_csp": "^",
    "min_conflicts": "D",
}
SIZES = [15, 30, 50, 80]


def _load_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _to_float(val: str) -> float | None:
    if val is None or val == "":
        return None
    return float(val)


def _index_summary(rows: list[dict]) -> dict[tuple[int, str, str, str], dict]:
    index: dict[tuple[int, str, str, str], dict] = {}
    for row in rows:
        key = (
            int(row["size"]),
            row["tightness"],
            row["scenario_kind"],
            row["solver"],
        )
        index[key] = row
    return index


def plot_solve_time(idx: dict[tuple[int, str, str, str], dict]) -> None:
    """Plot median solve time (ms) on successful runs only vs grid size (log y)."""
    fig, axes = plt.subplots(2, 2, figsize=(12.5, 8.8), sharex=True, sharey=True)
    panels = [
        ("loose", "single", "Loose Capacity — Single Fault"),
        ("loose", "double", "Loose Capacity — Double Fault"),
        ("tight", "single", "Tight Capacity — Single Fault"),
        ("tight", "double", "Tight Capacity — Double Fault"),
    ]
    # Per-solver vertical offsets (points) to keep adjacent <100% rate labels legible
    solver_y_offset = {
        "backtracking": -11,
        "forward_checking": -11,
        "smart_csp": -12,
        "min_conflicts": 7,
    }

    for ax, (tight, scen, title) in zip(axes.flat, panels):
        for s_idx, solver in enumerate(SOLVER_ORDER):
            xs: list[int] = []
            ys: list[float] = []
            rates: list[float] = []
            missing_sizes: list[int] = []

            for sz in SIZES:
                row = idx.get((sz, tight, scen, solver))
                if not row:
                    continue
                rate = float(row["success_rate"]) * 100.0
                med = _to_float(row["median_time_ms_successful"])
                if med is not None and med > 0:
                    xs.append(sz)
                    ys.append(med)
                    rates.append(rate)
                else:
                    missing_sizes.append(sz)

            if xs:
                ax.plot(
                    xs,
                    ys,
                    marker=SOLVER_MARKERS[solver],
                    color=SOLVER_COLORS[solver],
                    linewidth=2.0,
                    markersize=6.5,
                    label=SOLVER_LABELS[solver],
                )
                for x_val, y_val, r_val in zip(xs, ys, rates):
                    if r_val < 99.95:
                        dy = 8 if (solver == "forward_checking" and tight == "loose") else solver_y_offset[solver]
                        dx = -10 if solver == "forward_checking" and x_val == 50 else (
                            10 if solver == "min_conflicts" and x_val in (30, 50) else 0
                        )
                        ax.annotate(
                            f"{r_val:.0f}%",
                            (x_val, y_val),
                            textcoords="offset points",
                            xytext=(dx, dy),
                            ha="center",
                            fontsize=7.5,
                            color=SOLVER_COLORS[solver],
                            fontweight="bold",
                        )

            for m_sz in missing_sizes:
                y_pos = 0.048 * (1.55 ** s_idx)
                ax.annotate(
                    f"{SOLVER_LABELS[solver].split()[0]}: 0%",
                    (m_sz, y_pos),
                    ha="right" if m_sz == 80 else "center",
                    fontsize=7.2,
                    color=SOLVER_COLORS[solver],
                    fontweight="bold",
                )

        ax.set_yscale("log")
        ax.set_ylim(0.035, 950)
        ax.set_xticks(SIZES)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.grid(True, which="both", linestyle="--", alpha=0.35)

    axes[1, 0].set_xlabel("Grid Size (Number of Zones)", fontsize=10.5)
    axes[1, 1].set_xlabel("Grid Size (Number of Zones)", fontsize=10.5)
    axes[0, 0].set_ylabel("Median Solve Time (ms, log scale)", fontsize=10.5)
    axes[1, 0].set_ylabel("Median Solve Time (ms, log scale)", fontsize=10.5)

    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.94),
        ncol=2,
        frameon=True,
        fontsize=9.5,
    )
    fig.suptitle(
        "Solve Time Scaling — Successful Runs Only (Annotated with Success Rate < 100%)",
        fontsize=13,
        fontweight="bold",
        y=0.985,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.87])
    fig.savefig(OUTPUT_DIR / "solve_time.png", dpi=300)
    plt.close(fig)


def plot_steps_and_backtracks(idx: dict[tuple[int, str, str, str], dict]) -> None:
    """Plot median steps (log y) and median backtracks across all runs."""
    fig, axes = plt.subplots(2, 2, figsize=(12.5, 8.8), sharex=True)
    configs = [
        ("loose", "Loose Capacity (Double Fault)"),
        ("tight", "Tight Capacity (Double Fault)"),
    ]

    for col_idx, (tight, col_title) in enumerate(configs):
        ax_steps = axes[0, col_idx]
        ax_bt = axes[1, col_idx]

        for solver in SOLVER_ORDER:
            xs: list[int] = []
            steps_vals: list[float] = []
            bt_vals: list[float] = []
            for sz in SIZES:
                row = idx.get((sz, tight, "double", solver))
                if not row:
                    continue
                st_val = _to_float(row["median_steps_all"])
                bt_val = _to_float(row["median_backtracks_all"])
                if st_val is not None and bt_val is not None:
                    xs.append(sz)
                    steps_vals.append(max(st_val, 0.5))
                    bt_vals.append(bt_val)

            if xs:
                ax_steps.plot(
                    xs,
                    steps_vals,
                    marker=SOLVER_MARKERS[solver],
                    color=SOLVER_COLORS[solver],
                    linewidth=2.0,
                    label=SOLVER_LABELS[solver],
                )
                ax_bt.plot(
                    xs,
                    bt_vals,
                    marker=SOLVER_MARKERS[solver],
                    color=SOLVER_COLORS[solver],
                    linewidth=2.0,
                    label=SOLVER_LABELS[solver],
                )

        ax_steps.set_yscale("log")
        ax_steps.set_title(f"Panel A{col_idx + 1}: Median Steps — {col_title}", fontsize=10.5, fontweight="bold")
        ax_steps.grid(True, which="both", linestyle="--", alpha=0.35)

        ax_bt.set_yscale("symlog", linthresh=1.0)
        ax_bt.set_ylim(-0.25, None)
        ax_bt.set_title(f"Panel B{col_idx + 1}: Median Backtracks — {col_title}", fontsize=10.5, fontweight="bold")
        ax_bt.set_xticks(SIZES)
        ax_bt.set_xlabel("Grid Size (Number of Zones)", fontsize=10)
        ax_bt.grid(True, which="both", linestyle="--", alpha=0.35)

    axes[0, 0].set_ylabel("Median Steps (All Runs, log)", fontsize=10.5)
    axes[1, 0].set_ylabel("Median Backtracks (All Runs, symlog)", fontsize=10.5)

    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.935),
        ncol=2,
        frameon=True,
        fontsize=9.5,
    )
    fig.suptitle(
        "Search Effort: Steps & Backtracks Across All Runs (Double-Fault Scenarios)",
        fontsize=13,
        fontweight="bold",
        y=0.985,
    )
    fig.text(
        0.5,
        0.012,
        "Note: 'Steps' differs by paradigm — systematic solvers count variable-value assignments tried (capped at 5000); "
        "Min-Conflicts counts initial repair moves + local-search iterations (backtracks = 0).",
        ha="center",
        fontsize=9.0,
        style="italic",
        bbox={"boxstyle": "round,pad=0.3", "facecolor": "#f5f5f5", "edgecolor": "#cccccc"},
    )
    fig.tight_layout(rect=[0.0, 0.045, 1.0, 0.87])
    fig.savefig(OUTPUT_DIR / "steps_backtracks.png", dpi=300)
    plt.close(fig)


def plot_switch_changes(idx: dict[tuple[int, str, str, str], dict]) -> None:
    """Plot median switch changes on successful runs vs planted reference."""
    fig, axes = plt.subplots(2, 2, figsize=(12, 8.5), sharex=True, sharey=True)
    panels = [
        ("loose", "single", "Loose Capacity — Single Fault"),
        ("loose", "double", "Loose Capacity — Double Fault"),
        ("tight", "single", "Tight Capacity — Single Fault"),
        ("tight", "double", "Tight Capacity — Double Fault"),
    ]

    for ax, (tight, scen, title) in zip(axes.flat, panels):
        # Planted reference from smart_csp or min_conflicts rows
        ref_xs: list[int] = []
        ref_ys: list[float] = []
        for sz in SIZES:
            row = idx.get((sz, tight, scen, "min_conflicts"))
            if row:
                planted = _to_float(row["median_planted_switches"])
                if planted is not None:
                    ref_xs.append(sz)
                    ref_ys.append(planted)
        if ref_xs:
            ax.plot(
                ref_xs,
                ref_ys,
                linestyle="--",
                color="#333333",
                linewidth=1.8,
                label="Planted Solution Reference",
            )

        for solver in SOLVER_ORDER:
            xs: list[int] = []
            ys: list[float] = []
            rates: list[float] = []
            for sz in SIZES:
                row = idx.get((sz, tight, scen, solver))
                if not row:
                    continue
                sw = _to_float(row["median_switch_changes_successful"])
                if sw is not None:
                    xs.append(sz)
                    ys.append(sw)
                    rates.append(float(row["success_rate"]) * 100.0)
            if xs:
                ax.plot(
                    xs,
                    ys,
                    marker=SOLVER_MARKERS[solver],
                    color=SOLVER_COLORS[solver],
                    linewidth=2.0,
                    label=SOLVER_LABELS[solver],
                )
                for x_val, y_val, r_val in zip(xs, ys, rates):
                    if r_val < 99.95:
                        offsets = {
                            "backtracking": (10, 7) if x_val == 80 else (0, 7),
                            "forward_checking": (-14, 7),
                            "smart_csp": (14, -12),
                            "min_conflicts": (-12, -12) if x_val in (30, 50) else (0, -12),
                        }
                        ax.annotate(
                            f"{r_val:.0f}%",
                            (x_val, y_val),
                            textcoords="offset points",
                            xytext=offsets[solver],
                            ha="center",
                            fontsize=7.5,
                            color=SOLVER_COLORS[solver],
                            fontweight="bold",
                        )

        ax.set_xticks(SIZES)
        ax.set_ylim(0, 58)
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.grid(True, linestyle="--", alpha=0.35)

    axes[1, 0].set_xlabel("Grid Size (Number of Zones)", fontsize=10.5)
    axes[1, 1].set_xlabel("Grid Size (Number of Zones)", fontsize=10.5)
    axes[0, 0].set_ylabel("Median Switch Changes (Successful Runs)", fontsize=10.5)
    axes[1, 0].set_ylabel("Median Switch Changes (Successful Runs)", fontsize=10.5)

    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.94),
        ncol=3,
        frameon=True,
        fontsize=9.0,
    )
    fig.suptitle(
        "Switch Modifications — Successful Runs Only vs. Planted Reference",
        fontsize=13,
        fontweight="bold",
        y=0.985,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.87])
    fig.savefig(OUTPUT_DIR / "switch_changes.png", dpi=300)
    plt.close(fig)


def plot_success_rate_tight(idx: dict[tuple[int, str, str, str], dict]) -> None:
    """Plot grouped bars of success rate (%) under tight capacity."""
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.4), sharey=True)
    x_pos = np.arange(len(SIZES))
    bar_width = 0.19

    for ax, (scen, title) in zip(
        axes, [("single", "Tight Capacity — Single Fault"), ("double", "Tight Capacity — Double Fault")]
    ):
        for i, solver in enumerate(SOLVER_ORDER):
            rates = [
                float(idx[(sz, "tight", scen, solver)]["success_rate"]) * 100.0
                if (sz, "tight", scen, solver) in idx
                else 0.0
                for sz in SIZES
            ]
            offset = (i - 1.5) * bar_width
            bars = ax.bar(
                x_pos + offset,
                rates,
                width=bar_width,
                color=SOLVER_COLORS[solver],
                label=SOLVER_LABELS[solver],
                edgecolor="#222222",
                linewidth=0.5,
            )
            for bar, val in zip(bars, rates):
                ax.text(
                    bar.get_x() + bar.get_width() / 2.0,
                    val + 2.0,
                    f"{val:.0f}%",
                    ha="center",
                    va="bottom",
                    fontsize=7.8,
                    rotation=90,
                )

        ax.set_xticks(x_pos)
        ax.set_xticklabels([f"{sz} zones" for sz in SIZES])
        ax.set_ylim(0, 122)
        ax.set_title(title, fontsize=11.5, fontweight="bold")
        ax.set_xlabel("Grid Size", fontsize=10.5)
        ax.grid(True, axis="y", linestyle="--", alpha=0.35)

    axes[0].set_ylabel("Success Rate (%)", fontsize=10.5)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.92),
        ncol=2,
        frameon=True,
        fontsize=9.5,
    )
    fig.suptitle(
        "Solver Success Rate Under Tight Capacity Constraints",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.82])
    fig.savefig(OUTPUT_DIR / "success_rate_tight.png", dpi=300)
    plt.close(fig)


def plot_ablation(ablation_rows: list[dict]) -> None:
    """Plot Min-Conflicts variant ablation on demo (100 seeds) and generated tight grids."""
    demo_rows = [r for r in ablation_rows if r["scope"] == "demo"]
    gen_rows = [r for r in ablation_rows if r["scope"] == "generated"]

    demo_scenarios = []
    for r in demo_rows:
        if r["scenario"] not in demo_scenarios:
            demo_scenarios.append(r["scenario"])

    demo_variants = [
        "p0.05_random",
        "p0_random",
        "p0_random_norestart",
        "p0.05_prefer_initial",
        "p0.05_min_overload",
    ]
    var_labels = {
        "p0.05_random": "Default\n(p=0.05, random)",
        "p0_random": "No Walk\n(p=0, restart)",
        "p0_random_norestart": "Pure Greedy\n(p=0, no restart)",
        "p0.05_prefer_initial": "Tie-Break:\nprefer_initial",
        "p0.05_min_overload": "Tie-Break:\nmin_overload",
    }

    lookup = {(r["scope"], r["scenario"], r["variant"]): r for r in ablation_rows}

    matrix = np.zeros((len(demo_scenarios), len(demo_variants)))
    for i, sc in enumerate(demo_scenarios):
        for j, var in enumerate(demo_variants):
            row = lookup.get(("demo", sc, var))
            matrix[i, j] = float(row["success_rate"]) * 100.0 if row else 0.0

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13.5, 6.2), gridspec_kw={"width_ratios": [1.55, 1.0]}
    )

    im = ax1.imshow(matrix, cmap="RdYlGn", vmin=0, vmax=100, aspect="auto")
    ax1.set_xticks(np.arange(len(demo_variants)))
    ax1.set_xticklabels([var_labels[v] for v in demo_variants], fontsize=8.5)
    ax1.set_yticks(np.arange(len(demo_scenarios)))
    ax1.set_yticklabels(demo_scenarios, fontsize=9.5)
    ax1.set_title("Panel A: Demo Grid (11 Solvable Scenarios, 100 Seeds)", fontsize=11, fontweight="bold")

    for i in range(len(demo_scenarios)):
        for j in range(len(demo_variants)):
            val = matrix[i, j]
            txt_color = "white" if val < 35 else "black"
            ax1.text(
                j,
                i,
                f"{val:.0f}%",
                ha="center",
                va="center",
                color=txt_color,
                fontsize=8.5,
                fontweight="bold",
            )

    gen_scenarios = ["size30_tight_double", "size50_tight_double"]
    gen_variants = ["p0.05_random", "p0_random", "p0.05_min_overload"]
    gen_colors = {
        "p0.05_random": "#e7298a",
        "p0_random": "#386cb0",
        "p0.05_min_overload": "#66a61e",
    }
    x_pos = np.arange(len(gen_scenarios))
    width = 0.24
    for idx_v, var in enumerate(gen_variants):
        vals = [
            float(lookup[("generated", sc, var)]["success_rate"]) * 100.0
            if ("generated", sc, var) in lookup
            else 0.0
            for sc in gen_scenarios
        ]
        bars = ax2.bar(
            x_pos + (idx_v - 1) * width,
            vals,
            width=width,
            color=gen_colors[var],
            label=var_labels[var].replace("\n", " "),
            edgecolor="#222222",
            linewidth=0.5,
        )
        for bar, val in zip(bars, vals):
            ax2.text(
                bar.get_x() + bar.get_width() / 2.0,
                val + 1.5,
                f"{val:.1f}%",
                ha="center",
                va="bottom",
                fontsize=8.2,
                fontweight="bold",
            )

    ax2.set_xticks(x_pos)
    ax2.set_xticklabels(["30 Zones\nTight Double", "50 Zones\nTight Double"], fontsize=9.5)
    ax2.set_ylim(0, 118)
    ax2.set_ylabel("Success Rate (%)", fontsize=10)
    ax2.set_title("Panel B: Generated Tight Double Faults", fontsize=11, fontweight="bold")
    ax2.grid(True, axis="y", linestyle="--", alpha=0.35)
    ax2.legend(loc="upper right", fontsize=8.2, frameon=True)

    fig.suptitle(
        "Min-Conflicts Ablation: Random Walk, Restarts, and Tie-Break Extensions",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.93])
    fig.savefig(OUTPUT_DIR / "ablation_demo.png", dpi=300)
    plt.close(fig)


def main() -> None:
    if not SUMMARY_CSV.exists() or not ABLATION_CSV.exists():
        raise FileNotFoundError(
            "Expected benchmark_summary.csv and ablation_demo.csv in experiments/outputs/"
        )

    summary_rows = _load_csv(SUMMARY_CSV)
    ablation_rows = _load_csv(ABLATION_CSV)
    idx = _index_summary(summary_rows)

    plot_solve_time(idx)
    plot_steps_and_backtracks(idx)
    plot_switch_changes(idx)
    plot_success_rate_tight(idx)
    plot_ablation(ablation_rows)
    print(f"Generated 5 300-DPI PNG plots in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
