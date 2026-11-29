"""Informed CSP solver using AC-3, MRV, Degree Heuristic, and LCV.

All algorithms are implemented from scratch using only the Python standard
library so the code is transparent for academic defense and appendix listing.
"""

from __future__ import annotations

import copy
import time
from collections import deque

from engine.csp_model import PowerGridCSP


def ac3_preprocess(csp: PowerGridCSP, domains: dict[str, list[str]]) -> bool:
    """Enforce arc consistency (AC-3) over all binary 'neq' constraints.

    Also prunes any source whose total capacity cannot even support the single
    zone's demand. Returns False immediately if any domain becomes empty.
    """
    # Unary capacity sanity check
    for zid in list(domains.keys()):
        zone_load = csp.zones[zid]["load_mw"]
        domains[zid] = [
            sid
            for sid in domains[zid]
            if csp.sources[sid]["capacity_mw"] + 1e-9 >= zone_load
        ]
        if not domains[zid]:
            return False

    queue: deque[tuple[str, str]] = deque()
    for xi in domains:
        for xj in csp.get_neighbors(xi):
            queue.append((xi, xj))

    while queue:
        xi, xj = queue.popleft()
        if _revise(domains, xi, xj):
            if not domains[xi]:
                return False
            for xk in csp.get_neighbors(xi):
                if xk != xj:
                    queue.append((xk, xi))

    return True


def _revise(domains: dict[str, list[str]], xi: str, xj: str) -> bool:
    """Remove values from domains[xi] that have no support in domains[xj] under !=."""
    revised = False
    domain_xj = domains[xj]
    new_domain_xi: list[str] = []

    for x in domains[xi]:
        # x is supported iff there exists y in domain_xj with y != x
        if any(y != x for y in domain_xj):
            new_domain_xi.append(x)
        else:
            revised = True

    if revised:
        domains[xi] = new_domain_xi
    return revised


def _select_unassigned_variable(
    csp: PowerGridCSP,
    assignment: dict[str, str],
    domains: dict[str, list[str]],
) -> str:
    """Select the next unassigned variable using MRV, then Degree Heuristic."""
    unassigned = [zid for zid in csp.get_variables() if zid not in assignment]

    def mrv_dh_key(zid: str) -> tuple[int, int, float, str]:
        remaining_values = len(domains[zid])
        unassigned_degree = sum(
            1 for nbr in csp.get_neighbors(zid) if nbr not in assignment
        )
        zone_load = csp.zones[zid]["load_mw"]
        return (remaining_values, -unassigned_degree, -zone_load, zid)

    return min(unassigned, key=mrv_dh_key)


def _order_domain_values(
    csp: PowerGridCSP,
    zone_id: str,
    assignment: dict[str, str],
    domains: dict[str, list[str]],
) -> list[str]:
    """Order consistent candidate sources using Least Constraining Value (LCV).

    Prefers sources that:
      1. Eliminate the fewest values from unassigned neighbors' domains.
      2. Leave higher remaining MW capacity after assigning zone_id.
      3. Keep the zone's initial_source on ties (minimizing switch changes).
    """
    zone_load = csp.zones[zone_id]["load_mw"]
    initial_src = csp.zones[zone_id]["initial_source"]
    unassigned_neighbors = [
        nbr for nbr in csp.get_neighbors(zone_id) if nbr not in assignment
    ]

    consistent_values = [
        sid
        for sid in domains[zone_id]
        if csp.is_consistent(zone_id, sid, assignment)
    ]

    def lcv_key(sid: str) -> tuple[int, float, int, str]:
        eliminated = sum(
            1 for nbr in unassigned_neighbors if sid in domains[nbr]
        )
        remaining_after = csp.get_remaining_capacity(sid, assignment) - zone_load
        not_initial = 0 if sid == initial_src else 1
        return (eliminated, not_initial, -round(remaining_after, 6), sid)

    return sorted(consistent_values, key=lcv_key)


def _prune_domains(
    csp: PowerGridCSP,
    zone_id: str,
    source_id: str,
    assignment: dict[str, str],
    domains: dict[str, list[str]],
) -> dict[str, list[str]] | None:
    """Prune domains of unassigned variables after assigning zone_id = source_id.

    Enforces binary 'neq' pruning on neighbors and global capacity pruning
    across all unassigned zones. Returns None if any domain wipes out.
    """
    new_domains = {z: list(vals) for z, vals in domains.items()}
    new_domains[zone_id] = [source_id]

    # Binary 'neq' forward pruning
    for nbr in csp.get_neighbors(zone_id):
        if nbr not in assignment and source_id in new_domains[nbr]:
            new_domains[nbr].remove(source_id)
            if not new_domains[nbr]:
                return None

    # Capacity forward pruning on remaining unassigned zones
    remaining_cap = {
        sid: csp.get_remaining_capacity(sid, assignment)
        for sid in csp.sources
        if csp.sources[sid]["status"] != "faulted"
    }

    for other_z in csp.get_variables():
        if other_z in assignment:
            continue
        needed = csp.zones[other_z]["load_mw"]
        filtered = [
            sid
            for sid in new_domains[other_z]
            if remaining_cap.get(sid, -1.0) + 1e-9 >= needed
        ]
        if not filtered:
            return None
        new_domains[other_z] = filtered

    return new_domains


def solve_csp(
    csp: PowerGridCSP,
    max_steps: int = 5000,
    timeout_sec: float = 5.0,
) -> dict:
    """Solve the PowerGridCSP using AC-3 + Backtracking (MRV, DH, LCV).

    Returns a dictionary strictly conforming to Contract (C).
    """
    start_time = time.perf_counter()
    variables = csp.get_variables()
    domains = csp.get_active_domains()
    baseline_assignment = csp.get_current_assignment()

    stats = {
        "steps": 0,
        "backtracks": 0,
        "timed_out": False,
        "steps_trace": [],
    }

    # Quick global capacity feasibility check before search
    total_demand = sum(csp.zones[z]["load_mw"] for z in variables)
    available_capacity = sum(
        s["capacity_mw"]
        for s in csp.sources.values()
        if s["status"] != "faulted"
    )
    if total_demand > available_capacity + 1e-9 or not ac3_preprocess(csp, domains):
        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
        return _build_result(
            csp=csp,
            solved=False,
            timed_out=False,
            assignment={},
            stats=stats,
            elapsed_ms=elapsed_ms,
        )

    def backtrack(
        assignment: dict[str, str], current_domains: dict[str, list[str]]
    ) -> dict[str, str] | None:
        if len(assignment) == len(variables):
            return dict(assignment)

        if stats["steps"] >= max_steps or (time.perf_counter() - start_time) >= timeout_sec:
            stats["timed_out"] = True
            return None

        zone_id = _select_unassigned_variable(csp, assignment, current_domains)
        ordered_sources = _order_domain_values(csp, zone_id, assignment, current_domains)

        if not ordered_sources:
            stats["backtracks"] += 1
            return None

        for source_id in ordered_sources:
            if stats["steps"] >= max_steps or (time.perf_counter() - start_time) >= timeout_sec:
                stats["timed_out"] = True
                return None

            stats["steps"] += 1
            assignment[zone_id] = source_id

            if len(stats["steps_trace"]) < 200:
                preview = dict(baseline_assignment)
                preview.update(assignment)
                live_conflicts = csp.total_conflicts(preview)
                from_src = baseline_assignment.get(zone_id, "NONE")
                action = "Kept" if from_src == source_id else "Rerouted"
                stats["steps_trace"].append({
                    "step": stats["steps"],
                    "zone": zone_id,
                    "from_source": from_src,
                    "to_source": source_id,
                    "conflicts": live_conflicts,
                    "message": (
                        f"[Step {stats['steps']}] {action} {zone_id}: "
                        f"{from_src} -> {source_id} (Conflicts: {live_conflicts})"
                    ),
                })

            pruned = _prune_domains(csp, zone_id, source_id, assignment, current_domains)
            if pruned is not None:
                result = backtrack(assignment, pruned)
                if result is not None:
                    return result
                if stats["timed_out"]:
                    del assignment[zone_id]
                    return None

            del assignment[zone_id]
            stats["backtracks"] += 1

        return None

    solution = backtrack({}, copy.deepcopy(domains))
    elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)

    if solution is not None and csp.total_conflicts(solution) == 0:
        return _build_result(
            csp=csp,
            solved=True,
            timed_out=False,
            assignment=solution,
            stats=stats,
            elapsed_ms=elapsed_ms,
        )

    return _build_result(
        csp=csp,
        solved=False,
        timed_out=stats["timed_out"],
        assignment={},
        stats=stats,
        elapsed_ms=elapsed_ms,
    )


def _build_result(
    csp: PowerGridCSP,
    solved: bool,
    timed_out: bool,
    assignment: dict[str, str],
    stats: dict,
    elapsed_ms: float,
) -> dict:
    """Format solver output strictly following Contract (C) with no NaN/Inf."""
    if solved:
        conflicts_remaining = csp.total_conflicts(assignment)
        source_loads = csp.compute_source_loads(assignment)
        switch_changes = csp.count_switch_changes(assignment)
    else:
        current = csp.get_current_assignment()
        conflicts_remaining = csp.total_conflicts(current)
        source_loads = csp.compute_source_loads(current)
        switch_changes = 0

    return {
        "algorithm": "smart_csp",
        "solved": bool(solved),
        "timed_out": bool(timed_out),
        "assignment": dict(assignment) if solved else {},
        "source_loads": source_loads,
        "conflicts_remaining": int(conflicts_remaining),
        "steps": int(stats["steps"]),
        "backtracks": int(stats["backtracks"]),
        "switch_changes": int(switch_changes),
        "solve_time_ms": float(elapsed_ms),
        "steps_trace": list(stats["steps_trace"]),
    }
