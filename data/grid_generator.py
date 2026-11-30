"""Guaranteed-solvable synthetic power grid generator for CSP scalability benchmarks.

Generates Contract (A) distribution networks of sizes N in {15, 30, 50, 80} at
two capacity regimes ("loose": 1.35x peak planted load; "tight": 1.0x peak
planted load rounded up to 0.5 MW) alongside the 12-zone Shoubra demo grid.

Solvability under both healthy and faulted states is guaranteed by construction:
  1. Plant a valid pre-fault assignment A0 across active transformers.
  2. Plant valid recovery assignments A_single and A_double for designated
     single- and double-transformer fault scenarios.
  3. Build shuffled allowed_sources domains containing all planted sources plus
     random tie-switch alternatives so answers cannot be guessed from order.
  4. Add binary ``neq`` constraints only between pairs that differ across A0,
     A_single, and A_double.
  5. Size source capacities from the peak planted MW load across scenarios.
  6. Verify every planted assignment via ``PowerGridCSP.total_conflicts == 0``.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from engine.csp_model import PowerGridCSP  # noqa: E402

SUPPORTED_SIZES = (15, 30, 50, 80)
LOAD_CHOICES = (1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0)
TIGHTNESS_FACTORS = {
    "tight": 1.0,
    "loose": 1.35,
}


def _ceil_half(value: float) -> float:
    """Round ``value`` up to the nearest 0.5 MW increment."""
    return math.ceil(value * 2.0 - 1e-9) / 2.0


def _source_loads(
    assignment: dict[str, str],
    zone_loads: dict[str, float],
    source_ids: list[str],
) -> dict[str, float]:
    loads = {sid: 0.0 for sid in source_ids}
    for zid, sid in assignment.items():
        loads[sid] += zone_loads[zid]
    return loads


def _plant_balanced_initial(
    zone_ids: list[str],
    zone_loads: dict[str, float],
    transformers: list[str],
    rng: random.Random,
) -> dict[str, str]:
    """Assign every zone to a transformer using balanced greedy placement."""
    order = list(zone_ids)
    rng.shuffle(order)
    loads = {sid: 0.0 for sid in transformers}
    assignment: dict[str, str] = {}

    for zid in order:
        ranked = sorted(transformers, key=lambda sid: (loads[sid], rng.random()))
        pool = ranked[: min(2, len(ranked))]
        chosen = rng.choice(pool)
        assignment[zid] = chosen
        loads[chosen] += zone_loads[zid]

    return assignment


def _plant_recovery(
    base_assignment: dict[str, str],
    zone_ids: list[str],
    zone_loads: dict[str, float],
    surviving_sources: list[str],
    faulted: set[str],
    tightness: str,
    rng: random.Random,
) -> dict[str, str]:
    """Construct a valid, balanced recovery assignment for ``faulted`` sources."""
    assignment = dict(base_assignment)

    # In tight mode, also reshuffle a subset of healthy zones so solutions require
    # non-trivial cascading switch changes rather than repairing displaced zones only.
    displaced = [zid for zid in zone_ids if assignment[zid] in faulted]
    healthy = [zid for zid in zone_ids if assignment[zid] not in faulted]
    extra_moves: list[str] = []
    if tightness == "tight":
        extra_moves = [zid for zid in healthy if rng.random() < 0.15]

    to_reassign = displaced + extra_moves
    rng.shuffle(to_reassign)

    # Remove zones being reassigned so loads reflect fixed healthy zones first.
    loads = {sid: 0.0 for sid in surviving_sources}
    reassign_set = set(to_reassign)
    for zid in zone_ids:
        if zid not in reassign_set:
            loads[assignment[zid]] += zone_loads[zid]

    # Place heavier loads first for tight packing without inflating peak load.
    to_reassign.sort(key=lambda zid: (-zone_loads[zid], rng.random()))
    for zid in to_reassign:
        ranked = sorted(surviving_sources, key=lambda sid: (loads[sid], rng.random()))
        pool = ranked[: min(2, len(ranked))]
        chosen = rng.choice(pool)
        assignment[zid] = chosen
        loads[chosen] += zone_loads[zid]

    return assignment


def verify_grid(data: dict) -> None:
    """Validate Contract (A) schema, string IDs, and all planted solutions."""
    sources = data.get("sources", {})
    zones = data.get("zones", {})
    binary = data.get("binary_constraints", [])
    metadata = data.get("metadata", {})

    for sid in sources:
        if not isinstance(sid, str):
            raise ValueError(f"Source ID must be str, got {type(sid).__name__}")
    for zid, zinfo in zones.items():
        if not isinstance(zid, str):
            raise ValueError(f"Zone ID must be str, got {type(zid).__name__}")
        if not isinstance(zinfo["initial_source"], str):
            raise ValueError(f"initial_source for {zid} must be str")
        for s in zinfo["allowed_sources"]:
            if not isinstance(s, str):
                raise ValueError(f"allowed_sources entry for {zid} must be str")
    for c in binary:
        if not isinstance(c["z1"], str) or not isinstance(c["z2"], str):
            raise ValueError("Binary constraint endpoints must be str")

    planted = metadata.get("planted", {})
    fault_sets = metadata.get("benchmark_faults", {})

    a0 = planted.get("none")
    if not isinstance(a0, dict):
        raise ValueError("metadata.planted.none missing")

    csp_healthy = PowerGridCSP()
    csp_healthy.load_from_dict(data)
    for zid, zinfo in csp_healthy.zones.items():
        if a0.get(zid) != zinfo["initial_source"]:
            raise AssertionError(f"Planted A0[{zid}] != initial_source")
    if csp_healthy.total_conflicts(a0) != 0:
        raise AssertionError("Planted A0 fails total_conflicts == 0 on healthy grid")

    for scenario in ("single", "double"):
        faults = fault_sets.get(scenario)
        af = planted.get(scenario)
        if not isinstance(faults, list) or not isinstance(af, dict):
            raise ValueError(f"Missing fault set or planted solution for {scenario!r}")
        csp_faulted = PowerGridCSP()
        csp_faulted.load_from_dict(data)
        for sid in faults:
            csp_faulted.inject_fault(sid)
        conflicts = csp_faulted.total_conflicts(af)
        if conflicts != 0:
            raise AssertionError(
                f"Planted {scenario} solution has {conflicts} conflicts"
            )


def generate_grid(
    n_zones: int,
    seed: int,
    tightness: str = "loose",
) -> dict:
    """Generate a guaranteed-solvable Contract (A) power grid dictionary."""
    if n_zones <= 0:
        raise ValueError(f"n_zones must be positive, got {n_zones}")
    if tightness not in TIGHTNESS_FACTORS:
        raise ValueError(
            f"tightness must be one of {tuple(TIGHTNESS_FACTORS)}, got {tightness!r}"
        )

    rng = random.Random(seed)
    factor = TIGHTNESS_FACTORS[tightness]

    # At least 4 transformers ensures >=3 surviving sources even under double fault.
    n_transformers = max(4, round(n_zones / 5))
    n_generators = 1 if n_zones <= 30 else 2

    transformers = [f"T{i}" for i in range(1, n_transformers + 1)]
    generators = [f"G{i}" for i in range(1, n_generators + 1)]
    all_sources = transformers + generators

    n_critical = max(3, round(0.2 * n_zones))
    n_normal = n_zones - n_critical
    zone_ids = [f"CRIT_{i}" for i in range(1, n_critical + 1)] + [
        f"Z_{i}" for i in range(1, n_normal + 1)
    ]

    zone_loads = {zid: float(rng.choice(LOAD_CHOICES)) for zid in zone_ids}
    mean_load = sum(zone_loads.values()) / len(zone_ids)

    single_fault = [rng.choice(transformers)]
    double_fault = rng.sample(transformers, 2)

    a0 = _plant_balanced_initial(zone_ids, zone_loads, transformers, rng)

    surviving_single = [s for s in all_sources if s not in set(single_fault)]
    surviving_double = [s for s in all_sources if s not in set(double_fault)]

    a_single = _plant_recovery(
        a0, zone_ids, zone_loads, surviving_single, set(single_fault), tightness, rng
    )
    a_double = _plant_recovery(
        a0, zone_ids, zone_loads, surviving_double, set(double_fault), tightness, rng
    )

    # Size source capacities from peak MW load across all planted scenarios.
    loads_0 = _source_loads(a0, zone_loads, all_sources)
    loads_s = _source_loads(a_single, zone_loads, all_sources)
    loads_d = _source_loads(a_double, zone_loads, all_sources)

    capacities: dict[str, float] = {}
    for sid in all_sources:
        peak = max(loads_0[sid], loads_s[sid], loads_d[sid])
        if peak <= 0.0:
            capacities[sid] = _ceil_half(mean_load * 2.0 * factor)
        else:
            capacities[sid] = _ceil_half(peak * factor)

    # Coordinates for SVG rendering
    sources_dict: dict[str, dict] = {}
    t_step = 800 // max(1, n_transformers)
    for idx, sid in enumerate(transformers):
        sources_dict[sid] = {
            "name": f"Substation {sid}",
            "type": "transformer",
            "capacity_mw": capacities[sid],
            "status": "active",
            "x": 100 + idx * t_step,
            "y": 90,
        }
    g_step = 800 // max(1, n_generators + 1)
    for idx, sid in enumerate(generators):
        sources_dict[sid] = {
            "name": f"Backup Gen {sid}",
            "type": "generator",
            "capacity_mw": capacities[sid],
            "status": "standby",
            "x": 100 + (idx + 1) * g_step,
            "y": 190,
        }

    cols = math.ceil(math.sqrt(n_zones))
    zones_dict: dict[str, dict] = {}
    for idx, zid in enumerate(zone_ids):
        mandatory = {a0[zid], a_single[zid], a_double[zid]}
        target_len = max(len(mandatory), rng.randint(2, min(4, len(all_sources))))
        extras = [s for s in all_sources if s not in mandatory]
        rng.shuffle(extras)
        allowed = list(mandatory) + extras[: max(0, target_len - len(mandatory))]
        rng.shuffle(allowed)

        is_crit = zid.startswith("CRIT_")
        row, col = divmod(idx, cols)
        zones_dict[zid] = {
            "name": f"Critical Facility {zid}" if is_crit else f"Distribution Zone {zid}",
            "load_mw": zone_loads[zid],
            "priority": "critical" if is_crit else "normal",
            "initial_source": a0[zid],
            "allowed_sources": allowed,
            "x": 100 + col * 110,
            "y": 300 + row * 100,
        }

    # Build binary 'neq' constraints consistent across A0, A_single, and A_double.
    def _compatible_neq(u: str, v: str) -> bool:
        return (
            u != v
            and a0[u] != a0[v]
            and a_single[u] != a_single[v]
            and a_double[u] != a_double[v]
        )

    target_edges = max(3, n_zones // 2)
    seen_pairs: set[tuple[str, str]] = set()
    binary_constraints: list[dict] = []

    crit_ids = zone_ids[:n_critical]
    norm_ids = zone_ids[n_critical:]

    # Critical N-1 redundancy pairs first
    crit_pairs = [
        (crit_ids[i], crit_ids[j])
        for i in range(len(crit_ids))
        for j in range(i + 1, len(crit_ids))
    ]
    rng.shuffle(crit_pairs)
    for u, v in crit_pairs:
        if len(binary_constraints) >= target_edges:
            break
        pair = (min(u, v), max(u, v))
        if pair not in seen_pairs and _compatible_neq(u, v):
            seen_pairs.add(pair)
            binary_constraints.append({
                "z1": u,
                "z2": v,
                "type": "neq",
                "reason": "N-1 Critical Redundancy",
            })

    # Feeder bus interlock edges among normal / remaining zones
    attempts = 0
    max_attempts = max(200, n_zones * 20)
    pool_for_interlock = norm_ids if len(norm_ids) >= 2 else zone_ids
    while len(binary_constraints) < target_edges and attempts < max_attempts:
        attempts += 1
        u, v = rng.sample(pool_for_interlock, 2)
        pair = (min(u, v), max(u, v))
        if pair not in seen_pairs and _compatible_neq(u, v):
            seen_pairs.add(pair)
            binary_constraints.append({
                "z1": u,
                "z2": v,
                "type": "neq",
                "reason": "Feeder Bus Interlock",
            })

    total_demand = round(sum(zone_loads.values()), 3)
    cap_none = sum(capacities[s] for s in all_sources)
    cap_single = sum(capacities[s] for s in surviving_single)
    cap_double = sum(capacities[s] for s in surviving_double)

    data = {
        "metadata": {
            "grid_name": f"Synthetic Grid {n_zones}Z ({tightness}, seed={seed})",
            "zone_count": n_zones,
            "source_count": len(all_sources),
            "seed": seed,
            "tightness": tightness,
            "benchmark_faults": {
                "single": single_fault,
                "double": double_fault,
            },
            "planted_switches": {
                "single": sum(1 for z in zone_ids if a_single[z] != a0[z]),
                "double": sum(1 for z in zone_ids if a_double[z] != a0[z]),
            },
            "demand_capacity_ratio": {
                "none": round(total_demand / cap_none, 4),
                "single": round(total_demand / cap_single, 4),
                "double": round(total_demand / cap_double, 4),
            },
            "planted": {
                "none": a0,
                "single": a_single,
                "double": a_double,
            },
        },
        "sources": sources_dict,
        "zones": zones_dict,
        "binary_constraints": binary_constraints,
    }

    verify_grid(data)
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a solvable PowerGridCSP JSON.")
    parser.add_argument("--n", type=int, default=15, help="Number of zones (15, 30, 50, 80)")
    parser.add_argument("--seed", type=int, default=0, help="Random seed")
    parser.add_argument(
        "--tightness",
        choices=("loose", "tight"),
        default="loose",
        help="Capacity tightness level",
    )
    parser.add_argument("--out", type=str, default="", help="Optional output JSON path")
    args = parser.parse_args()

    grid = generate_grid(n_zones=args.n, seed=args.seed, tightness=args.tightness)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(grid, indent=2), encoding="utf-8")
        print(f"Wrote verified grid to {out_path}")
    else:
        print(json.dumps(grid["metadata"], indent=2))


if __name__ == "__main__":
    main()
