"""Unit and integration tests for Member 2 (Min-Conflicts, generator, hand trace)."""

from __future__ import annotations

import copy
import json
import sys
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.server import app  # noqa: E402
from data.grid_generator import SUPPORTED_SIZES, generate_grid, verify_grid  # noqa: E402
from engine.csp_model import PowerGridCSP  # noqa: E402
from engine.solver_registry import get_solver, list_available_solvers  # noqa: E402

DEMO_GRID_PATH = str(REPO_ROOT / "data" / "demo_grid.json")
TRACE_KEYS = {"step", "zone", "from_source", "to_source", "conflicts", "message"}


def _make_demo_csp(*faults: str) -> PowerGridCSP:
    csp = PowerGridCSP(DEMO_GRID_PATH)
    for sid in faults:
        csp.inject_fault(sid)
    return csp


class TestMinConflictsSolver(unittest.TestCase):
    """Contract (C), registry, determinism, trace, and edge-case checks."""

    def test_registry_includes_min_conflicts(self) -> None:
        available = list_available_solvers()
        self.assertIn("min_conflicts", available)
        self.assertEqual(
            set(available),
            {"backtracking", "forward_checking", "smart_csp", "min_conflicts"},
        )
        solver = get_solver("min_conflicts")
        self.assertTrue(callable(solver))

    def test_return_schema_matches_smart_csp(self) -> None:
        csp_smart = _make_demo_csp("T3")
        csp_mc = _make_demo_csp("T3")

        smart_res = get_solver("smart_csp")(csp_smart, max_steps=5000, timeout_sec=5.0)
        mc_res = get_solver("min_conflicts")(
            csp_mc, max_steps=5000, timeout_sec=5.0, seed=0
        )

        self.assertEqual(set(mc_res.keys()), set(smart_res.keys()))
        self.assertEqual(mc_res["algorithm"], "min_conflicts")
        self.assertIsInstance(mc_res["solved"], bool)
        self.assertIsInstance(mc_res["timed_out"], bool)
        self.assertIsInstance(mc_res["assignment"], dict)
        self.assertIsInstance(mc_res["source_loads"], dict)
        self.assertIsInstance(mc_res["conflicts_remaining"], int)
        self.assertIsInstance(mc_res["steps"], int)
        self.assertEqual(mc_res["backtracks"], 0)
        self.assertIsInstance(mc_res["switch_changes"], int)
        self.assertIsInstance(mc_res["solve_time_ms"], float)
        self.assertIsInstance(mc_res["steps_trace"], list)

        for entry in mc_res["steps_trace"]:
            self.assertEqual(set(entry.keys()), TRACE_KEYS)

    def test_json_serialization_no_nan_or_inf(self) -> None:
        solver = get_solver("min_conflicts")
        for faults in [("T1", "T3"), ("T1", "T2"), ("T1", "T2", "T3")]:
            csp = _make_demo_csp(*faults)
            res = solver(csp, max_steps=300, timeout_sec=5.0, seed=7)
            encoded = json.dumps(res, allow_nan=False)
            self.assertIsInstance(encoded, str)

    def test_does_not_mutate_caller_csp(self) -> None:
        solver = get_solver("min_conflicts")
        for faults in [("T3",), ("T1", "T3"), ("T1", "T2")]:
            csp = _make_demo_csp(*faults)
            snap_sources = copy.deepcopy(csp.sources)
            snap_zones = copy.deepcopy(csp.zones)
            snap_assign = copy.deepcopy(csp.current_assignment)
            snap_binary = copy.deepcopy(csp.binary_constraints)
            snap_neighbors = copy.deepcopy(csp.neighbors)

            solver(csp, max_steps=300, timeout_sec=5.0, seed=11)

            self.assertEqual(csp.sources, snap_sources)
            self.assertEqual(csp.zones, snap_zones)
            self.assertEqual(csp.current_assignment, snap_assign)
            self.assertEqual(csp.binary_constraints, snap_binary)
            self.assertEqual(csp.neighbors, snap_neighbors)

    def test_seed_reproducibility(self) -> None:
        solver = get_solver("min_conflicts")
        r1 = solver(_make_demo_csp("T1", "T3"), max_steps=5000, timeout_sec=5.0, seed=123)
        r2 = solver(_make_demo_csp("T1", "T3"), max_steps=5000, timeout_sec=5.0, seed=123)

        r1_cmp = {k: v for k, v in r1.items() if k != "solve_time_ms"}
        r2_cmp = {k: v for k, v in r2.items() if k != "solve_time_ms"}
        self.assertEqual(r1_cmp, r2_cmp)

    def test_steps_trace_replay_and_cap(self) -> None:
        solver = get_solver("min_conflicts")

        # Continuous replay on solvable cases across multiple seeds
        for faults in [("T3",), ("T1", "T3"), ("T3", "G1")]:
            for seed in range(10):
                csp = _make_demo_csp(*faults)
                res = solver(csp, max_steps=5000, timeout_sec=5.0, seed=seed)
                self.assertTrue(res["solved"])
                self.assertEqual(csp.total_conflicts(res["assignment"]), 0)

                trace = res["steps_trace"]
                self.assertLessEqual(len(trace), 200)
                state = csp.get_current_assignment()
                prev_step = 0
                for entry in trace:
                    self.assertGreaterEqual(entry["step"], prev_step)
                    prev_step = entry["step"]
                    zone = entry["zone"]
                    self.assertEqual(state[zone], entry["from_source"])
                    state[zone] = entry["to_source"]
                    self.assertEqual(csp.total_conflicts(state), entry["conflicts"])

                if len(trace) < 200:
                    self.assertEqual(state, res["assignment"])

        # Trace cap at 200 entries on a harder stalled/infeasible search (with restarts)
        csp_hard = _make_demo_csp("T1", "T2")
        res_hard = solver(csp_hard, max_steps=3000, timeout_sec=5.0, seed=0)
        self.assertFalse(res_hard["solved"])
        self.assertTrue(res_hard["timed_out"])
        self.assertEqual(len(res_hard["steps_trace"]), 200)

        state = csp_hard.get_current_assignment()
        prev_step = 0
        for entry in res_hard["steps_trace"]:
            self.assertGreaterEqual(entry["step"], prev_step)
            prev_step = entry["step"]
            zone = entry["zone"]
            self.assertEqual(state[zone], entry["from_source"])
            state[zone] = entry["to_source"]
            self.assertEqual(csp_hard.total_conflicts(state), entry["conflicts"])

    def test_solves_all_solvable_demo_scenarios(self) -> None:
        solver = get_solver("min_conflicts")
        scenarios = [
            (),
            ("T1",),
            ("T2",),
            ("T3",),
            ("T4",),
            ("G1",),
            ("T1", "T3"),
            ("T1", "G1"),
            ("T2", "G1"),
            ("T3", "G1"),
            ("T4", "G1"),
        ]
        for faults in scenarios:
            csp = _make_demo_csp(*faults)
            for seed in range(10):
                res = solver(csp, max_steps=5000, timeout_sec=5.0, seed=seed)
                with self.subTest(faults=faults, seed=seed):
                    self.assertTrue(res["solved"])
                    self.assertFalse(res["timed_out"])
                    self.assertEqual(res["conflicts_remaining"], 0)
                    self.assertEqual(csp.total_conflicts(res["assignment"]), 0)

    def test_triple_fault_returns_unsolved_immediately(self) -> None:
        csp = _make_demo_csp("T1", "T2", "T3")
        res = get_solver("min_conflicts")(csp, max_steps=5000, timeout_sec=5.0, seed=0)
        self.assertFalse(res["solved"])
        self.assertFalse(res["timed_out"])
        self.assertEqual(res["steps"], 0)
        self.assertEqual(res["assignment"], {})
        self.assertGreater(res["conflicts_remaining"], 0)
        json.dumps(res, allow_nan=False)

    def test_infeasible_double_fault_hits_step_limit(self) -> None:
        csp = _make_demo_csp("T1", "T2")
        res = get_solver("min_conflicts")(csp, max_steps=300, timeout_sec=5.0, seed=0)
        self.assertFalse(res["solved"])
        self.assertTrue(res["timed_out"])
        self.assertEqual(res["steps"], 300)
        self.assertEqual(res["assignment"], {})
        self.assertEqual(res["switch_changes"], 0)
        json.dumps(res, allow_nan=False)

    def test_timeout_sec_is_honored(self) -> None:
        csp = _make_demo_csp("T1", "T2")
        t0 = time.perf_counter()
        res = get_solver("min_conflicts")(
            csp, max_steps=10_000_000, timeout_sec=0.05, seed=0
        )
        elapsed = time.perf_counter() - t0
        self.assertFalse(res["solved"])
        self.assertTrue(res["timed_out"])
        self.assertLess(elapsed, 0.5)

    def test_flask_api_fault_and_heal_with_min_conflicts(self) -> None:
        client = app.test_client()
        expected_solvers = {
            "backtracking",
            "forward_checking",
            "smart_csp",
            "min_conflicts",
        }
        try:
            # 1. Single fault T3
            self.assertEqual(client.post("/api/reset").status_code, 200)
            r_fault = client.post("/api/fault", json={"source_id": "T3", "faulted": True})
            self.assertEqual(r_fault.status_code, 200)
            r_heal = client.post("/api/heal", json={"algorithm": "min_conflicts"})
            self.assertEqual(r_heal.status_code, 200)
            data = r_heal.get_json()
            self.assertTrue(data["solved"])
            self.assertEqual(data["algorithm"], "min_conflicts")
            self.assertEqual(data["conflicts_remaining"], 0)
            self.assertEqual(set(data["comparison"].keys()), expected_solvers)

            # 2. Double fault T1 + T3 (must reset first so live assignment starts fresh)
            self.assertEqual(client.post("/api/reset").status_code, 200)
            self.assertEqual(
                client.post("/api/fault", json={"source_id": "T1", "faulted": True}).status_code,
                200,
            )
            self.assertEqual(
                client.post("/api/fault", json={"source_id": "T3", "faulted": True}).status_code,
                200,
            )
            r_heal2 = client.post("/api/heal", json={"algorithm": "min_conflicts"})
            self.assertEqual(r_heal2.status_code, 200)
            data2 = r_heal2.get_json()
            self.assertTrue(data2["solved"])
            self.assertEqual(set(data2["comparison"].keys()), expected_solvers)

            # 3. Triple fault T1 + T2 + T3 -> infeasible
            self.assertEqual(client.post("/api/reset").status_code, 200)
            for sid in ("T1", "T2", "T3"):
                self.assertEqual(
                    client.post("/api/fault", json={"source_id": sid, "faulted": True}).status_code,
                    200,
                )
            r_heal3 = client.post("/api/heal", json={"algorithm": "min_conflicts"})
            self.assertEqual(r_heal3.status_code, 200)
            data3 = r_heal3.get_json()
            self.assertFalse(data3["solved"])
            self.assertFalse(data3["timed_out"])
            self.assertEqual(data3["assignment"], {})
            self.assertEqual(set(data3["comparison"].keys()), expected_solvers)
        finally:
            client.post("/api/reset")


class TestGridGenerator(unittest.TestCase):
    """Contract (A) compliance, determinism, and planted solvability checks."""

    def test_all_sizes_and_tightness_verify_cleanly(self) -> None:
        for tightness in ("loose", "tight"):
            for n_zones in SUPPORTED_SIZES:
                for seed in range(3):
                    with self.subTest(n_zones=n_zones, tightness=tightness, seed=seed):
                        grid = generate_grid(n_zones=n_zones, seed=seed, tightness=tightness)
                        verify_grid(grid)
                        self.assertEqual(grid["metadata"]["zone_count"], n_zones)
                        self.assertEqual(len(grid["zones"]), n_zones)

                        # String-only IDs and JSON round-trip
                        for sid in grid["sources"]:
                            self.assertIsInstance(sid, str)
                        for zid, zinfo in grid["zones"].items():
                            self.assertIsInstance(zid, str)
                            self.assertIsInstance(zinfo["initial_source"], str)
                            self.assertGreaterEqual(len(zinfo["allowed_sources"]), 2)
                            self.assertTrue(all(isinstance(s, str) for s in zinfo["allowed_sources"]))

                        roundtrip = json.loads(json.dumps(grid, allow_nan=False))
                        self.assertEqual(roundtrip, grid)
                        verify_grid(roundtrip)

    def test_seed_determinism_and_shuffled_domains(self) -> None:
        g1 = generate_grid(n_zones=30, seed=42, tightness="tight")
        g2 = generate_grid(n_zones=30, seed=42, tightness="tight")
        self.assertEqual(g1, g2)

        # Domains should not put initial_source at index 0 for every zone
        first_matches = sum(
            1
            for z in g1["zones"].values()
            if z["allowed_sources"][0] == z["initial_source"]
        )
        self.assertLess(first_matches, len(g1["zones"]))


class TestHandTrace(unittest.TestCase):
    """Verify every number in docs_member2/free_topic.md Section 6 against PowerGridCSP."""

    HAND_TRACE_GRID = {
        "metadata": {
            "grid_name": "Hand-Trace 5-Zone Microgrid",
            "zone_count": 5,
            "source_count": 3,
        },
        "sources": {
            "T1": {"name": "Substation T1", "type": "transformer", "capacity_mw": 10.0, "status": "active", "x": 100, "y": 100},
            "T2": {"name": "Substation T2", "type": "transformer", "capacity_mw": 10.0, "status": "active", "x": 300, "y": 100},
            "T3": {"name": "Substation T3", "type": "transformer", "capacity_mw": 9.0, "status": "active", "x": 500, "y": 100},
        },
        "zones": {
            "H": {"name": "Hospital H", "load_mw": 4.0, "priority": "critical", "initial_source": "T1", "allowed_sources": ["T1", "T2", "T3"], "x": 100, "y": 250},
            "W": {"name": "Water Plant W", "load_mw": 3.0, "priority": "critical", "initial_source": "T2", "allowed_sources": ["T2", "T3"], "x": 220, "y": 250},
            "A": {"name": "Zone A", "load_mw": 3.0, "priority": "normal", "initial_source": "T1", "allowed_sources": ["T1", "T2", "T3"], "x": 340, "y": 250},
            "B": {"name": "Zone B", "load_mw": 3.0, "priority": "normal", "initial_source": "T3", "allowed_sources": ["T2", "T3"], "x": 460, "y": 250},
            "C": {"name": "Zone C", "load_mw": 3.0, "priority": "normal", "initial_source": "T3", "allowed_sources": ["T2", "T3"], "x": 580, "y": 250},
        },
        "binary_constraints": [
            {"z1": "H", "z2": "W", "type": "neq", "reason": "N-1 Critical Redundancy"},
            {"z1": "A", "z2": "B", "type": "neq", "reason": "Feeder Bus Interlock"},
        ],
    }

    def test_hand_trace_matches_power_grid_csp(self) -> None:
        csp = PowerGridCSP()
        csp.load_from_dict(self.HAND_TRACE_GRID)
        self.assertEqual(csp.total_conflicts(csp.get_current_assignment()), 0)

        csp.inject_fault("T1")
        dom = csp.get_active_domains()
        a = csp.get_current_assignment()

        # Post-fault initial state
        self.assertEqual(a, {"H": "T1", "W": "T2", "A": "T1", "B": "T3", "C": "T3"})
        self.assertEqual(csp.get_conflicted_variables(a), ["H", "A"])
        self.assertEqual(csp.total_conflicts(a), 2)

        # Step 1: Repair H (T2 -> 1 neq W; T3 -> 1 overload 6+4>9; random tie -> T2)
        h_scores_1 = {s: csp.count_conflicts("H", s, a) for s in dom["H"]}
        self.assertEqual(h_scores_1, {"T2": 1, "T3": 1})
        a["H"] = "T2"
        self.assertEqual(csp.get_conflicted_variables(a), ["H", "W", "A"])
        self.assertEqual(csp.total_conflicts(a), 2)

        # Step 2: Repair A (T2 -> 0; T3 -> 1 neq B; pick T2)
        a_scores_2 = {s: csp.count_conflicts("A", s, a) for s in dom["A"]}
        self.assertEqual(a_scores_2, {"T2": 0, "T3": 1})
        a["A"] = "T2"
        self.assertEqual(csp.get_conflicted_variables(a), ["H", "W"])
        self.assertEqual(csp.total_conflicts(a), 1)
        self.assertEqual(
            {k: v["used_mw"] for k, v in csp.compute_source_loads(a).items()},
            {"T1": 0.0, "T2": 10.0, "T3": 6.0},
        )

        # Alternative single-step W check at Step 2
        w_scores_alt = {s: csp.count_conflicts("W", s, a) for s in dom["W"]}
        self.assertEqual(w_scores_alt, {"T2": 1, "T3": 0})

        # Step 3: Non-obvious sideways move on H (T2 -> 1 neq W, T3 -> 1 overload 6+4>9; move to T3)
        h_scores_3 = {s: csp.count_conflicts("H", s, a) for s in dom["H"]}
        self.assertEqual(h_scores_3, {"T2": 1, "T3": 1})
        a["H"] = "T3"
        self.assertEqual(csp.get_conflicted_variables(a), ["H", "B", "C"])
        self.assertEqual(csp.total_conflicts(a), 1)
        self.assertEqual(
            {k: v["used_mw"] for k, v in csp.compute_source_loads(a).items()},
            {"T1": 0.0, "T2": 6.0, "T3": 10.0},
        )

        # Step 4: Pick C (T2 -> 0 since 6+3<=10; T3 -> 1 overload; move to T2)
        c_scores_4 = {s: csp.count_conflicts("C", s, a) for s in dom["C"]}
        self.assertEqual(c_scores_4, {"T2": 0, "T3": 1})
        a["C"] = "T2"
        self.assertEqual(csp.get_conflicted_variables(a), [])
        self.assertEqual(csp.total_conflicts(a), 0)
        self.assertEqual(
            {k: v["used_mw"] for k, v in csp.compute_source_loads(a).items()},
            {"T1": 0.0, "T2": 9.0, "T3": 7.0},
        )
        self.assertEqual(csp.count_switch_changes(a), 3)

        # Also confirm solve_csp solves this microgrid cleanly
        res = get_solver("min_conflicts")(csp, max_steps=500, timeout_sec=5.0, seed=0)
        self.assertTrue(res["solved"])
        self.assertEqual(csp.total_conflicts(res["assignment"]), 0)


if __name__ == "__main__":
    unittest.main()
