"""Min-Conflicts local search CSP solver (Free Topic — AIMA Section 6.4).

Implemented from scratch using only the Python standard library following the
complete-state local search formulation in Russell & Norvig (AIMA, 3rd ed.,
Ch. 6, Sec. 6.4, Fig. 6.8; Ch. 5 in 4th ed.) and Minton et al. (1992).

Design highlights for online power-grid reconfiguration:
  - Starts from the live grid assignment (``csp.get_current_assignment()``)
    and repairs only zones disconnected by faulted sources, preserving healthy
    feeder switches unless downstream conflicts require rerouting.
  - Uses sideways moves (random tie-breaking), probabilistic random walk
    (``p_walk=0.05``), and stall-triggered restarts from the live-grid repair
    to escape capacity plateaux and flat local minima.
  - Exposes optional non-textbook tie-breakers (``prefer_initial`` and
    ``min_overload``) for experimental ablation against ``count_conflicts``'s
    binary 0/1 overload plateau behavior.

Integration notes:
  - ``steps_trace`` records ``from_source`` as the zone's source immediately
    before each transition (unlike ``basic_csp`` and ``smart_csp``, which
    record the pre-solve baseline source).
  - ``steps_trace`` is capped at 200 entries; callers and the SCADA UI must
    apply the final switch state from ``assignment`` when the trace is capped.
  - Min-Conflicts is incomplete: ``solved=False`` with ``timed_out=True``
    indicates budget exhaustion rather than proof of infeasibility (only the
    upfront empty-domain or capacity pre-check returns ``timed_out=False``).
"""

from __future__ import annotations

import math
import random
import sys
import time
from pathlib import Path

if __name__ == "__main__" and __package__ is None:
    _REPO_ROOT = str(Path(__file__).resolve().parent.parent)
    if _REPO_ROOT not in sys.path:
        sys.path.insert(0, _REPO_ROOT)

from engine.csp_model import PowerGridCSP

TRACE_LIMIT = 200
_RNG = random.Random()


def _mw_overload(
    csp: PowerGridCSP,
    zone_id: str,
    source_id: str,
    assignment: dict[str, str],
) -> float:
    """Return MW overload (> 0) if zone_id is placed on source_id, else 0.0."""
    own_load = csp.zones[zone_id]["load_mw"]
    used_by_others = sum(
        csp.zones[other_z]["load_mw"]
        for other_z, assigned_src in assignment.items()
        if other_z != zone_id and assigned_src == source_id and other_z in csp.zones
    )
    cap = csp.sources[source_id]["capacity_mw"]
    over = (used_by_others + own_load) - cap
    return round(max(0.0, over), 9)


def _pick_min_conflict_source(
    csp: PowerGridCSP,
    zone_id: str,
    domain: list[str],
    assignment: dict[str, str],
    rng: random.Random,
    tie_break: str,
) -> str:
    """Choose the source in ``domain`` minimizing ``csp.count_conflicts``."""
    scores = {sid: csp.count_conflicts(zone_id, sid, assignment) for sid in domain}
    min_score = min(scores.values())
    candidates = [sid for sid in domain if scores[sid] == min_score]

    if tie_break == "random":
        return rng.choice(candidates)

    if tie_break == "prefer_initial":
        initial_src = csp.zones[zone_id]["initial_source"]
        if initial_src in candidates:
            return initial_src
        return rng.choice(candidates)

    if tie_break == "min_overload":
        if len(candidates) > 1:
            overloads = {
                sid: _mw_overload(csp, zone_id, sid, assignment) for sid in candidates
            }
            min_over = min(overloads.values())
            candidates = [sid for sid in candidates if overloads[sid] == min_over]
        return rng.choice(candidates)

    raise ValueError(f"Unsupported tie_break mode: {tie_break!r}")


def _record_trace_entry(
    steps_trace: list[dict],
    step: int,
    zone_id: str,
    from_source: str,
    to_source: str,
    conflicts: int,
    message: str,
) -> None:
    """Append a single trace transition if under the 200-entry UI cap."""
    if len(steps_trace) >= TRACE_LIMIT:
        return
    steps_trace.append({
        "step": int(step),
        "zone": str(zone_id),
        "from_source": str(from_source),
        "to_source": str(to_source),
        "conflicts": int(conflicts),
        "message": str(message),
    })


def _repair_invalid_zones(
    csp: PowerGridCSP,
    variables: list[str],
    domains: dict[str, list[str]],
    assignment: dict[str, str],
    rng: random.Random,
    tie_break: str,
    state: dict,
    max_steps: int,
    timeout_sec: float,
    start_time: float,
) -> bool:
    """Repair only zones whose current source is outside their active domain.

    Healthy zones remain untouched. Returns False if step/time limits interrupt
    repair before all invalid zones are placed.
    """
    invalid = [zid for zid in variables if assignment.get(zid) not in domains[zid]]
    rng.shuffle(invalid)

    for zid in invalid:
        if state["steps"] >= max_steps or (time.perf_counter() - start_time) >= timeout_sec:
            state["timed_out"] = True
            return False

        prev_src = assignment.get(zid, "NONE")
        new_src = _pick_min_conflict_source(
            csp, zid, domains[zid], assignment, rng, tie_break
        )
        state["steps"] += 1
        if new_src != prev_src:
            assignment[zid] = new_src
            cur_conflicts = csp.total_conflicts(assignment)
            _record_trace_entry(
                state["steps_trace"],
                state["steps"],
                zid,
                prev_src,
                new_src,
                cur_conflicts,
                (
                    f"[Step {state['steps']}] Repaired {zid}: "
                    f"{prev_src} -> {new_src} (Conflicts: {cur_conflicts})"
                ),
            )

    return True


def _reset_to_live_assignment(
    csp: PowerGridCSP,
    variables: list[str],
    assignment: dict[str, str],
    live_assignment: dict[str, str],
    state: dict,
    restart_idx: int,
) -> None:
    """Transition ``assignment`` back to ``live_assignment`` before restart repair."""
    for zid in variables:
        if zid not in live_assignment:
            continue
        target_src = live_assignment[zid]
        prev_src = assignment.get(zid, "NONE")
        if prev_src != target_src:
            assignment[zid] = target_src
            cur_conflicts = csp.total_conflicts(assignment)
            _record_trace_entry(
                state["steps_trace"],
                state["steps"],
                zid,
                prev_src,
                target_src,
                cur_conflicts,
                (
                    f"[Restart {restart_idx}] Reset {zid}: "
                    f"{prev_src} -> {target_src} (Conflicts: {cur_conflicts})"
                ),
            )


def _finite_float(value: float) -> float:
    """Sanitize float output so NaN or Infinity can never reach JSON."""
    return float(value) if math.isfinite(value) else 0.0


def _build_result(
    csp: PowerGridCSP,
    solved: bool,
    timed_out: bool,
    assignment: dict[str, str],
    steps: int,
    elapsed_ms: float,
    steps_trace: list[dict],
) -> dict:
    """Format solver output matching ``smart_csp._build_result`` (Contract C)."""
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
        "algorithm": "min_conflicts",
        "solved": bool(solved),
        "timed_out": bool(timed_out),
        "assignment": dict(assignment) if solved else {},
        "source_loads": source_loads,
        "conflicts_remaining": int(conflicts_remaining),
        "steps": int(steps),
        "backtracks": 0,
        "switch_changes": int(switch_changes),
        "solve_time_ms": _finite_float(elapsed_ms),
        "steps_trace": list(steps_trace),
    }


def solve_csp(
    csp: PowerGridCSP,
    max_steps: int = 5000,
    timeout_sec: float = 5.0,
    *,
    seed: int | None = None,
    p_walk: float = 0.05,
    restart_after: int | None = None,
    tie_break: str = "random",
) -> dict:
    """Solve ``PowerGridCSP`` using Min-Conflicts local search.

    Args:
        csp: Grid CSP instance (never mutated).
        max_steps: Maximum combined repair moves and search iterations.
        timeout_sec: Wall-clock time budget in seconds.
        seed: Optional PRNG seed for reproducibility; defaults to module RNG.
        p_walk: Probability of picking a random domain source on a conflicted
            variable to escape local plateaus (default ``0.05``).
        restart_after: Non-improving iterations before restarting from the live
            grid repair. Defaults to ``max(100, 10 * num_zones)``; ``<= 0``
            disables restarts.
        tie_break: Tie-breaking rule among equal minimum-conflict sources:
            ``"random"`` (textbook default), ``"prefer_initial"``, or
            ``"min_overload"``.
    """
    if tie_break not in ("random", "prefer_initial", "min_overload"):
        raise ValueError(f"Unsupported tie_break mode: {tie_break!r}")

    start_time = time.perf_counter()
    rng = random.Random(seed) if seed is not None else _RNG

    variables = csp.get_variables()
    domains = csp.get_active_domains()
    live_assignment = csp.get_current_assignment()

    state = {
        "steps": 0,
        "timed_out": False,
        "steps_trace": [],
    }

    # Immediate structural & global capacity infeasibility pre-check
    total_demand = sum(csp.zones[zid]["load_mw"] for zid in variables)
    available_capacity = sum(
        src["capacity_mw"]
        for src in csp.sources.values()
        if src["status"] != "faulted"
    )
    has_empty_domain = any(not domains.get(zid) for zid in variables)

    if has_empty_domain or total_demand > available_capacity + 1e-9:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
        return _build_result(
            csp=csp,
            solved=False,
            timed_out=False,
            assignment={},
            steps=0,
            elapsed_ms=elapsed_ms,
            steps_trace=[],
        )

    restart_limit = (
        max(100, 10 * len(variables)) if restart_after is None else int(restart_after)
    )

    assignment = dict(live_assignment)
    if not _repair_invalid_zones(
        csp,
        variables,
        domains,
        assignment,
        rng,
        tie_break,
        state,
        max_steps,
        timeout_sec,
        start_time,
    ):
        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
        return _build_result(
            csp=csp,
            solved=False,
            timed_out=True,
            assignment={},
            steps=state["steps"],
            elapsed_ms=elapsed_ms,
            steps_trace=state["steps_trace"],
        )

    best_conflicts = csp.total_conflicts(assignment)
    since_improve = 0
    restarts = 0

    while True:
        conflicted = csp.get_conflicted_variables(assignment)
        if not conflicted and csp.total_conflicts(assignment) == 0:
            elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
            return _build_result(
                csp=csp,
                solved=True,
                timed_out=False,
                assignment=assignment,
                steps=state["steps"],
                elapsed_ms=elapsed_ms,
                steps_trace=state["steps_trace"],
            )

        if state["steps"] >= max_steps or (time.perf_counter() - start_time) >= timeout_sec:
            state["timed_out"] = True
            break

        if restart_limit > 0 and since_improve >= restart_limit:
            restarts += 1
            _reset_to_live_assignment(
                csp, variables, assignment, live_assignment, state, restarts
            )
            if not _repair_invalid_zones(
                csp,
                variables,
                domains,
                assignment,
                rng,
                tie_break,
                state,
                max_steps,
                timeout_sec,
                start_time,
            ):
                break
            best_conflicts = csp.total_conflicts(assignment)
            since_improve = 0
            continue

        state["steps"] += 1
        zone_id = rng.choice(conflicted)
        domain_z = domains[zone_id]

        if p_walk > 0.0 and rng.random() < p_walk:
            new_src = rng.choice(domain_z)
        else:
            new_src = _pick_min_conflict_source(
                csp, zone_id, domain_z, assignment, rng, tie_break
            )

        prev_src = assignment.get(zone_id, "NONE")
        if new_src != prev_src:
            assignment[zone_id] = new_src
            cur_conflicts = csp.total_conflicts(assignment)
            _record_trace_entry(
                state["steps_trace"],
                state["steps"],
                zone_id,
                prev_src,
                new_src,
                cur_conflicts,
                (
                    f"[Step {state['steps']}] Reassigned {zone_id}: "
                    f"{prev_src} -> {new_src} (Conflicts: {cur_conflicts})"
                ),
            )
        else:
            cur_conflicts = csp.total_conflicts(assignment)

        if cur_conflicts < best_conflicts:
            best_conflicts = cur_conflicts
            since_improve = 0
        else:
            since_improve += 1

    elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
    return _build_result(
        csp=csp,
        solved=False,
        timed_out=state["timed_out"],
        assignment={},
        steps=state["steps"],
        elapsed_ms=elapsed_ms,
        steps_trace=state["steps_trace"],
    )


if __name__ == "__main__":
    demo_path = str(Path(__file__).resolve().parent.parent / "data" / "demo_grid.json")
    for label, faults in [
        ("Single Fault (T3)", ["T3"]),
        ("Double Fault (T1 + T3)", ["T1", "T3"]),
        ("Triple Fault (T1 + T2 + T3)", ["T1", "T2", "T3"]),
    ]:
        grid = PowerGridCSP(demo_path)
        for src in faults:
            grid.inject_fault(src)
        res = solve_csp(grid, seed=42)
        print(
            f"[{res['algorithm']}] {label:28s} | Solved: {str(res['solved']):5s} | "
            f"TimedOut: {str(res['timed_out']):5s} | Conflicts: {res['conflicts_remaining']:2d} | "
            f"Steps: {res['steps']:4d} | Switches: {res['switch_changes']:2d} | "
            f"Time: {res['solve_time_ms']} ms"
        )
