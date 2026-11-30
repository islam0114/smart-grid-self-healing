"""Automated benchmark and ablation runner for all CSP & Min-Conflicts solvers.

Runs via ``solver_registry`` on isolated ``copy.deepcopy`` faulted grids with
identical ``max_steps=5000`` and ``timeout_sec=5.0``. Exports:
  - ``experiments/outputs/benchmark_raw.csv``
  - ``experiments/outputs/benchmark_summary.csv``
  - ``experiments/outputs/ablation_demo.csv``
  - ``experiments/outputs/run_info.txt``
"""

from __future__ import annotations

import argparse
import copy
import csv
import itertools
import math
import os
import platform
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from data.grid_generator import SUPPORTED_SIZES, generate_grid  # noqa: E402
from engine.csp_model import PowerGridCSP  # noqa: E402
from engine.solver_registry import get_solver, list_available_solvers  # noqa: E402

OUTPUT_DIR = REPO_ROOT / "experiments" / "outputs"
DEMO_PATH = REPO_ROOT / "data" / "demo_grid.json"

MAX_STEPS = 5000
TIMEOUT_SEC = 5.0

DEMO_SOLVABLE_MIN_SWITCHES: dict[str, int] = {
    "none": 0,
    "T1": 3,
    "T2": 3,
    "T3": 3,
    "T4": 3,
    "G1": 0,
    "T1+T3": 7,
    "T1+G1": 3,
    "T2+G1": 4,
    "T3+G1": 5,
    "T4+G1": 5,
}

ABLATION_VARIANTS: list[tuple[str, dict]] = [
    ("p0.05_random", {"p_walk": 0.05, "tie_break": "random"}),
    ("p0_random", {"p_walk": 0.0, "tie_break": "random"}),
    ("p0_random_norestart", {"p_walk": 0.0, "restart_after": 0, "tie_break": "random"}),
    ("p0.05_prefer_initial", {"p_walk": 0.05, "tie_break": "prefer_initial"}),
    ("p0.05_min_overload", {"p_walk": 0.05, "tie_break": "min_overload"}),
]


def _nearest_rank_p95(values: list[float]) -> float | str:
    """Return nearest-rank 95th percentile or empty string if values is empty."""
    if not values:
        return ""
    sorted_vals = sorted(values)
    idx = min(len(sorted_vals) - 1, max(0, math.ceil(0.95 * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 4)


def _median_or_empty(values: list[float]) -> float | str:
    """Return median or empty string when there are no observations."""
    if not values:
        return ""
    return round(float(statistics.median(values)), 4)


def _run_solver_safe(
    base_csp: PowerGridCSP,
    solver_name: str,
    max_steps: int,
    timeout_sec: float,
    extra_kwargs: dict | None = None,
) -> dict:
    """Execute one solver on a fresh deepcopy and enforce post-solution validity."""
    solver_fn = get_solver(solver_name)
    isolated = copy.deepcopy(base_csp)
    kwargs = dict(extra_kwargs or {})

    try:
        res = solver_fn(
            isolated,
            max_steps=max_steps,
            timeout_sec=timeout_sec,
            **kwargs,
        )
        if res.get("solved"):
            conflicts = isolated.total_conflicts(res["assignment"])
            assert conflicts == 0, (
                f"{solver_name} claimed solved=True with {conflicts} conflicts"
            )
        return {
            "solved": bool(res.get("solved", False)),
            "timed_out": bool(res.get("timed_out", False)),
            "error": "",
            "steps": int(res.get("steps", 0)),
            "backtracks": int(res.get("backtracks", 0)),
            "switch_changes": int(res.get("switch_changes", 0)),
            "conflicts_remaining": int(res.get("conflicts_remaining", 0)),
            "solve_time_ms": float(res.get("solve_time_ms", 0.0)),
        }
    except Exception as exc:  # noqa: BLE001 - capture RecursionError / runtime failures cleanly
        return {
            "solved": False,
            "timed_out": False,
            "error": repr(exc),
            "steps": 0,
            "backtracks": 0,
            "switch_changes": 0,
            "conflicts_remaining": len(isolated.get_variables()),
            "solve_time_ms": 0.0,
        }


def _build_demo_instances() -> list[dict]:
    """Enumerate all 17 demo grid scenarios (none, 5 single, 10 double, 1 triple)."""
    sources = ["T1", "T2", "T3", "T4", "G1"]
    scenarios: list[tuple[str, tuple[str, ...]]] = [("none", ())]
    scenarios.extend((s, (s,)) for s in sources)
    scenarios.extend(("+".join(pair), pair) for pair in itertools.combinations(sources, 2))
    scenarios.append(("T1+T2+T3", ("T1", "T2", "T3")))

    instances: list[dict] = []
    for scen_name, faults in scenarios:
        csp = PowerGridCSP(str(DEMO_PATH))
        for sid in faults:
            csp.inject_fault(sid)
        demand = sum(z["load_mw"] for z in csp.zones.values())
        surv_cap = sum(
            s["capacity_mw"] for s in csp.sources.values() if s["status"] != "faulted"
        )
        instances.append({
            "instance_id": f"demo_12_{scen_name}",
            "size": 12,
            "tightness": "demo",
            "grid_seed": 0,
            "scenario": scen_name,
            "scenario_kind": scen_name,
            "faults": "+".join(faults) if faults else "none",
            "demand_capacity_ratio": round(demand / surv_cap, 4) if surv_cap > 0 else 0.0,
            "planted_switches": DEMO_SOLVABLE_MIN_SWITCHES.get(scen_name, ""),
            "csp": csp,
        })
    return instances


def _build_generated_instances(n_grids: int) -> list[dict]:
    """Generate benchmark CSP instances for sizes {15,30,50,80} x {loose,tight}."""
    instances: list[dict] = []
    for tightness in ("loose", "tight"):
        for size in SUPPORTED_SIZES:
            for grid_seed in range(n_grids):
                grid_data = generate_grid(n_zones=size, seed=grid_seed, tightness=tightness)
                meta = grid_data["metadata"]
                for scen in ("single", "double"):
                    faults = meta["benchmark_faults"][scen]
                    csp = PowerGridCSP()
                    csp.load_from_dict(grid_data)
                    for sid in faults:
                        csp.inject_fault(sid)
                    instances.append({
                        "instance_id": f"gen_{size}_{tightness}_s{grid_seed}_{scen}",
                        "size": size,
                        "tightness": tightness,
                        "grid_seed": grid_seed,
                        "scenario": scen,
                        "scenario_kind": scen,
                        "faults": "+".join(faults),
                        "demand_capacity_ratio": meta["demand_capacity_ratio"][scen],
                        "planted_switches": meta["planted_switches"][scen],
                        "csp": csp,
                    })
    return instances


def run_main_benchmark(
    n_grids: int,
    mc_seeds: int,
    det_repeats: int,
) -> tuple[list[dict], list[dict]]:
    """Run all 4 solvers across demo and generated instances."""
    solvers = list_available_solvers()
    expected = {"backtracking", "forward_checking", "smart_csp", "min_conflicts"}
    assert set(solvers) == expected, f"Expected all 4 solvers, got {solvers}"

    instances = _build_demo_instances() + _build_generated_instances(n_grids)
    raw_rows: list[dict] = []

    total_inst = len(instances)
    for idx, inst in enumerate(instances, start=1):
        print(
            f"[Benchmark {idx}/{total_inst}] {inst['instance_id']} "
            f"(ratio={inst['demand_capacity_ratio']})",
            flush=True,
        )
        for solver_name in solvers:
            if solver_name == "min_conflicts":
                n_runs = mc_seeds
                variant = "p0.05_random"
            else:
                n_runs = det_repeats
                variant = "default"

            for run_idx in range(n_runs):
                extra = {"seed": run_idx} if solver_name == "min_conflicts" else {}
                outcome = _run_solver_safe(
                    inst["csp"], solver_name, MAX_STEPS, TIMEOUT_SEC, extra
                )
                raw_rows.append({
                    "instance_id": inst["instance_id"],
                    "size": inst["size"],
                    "tightness": inst["tightness"],
                    "grid_seed": inst["grid_seed"],
                    "scenario": inst["scenario"],
                    "faults": inst["faults"],
                    "demand_capacity_ratio": inst["demand_capacity_ratio"],
                    "planted_switches": inst["planted_switches"],
                    "solver": solver_name,
                    "variant": variant,
                    "run": run_idx,
                    **outcome,
                })

    # Group into benchmark_summary.csv
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in raw_rows:
        key = (
            row["size"],
            row["tightness"],
            row["scenario"],
            row["solver"],
            row["variant"],
        )
        grouped[key].append(row)

    summary_rows: list[dict] = []
    for (size, tightness, scenario_kind, solver, variant), rows in grouped.items():
        succ = [r for r in rows if r["solved"]]
        timeouts = sum(1 for r in rows if r["timed_out"])
        errors = sum(1 for r in rows if r["error"])
        planted_vals = [
            float(r["planted_switches"])
            for r in rows
            if r["planted_switches"] != ""
        ]

        summary_rows.append({
            "size": size,
            "tightness": tightness,
            "scenario_kind": scenario_kind,
            "solver": solver,
            "variant": variant,
            "runs": len(rows),
            "solved": len(succ),
            "success_rate": round(len(succ) / len(rows), 4) if rows else 0.0,
            "timeouts": timeouts,
            "errors": errors,
            "median_planted_switches": _median_or_empty(planted_vals),
            "median_time_ms_successful": _median_or_empty(
                [float(r["solve_time_ms"]) for r in succ]
            ),
            "p95_time_ms_successful": _nearest_rank_p95(
                [float(r["solve_time_ms"]) for r in succ]
            ),
            "median_steps_all": _median_or_empty([float(r["steps"]) for r in rows]),
            "median_steps_successful": _median_or_empty(
                [float(r["steps"]) for r in succ]
            ),
            "median_backtracks_all": _median_or_empty(
                [float(r["backtracks"]) for r in rows]
            ),
            "median_switch_changes_successful": _median_or_empty(
                [float(r["switch_changes"]) for r in succ]
            ),
            "p95_switch_changes_successful": _nearest_rank_p95(
                [float(r["switch_changes"]) for r in succ]
            ),
        })

    return raw_rows, summary_rows


def run_ablation(
    demo_seeds: int,
    gen_grids: int,
    gen_seeds: int,
) -> list[dict]:
    """Run Min-Conflicts ablation on 11 solvable demo scenarios + tight N=30,50."""
    rows: list[dict] = []

    demo_scenarios: list[tuple[str, tuple[str, ...]]] = [
        ("none", ()),
        ("T1", ("T1",)),
        ("T2", ("T2",)),
        ("T3", ("T3",)),
        ("T4", ("T4",)),
        ("G1", ("G1",)),
        ("T1+T3", ("T1", "T3")),
        ("T1+G1", ("T1", "G1")),
        ("T2+G1", ("T2", "G1")),
        ("T3+G1", ("T3", "G1")),
        ("T4+G1", ("T4", "G1")),
    ]

    for scen_name, faults in demo_scenarios:
        csp = PowerGridCSP(str(DEMO_PATH))
        for sid in faults:
            csp.inject_fault(sid)
        print(f"[Ablation demo] {scen_name} ({demo_seeds} seeds x 5 variants)", flush=True)

        for variant_name, kwargs in ABLATION_VARIANTS:
            outcomes = [
                _run_solver_safe(
                    csp,
                    "min_conflicts",
                    MAX_STEPS,
                    TIMEOUT_SEC,
                    {"seed": sd, **kwargs},
                )
                for sd in range(demo_seeds)
            ]
            succ = [r for r in outcomes if r["solved"]]
            timeouts = sum(1 for r in outcomes if r["timed_out"])
            rows.append({
                "scope": "demo",
                "scenario": scen_name,
                "variant": variant_name,
                "runs": len(outcomes),
                "success_rate": round(len(succ) / len(outcomes), 4),
                "median_steps_successful": _median_or_empty(
                    [float(r["steps"]) for r in succ]
                ),
                "median_switch_successful": _median_or_empty(
                    [float(r["switch_changes"]) for r in succ]
                ),
                "timeouts": timeouts,
            })

    # Tight double-fault scaling ablation at sizes 30 and 50
    gen_variants = [
        ("p0.05_random", {"p_walk": 0.05, "tie_break": "random"}),
        ("p0_random", {"p_walk": 0.0, "tie_break": "random"}),
        ("p0.05_min_overload", {"p_walk": 0.05, "tie_break": "min_overload"}),
    ]
    for size in (30, 50):
        print(
            f"[Ablation generated] size={size} tight double ({gen_grids} grids x {gen_seeds} seeds)",
            flush=True,
        )
        grids = []
        for gseed in range(gen_grids):
            data = generate_grid(n_zones=size, seed=gseed, tightness="tight")
            csp = PowerGridCSP()
            csp.load_from_dict(data)
            for sid in data["metadata"]["benchmark_faults"]["double"]:
                csp.inject_fault(sid)
            grids.append(csp)

        for variant_name, kwargs in gen_variants:
            outcomes = []
            for csp in grids:
                for sd in range(gen_seeds):
                    outcomes.append(
                        _run_solver_safe(
                            csp,
                            "min_conflicts",
                            MAX_STEPS,
                            TIMEOUT_SEC,
                            {"seed": sd, **kwargs},
                        )
                    )
            succ = [r for r in outcomes if r["solved"]]
            timeouts = sum(1 for r in outcomes if r["timed_out"])
            rows.append({
                "scope": "generated",
                "scenario": f"size{size}_tight_double",
                "variant": variant_name,
                "runs": len(outcomes),
                "success_rate": round(len(succ) / len(outcomes), 4),
                "median_steps_successful": _median_or_empty(
                    [float(r["steps"]) for r in succ]
                ),
                "median_switch_successful": _median_or_empty(
                    [float(r["switch_changes"]) for r in succ]
                ),
                "timeouts": timeouts,
            })

    return rows


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_run_info(elapsed_sec: float, cli_args: list[str]) -> None:
    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT), text=True
        ).strip()
    except Exception:  # noqa: BLE001
        git_commit = "unknown"

    lines = [
        f"command_line: python {' '.join(cli_args)}",
        f"timestamp_utc: {datetime.now(timezone.utc).isoformat()}",
        f"git_commit: {git_commit}",
        f"python_version: {platform.python_version()}",
        f"platform: {platform.platform()}",
        f"processor: {platform.processor() or 'unknown'}",
        f"cpu_count: {os.cpu_count()}",
        f"max_steps: {MAX_STEPS}",
        f"timeout_sec: {TIMEOUT_SEC}",
        f"total_benchmark_wall_sec: {round(elapsed_sec, 2)}",
    ]
    (OUTPUT_DIR / "run_info.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CSP & Min-Conflicts benchmarks.")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Smoke mode (2 grids/size, 3 MC seeds, 1 det repeat, 10 demo ablation seeds)",
    )
    parser.add_argument(
        "--ablation-only",
        action="store_true",
        help="Run only the Min-Conflicts ablation suite",
    )
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    if not args.ablation_only:
        n_grids = 2 if args.quick else 10
        mc_seeds = 3 if args.quick else 30
        det_repeats = 1 if args.quick else 3
        raw_rows, summary_rows = run_main_benchmark(n_grids, mc_seeds, det_repeats)

        raw_fields = [
            "instance_id",
            "size",
            "tightness",
            "grid_seed",
            "scenario",
            "faults",
            "demand_capacity_ratio",
            "planted_switches",
            "solver",
            "variant",
            "run",
            "solved",
            "timed_out",
            "error",
            "steps",
            "backtracks",
            "switch_changes",
            "conflicts_remaining",
            "solve_time_ms",
        ]
        summary_fields = [
            "size",
            "tightness",
            "scenario_kind",
            "solver",
            "variant",
            "runs",
            "solved",
            "success_rate",
            "timeouts",
            "errors",
            "median_planted_switches",
            "median_time_ms_successful",
            "p95_time_ms_successful",
            "median_steps_all",
            "median_steps_successful",
            "median_backtracks_all",
            "median_switch_changes_successful",
            "p95_switch_changes_successful",
        ]
        _write_csv(OUTPUT_DIR / "benchmark_raw.csv", raw_fields, raw_rows)
        _write_csv(OUTPUT_DIR / "benchmark_summary.csv", summary_fields, summary_rows)

    demo_seeds = 10 if args.quick else 100
    gen_grids = 2 if args.quick else 10
    gen_seeds = 3 if args.quick else 30
    ablation_rows = run_ablation(demo_seeds, gen_grids, gen_seeds)
    ablation_fields = [
        "scope",
        "scenario",
        "variant",
        "runs",
        "success_rate",
        "median_steps_successful",
        "median_switch_successful",
        "timeouts",
    ]
    _write_csv(OUTPUT_DIR / "ablation_demo.csv", ablation_fields, ablation_rows)

    elapsed = time.perf_counter() - t0
    _write_run_info(elapsed, sys.argv)
    print(f"Done in {elapsed:.2f}s. Outputs written to {OUTPUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
