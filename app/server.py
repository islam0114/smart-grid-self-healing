"""Flask REST API backend for the Smart Power Grid Self-Healing SCADA UI."""

from __future__ import annotations

import copy
import os
import sys
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from engine.csp_model import PowerGridCSP
from engine.solver_registry import get_solver, list_available_solvers, run_all_solvers

DATA_PATH = BASE_DIR / "data" / "demo_grid.json"
STATIC_DIR = BASE_DIR / "app" / "static"

app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")

# Global live grid instance loaded from Contract (A) JSON
grid_csp = PowerGridCSP(str(DATA_PATH))
# Pre-heal faulted assignment snapshot so consecutive /api/heal calls compare fairly
pre_heal_assignment: dict[str, str] | None = None


def _compute_blackout_zones(csp: PowerGridCSP, assignment: dict[str, str]) -> list[str]:
    """Return zone IDs currently unpowered or tied to a faulted source."""
    blackouts: list[str] = []
    for zid in csp.get_variables():
        sid = assignment.get(zid)
        if not sid or sid not in csp.sources or csp.sources[sid]["status"] == "faulted":
            blackouts.append(zid)
    return blackouts


def _build_grid_state_payload(csp: PowerGridCSP) -> dict:
    """Assemble the standard grid-state JSON response for /api/grid and /api/fault."""
    assignment = csp.get_current_assignment()
    return {
        "metadata": csp.metadata,
        "sources": csp.sources,
        "zones": csp.zones,
        "binary_constraints": csp.binary_constraints,
        "current_assignment": assignment,
        "source_loads": csp.compute_source_loads(assignment),
        "blackout_zones": _compute_blackout_zones(csp, assignment),
        "total_conflicts": csp.total_conflicts(assignment),
        "available_solvers": list_available_solvers(),
    }


@app.route("/")
def serve_dashboard():
    """Serve the offline Dark SCADA Dashboard."""
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return send_from_directory(str(STATIC_DIR), "index.html")
    return (
        "<h1>Smart Power Grid Self-Healing API</h1>"
        "<p>Backend is running. Waiting for Member 3's <code>app/static/index.html</code>.</p>",
        200,
    )


@app.route("/<path:filename>")
def serve_static_asset(filename: str):
    """Serve static CSS/JS assets directly if referenced from root."""
    asset_path = STATIC_DIR / filename
    if asset_path.is_file():
        return send_from_directory(str(STATIC_DIR), filename)
    return jsonify({"error": f"Asset '{filename}' not found"}), 404


@app.route("/api/grid", methods=["GET"])
def api_get_grid():
    """Return full grid topology, live assignment, loads, and conflicts."""
    return jsonify(_build_grid_state_payload(grid_csp)), 200


@app.route("/api/fault", methods=["POST"])
def api_toggle_fault():
    """Inject or clear a fault on a given power source."""
    global pre_heal_assignment
    payload = request.get_json(silent=True) or {}
    source_id = str(payload.get("source_id", "")).strip()
    faulted = bool(payload.get("faulted", True))

    if not source_id or source_id not in grid_csp.sources:
        return jsonify({"error": f"Unknown source_id: '{source_id}'"}), 400

    if faulted:
        grid_csp.inject_fault(source_id)
    else:
        grid_csp.restore_source(source_id)

    pre_heal_assignment = None
    return jsonify(_build_grid_state_payload(grid_csp)), 200


@app.route("/api/heal", methods=["POST"])
def api_heal_grid():
    """Run the selected CSP/local-search solver and compare all available solvers."""
    global pre_heal_assignment
    payload = request.get_json(silent=True) or {}
    algorithm = str(payload.get("algorithm", "smart_csp")).strip()

    try:
        solver_fn = get_solver(algorithm)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    current = grid_csp.get_current_assignment()
    if grid_csp.total_conflicts(current) > 0:
        pre_heal_assignment = dict(current)
    elif pre_heal_assignment is not None:
        grid_csp.current_assignment = dict(pre_heal_assignment)

    # Snapshot the faulted state so every solver runs on the exact same problem
    comparison = run_all_solvers(grid_csp)
    if algorithm in comparison:
        primary_result = dict(comparison[algorithm])
    else:
        primary_result = solver_fn(copy.deepcopy(grid_csp))

    if primary_result.get("solved"):
        grid_csp.current_assignment = dict(primary_result["assignment"])

    response_payload = dict(primary_result)
    response_payload["comparison"] = comparison
    return jsonify(response_payload), 200


@app.route("/api/reset", methods=["POST"])
def api_reset_grid():
    """Restore all sources and reset zone assignments to initial_source."""
    global pre_heal_assignment
    grid_csp.reset_grid()
    pre_heal_assignment = None
    return jsonify({"status": "reset_complete"}), 200


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "0").strip().lower() in ("1", "true", "yes")
    app.run(host="127.0.0.1", port=5000, debug=debug_mode)
