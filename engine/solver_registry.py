"""Unified solver registry mapping algorithm names to Contract (C) functions.

Safely imports optional Member 2 (min_conflicts) and Member 3 (basic_csp)
modules with try/except ImportError so Member 1's code runs independently.
"""

from __future__ import annotations

import copy
from typing import Callable

from engine.csp_model import PowerGridCSP
from engine.smart_csp import solve_csp as solve_smart_csp

SolverFunc = Callable[[PowerGridCSP, int, float], dict]

SOLVER_REGISTRY: dict[str, SolverFunc] = {
    "smart_csp": solve_smart_csp,
}

# Member 3: Basic CSP baselines (Plain Backtracking & Forward Checking)
try:
    from engine import basic_csp as _basic_csp

    if hasattr(_basic_csp, "solve_backtracking"):
        SOLVER_REGISTRY["backtracking"] = _basic_csp.solve_backtracking
    if hasattr(_basic_csp, "solve_forward_checking"):
        SOLVER_REGISTRY["forward_checking"] = _basic_csp.solve_forward_checking
except ImportError:
    pass

# Member 2: Min-Conflicts Local Search (Free Topic)
try:
    from engine.min_conflicts import solve_csp as solve_min_conflicts

    SOLVER_REGISTRY["min_conflicts"] = solve_min_conflicts
except ImportError:
    pass


def get_solver(name: str) -> SolverFunc:
    """Return the solver function registered under `name`."""
    key = str(name).strip()
    if key not in SOLVER_REGISTRY:
        available = ", ".join(list_available_solvers())
        raise ValueError(
            f"Solver '{key}' is not available. Registered solvers: [{available}]"
        )
    return SOLVER_REGISTRY[key]


def list_available_solvers() -> list[str]:
    """Return the list of currently importable solver names in display order."""
    preferred_order = [
        "backtracking",
        "forward_checking",
        "smart_csp",
        "min_conflicts",
    ]
    ordered = [name for name in preferred_order if name in SOLVER_REGISTRY]
    for name in SOLVER_REGISTRY:
        if name not in ordered:
            ordered.append(name)
    return ordered


def run_all_solvers(
    csp: PowerGridCSP,
    max_steps: int = 5000,
    timeout_sec: float = 5.0,
) -> dict[str, dict]:
    """Run every available solver on an isolated copy of `csp`.

    Does not mutate the caller's PowerGridCSP instance.
    """
    results: dict[str, dict] = {}
    for name in list_available_solvers():
        solver_fn = SOLVER_REGISTRY[name]
        isolated_csp = copy.deepcopy(csp)
        results[name] = solver_fn(isolated_csp, max_steps=max_steps, timeout_sec=timeout_sec)
    return results
