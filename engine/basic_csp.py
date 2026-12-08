import time
from typing import Optional
from engine.csp_model import PowerGridCSP


def solve_backtracking(
    csp: PowerGridCSP,
    max_steps: int = 5000,
    timeout_sec: float = 5.0
) -> dict:
    """
    Plain Backtracking CSP Solver (Chapter 5 Baseline).
    Assigns zones sequentially in default order and backtracks upon conflict.
    """
    start_time = time.perf_counter()

    variables = csp.get_variables()
    active_domains = csp.get_active_domains()
    initial_assignment = csp.get_current_assignment()

    metrics = {
        "steps": 0,
        "backtracks": 0,
        "timed_out": False,
    }
    steps_trace = []

    def backtrack(var_idx: int, assignment: dict) -> Optional[dict]:
        # 1. Check termination conditions (timeout or max steps reached)
        if metrics["steps"] >= max_steps or (time.perf_counter() - start_time) >= timeout_sec:
            metrics["timed_out"] = True
            return None

        # 2. Base case: All zones have been successfully assigned
        if var_idx == len(variables):
            return dict(assignment)

        zone = variables[var_idx]
        domain = active_domains.get(zone, [])
        prev_source = initial_assignment.get(zone, "NONE")

        # 3. Try each available power source in the current zone's domain sequentially
        for source in domain:
            metrics["steps"] += 1

            if metrics["steps"] > max_steps or (time.perf_counter() - start_time) >= timeout_sec:
                metrics["timed_out"] = True
                return None

            # Verify that assigning this source satisfies all constraints (capacity + binary + unary)
            if csp.is_consistent(zone, source, assignment):
                assignment[zone] = source

                # Record step in trace for UI animation (capped at 200 entries)
                if len(steps_trace) < 200:
                    preview = dict(initial_assignment)
                    preview.update(assignment)
                    live_conflicts = csp.total_conflicts(preview)
                    if prev_source != source:
                        msg = (
                            f"[Step {metrics['steps']}] Rerouted {zone}: "
                            f"{prev_source} -> {source} (Conflicts: {live_conflicts})"
                        )
                    else:
                        msg = (
                            f"[Step {metrics['steps']}] Assigned {zone} to {source} "
                            f"(Conflicts: {live_conflicts})"
                        )

                    steps_trace.append({
                        "step": metrics["steps"],
                        "zone": str(zone),
                        "from_source": str(prev_source),
                        "to_source": str(source),
                        "conflicts": int(live_conflicts),
                        "message": msg
                    })

                # Recurse to assign the next zone
                result = backtrack(var_idx + 1, assignment)
                if result is not None:
                    return result

                # Backtrack if this assignment leads to a dead end
                del assignment[zone]
                metrics["backtracks"] += 1

        return None

    solution = backtrack(0, {})
    elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)

    # Return valid solution if complete and conflict-free
    if solution is not None and csp.total_conflicts(solution) == 0:
        return {
            "algorithm": "backtracking",
            "solved": True,
            "timed_out": False,
            "assignment": solution,
            "source_loads": csp.compute_source_loads(solution),
            "conflicts_remaining": 0,
            "steps": metrics["steps"],
            "backtracks": metrics["backtracks"],
            "switch_changes": csp.count_switch_changes(solution),
            "solve_time_ms": elapsed_ms,
            "steps_trace": steps_trace,
        }

    # Fallback return if unsolvable or timed out (Anti-Crash Rule)
    current = csp.get_current_assignment()
    return {
        "algorithm": "backtracking",
        "solved": False,
        "timed_out": metrics["timed_out"],
        "assignment": {},
        "source_loads": csp.compute_source_loads(current),
        "conflicts_remaining": int(csp.total_conflicts(current)),
        "steps": metrics["steps"],
        "backtracks": metrics["backtracks"],
        "switch_changes": 0,
        "solve_time_ms": elapsed_ms,
        "steps_trace": steps_trace,
    }


def solve_forward_checking(
    csp: PowerGridCSP,
    max_steps: int = 5000,
    timeout_sec: float = 5.0
) -> dict:
    """
    Backtracking with Forward Checking (Chapter 5 Inference).
    Prunes inconsistent sources from unassigned zones' domains immediately
    after each assignment and backtracks early on any domain wipeout.
    """
    start_time = time.perf_counter()

    variables = csp.get_variables()
    active_domains = csp.get_active_domains()
    initial_assignment = csp.get_current_assignment()

    metrics = {
        "steps": 0,
        "backtracks": 0,
        "timed_out": False,
    }
    steps_trace = []

    # Node-consistency pre-filtering: keep only sources valid under an empty assignment
    initial_domains = {
        z: [s for s in active_domains.get(z, []) if csp.is_consistent(z, s, {})]
        for z in variables
    }

    def forward_check(
        var_idx: int,
        assignment: dict,
        domains: dict[str, list[str]]
    ) -> Optional[dict]:
        # 1. Check termination conditions
        if metrics["steps"] >= max_steps or (time.perf_counter() - start_time) >= timeout_sec:
            metrics["timed_out"] = True
            return None

        # 2. Base case: All zones assigned
        if var_idx == len(variables):
            return dict(assignment)

        zone = variables[var_idx]
        prev_source = initial_assignment.get(zone, "NONE")

        # 3. Iterate over remaining valid sources in this zone's pruned domain
        for source in domains.get(zone, []):
            metrics["steps"] += 1

            if metrics["steps"] > max_steps or (time.perf_counter() - start_time) >= timeout_sec:
                metrics["timed_out"] = True
                return None

            if csp.is_consistent(zone, source, assignment):
                assignment[zone] = source

                # Clone domains and prune inconsistent values for all future unassigned zones
                pruned_domains = {z: list(d) for z, d in domains.items()}
                pruned_domains[zone] = [source]
                domain_wipeout = False

                for future_idx in range(var_idx + 1, len(variables)):
                    future_zone = variables[future_idx]
                    valid_sources = [
                        cand for cand in pruned_domains[future_zone]
                        if csp.is_consistent(future_zone, cand, assignment)
                    ]
                    pruned_domains[future_zone] = valid_sources

                    # Early failure detection: if any unassigned zone has 0 valid sources left
                    if not valid_sources:
                        domain_wipeout = True
                        break

                if not domain_wipeout:
                    # Record step in trace for UI animation
                    if len(steps_trace) < 200:
                        preview = dict(initial_assignment)
                        preview.update(assignment)
                        live_conflicts = csp.total_conflicts(preview)
                        if prev_source != source:
                            msg = (
                                f"[Step {metrics['steps']}] Rerouted {zone}: "
                                f"{prev_source} -> {source} (Conflicts: {live_conflicts})"
                            )
                        else:
                            msg = (
                                f"[Step {metrics['steps']}] Assigned {zone} to {source} "
                                f"(Conflicts: {live_conflicts})"
                            )

                        steps_trace.append({
                            "step": metrics["steps"],
                            "zone": str(zone),
                            "from_source": str(prev_source),
                            "to_source": str(source),
                            "conflicts": int(live_conflicts),
                            "message": msg
                        })

                    # Recurse with tightened domains
                    result = forward_check(var_idx + 1, assignment, pruned_domains)
                    if result is not None:
                        return result

                # Backtrack if wipeout occurred or deeper branch failed
                del assignment[zone]
                metrics["backtracks"] += 1

        return None

    # Only launch search if no zone starts with an empty domain
    has_empty_initial = any(len(initial_domains[z]) == 0 for z in variables)
    solution = None if has_empty_initial else forward_check(0, {}, initial_domains)
    elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)

    # Return valid solution if complete and conflict-free
    if solution is not None and csp.total_conflicts(solution) == 0:
        return {
            "algorithm": "forward_checking",
            "solved": True,
            "timed_out": False,
            "assignment": solution,
            "source_loads": csp.compute_source_loads(solution),
            "conflicts_remaining": 0,
            "steps": metrics["steps"],
            "backtracks": metrics["backtracks"],
            "switch_changes": csp.count_switch_changes(solution),
            "solve_time_ms": elapsed_ms,
            "steps_trace": steps_trace,
        }

    # Fallback return if unsolvable or timed out (Anti-Crash Rule)
    current = csp.get_current_assignment()
    return {
        "algorithm": "forward_checking",
        "solved": False,
        "timed_out": metrics["timed_out"],
        "assignment": {},
        "source_loads": csp.compute_source_loads(current),
        "conflicts_remaining": int(csp.total_conflicts(current)),
        "steps": metrics["steps"],
        "backtracks": metrics["backtracks"],
        "switch_changes": 0,
        "solve_time_ms": elapsed_ms,
        "steps_trace": steps_trace,
    }


# ==========================================
# Standalone Comparison Test Block
# ==========================================
if __name__ == "__main__":
    for scenario_name, faulted_sources in [
        ("Single Fault (T3)", ["T3"]),
        ("Double Fault (T1 + T3)", ["T1", "T3"]),
    ]:
        print(f"\n================ {scenario_name} ================")
        for solver_fn in (solve_backtracking, solve_forward_checking):
            grid = PowerGridCSP()
            grid.load_from_json("data/demo_grid.json")
            for src in faulted_sources:
                grid.inject_fault(src)

            res = solver_fn(grid)
            print(
                f"[{res['algorithm']:16s}] Solved: {str(res['solved']):5s} | "
                f"Conflicts: {res['conflicts_remaining']} | "
                f"Steps: {res['steps']:4d} | "
                f"Backtracks: {res['backtracks']:4d} | "
                f"Switches: {res['switch_changes']:2d} | "
                f"Time: {res['solve_time_ms']} ms"
            )