# Smart Power Grid Self-Healing System (CSP & Local Search)

**Course:** Artificial Intelligence Systems (`CCE414` & `ELE355`) — Faculty of Engineering at Shoubra, Benha University  
**Scope:** Project 1 (Constraint Satisfaction Problems) + Free Topic (`Min-Conflicts` Local Search)

---

## 1. Engineering Problem Summary

In an electrical distribution network, primary substations/transformers (`T1`–`T4`) and backup generators (`G1`) supply power to critical infrastructure (`HOSPITAL`, `WATER_PLANT`, `TELECOM_HUB`) and residential/commercial zones (`Z1`–`Z9`). When a transformer faults or a feeder trips, connected zones experience a blackout. Naive rerouting can overload neighboring transformers and trigger a **cascading blackout**.

This system models the power distribution grid as a **Constraint Satisfaction Problem (CSP)** $\langle X, D, C \rangle$ to automatically reconfigure feeder switches in milliseconds—restoring all zones without exceeding any source's MW capacity while preserving $N-1$ redundancy for critical facilities.

---

## 2. Formal CSP Formulation $\langle X, D, C \rangle$

* **Variables ($X$):** $X = \{Z_1, Z_2, \dots, Z_n\}$, where each zone $Z_i$ has:
  * $\text{load}(Z_i) \in \mathbb{R}^+$ (demand in $\text{MW}$)
  * $\text{priority}(Z_i) \in \{\text{"critical"}, \text{"normal"}\}$
* **Domains ($D$):** $D_i \subseteq \{T_1, \dots, T_m, G_1, \dots, G_k\}$ is the set of physically connected sources (`allowed_sources`) for zone $Z_i$.
* **Constraints ($C$):**
  1. **Unary Constraints:** Faulted sources are immediately pruned from every zone's domain, and every zone may only use sources in its `allowed_sources`.
  2. **Binary Constraints ($\ne$):**
     * *N-1 Critical Redundancy:* Critical facilities (e.g., `HOSPITAL != WATER_PLANT`, `HOSPITAL != TELECOM_HUB`, `WATER_PLANT != TELECOM_HUB`) cannot share the same power source.
     * *Feeder Bus Interlock:* Paired adjacent zones (`Z1 != Z4`, `Z3 != Z6`, `Z5 != Z8`, `Z7 != Z9`) cannot draw power from the same source simultaneously.
  3. **Global Capacity Constraints:** For every source $s$,
     $$\sum_{Z_i \in X \,:\, \text{val}(Z_i) = s} \text{load}(Z_i) \le \text{Cap}(s)$$

---

## 3. Repository Structure & Team Ownership

```text
Project/
├── start_project.bat                 # One-click Windows launcher (auto-detects Python, starts Flask & browser)
├── stop_project.bat                  # One-click Windows shutdown script (stops server & frees port 5000)
├── requirements.txt                  # [Member 1] Python dependencies (flask, matplotlib, numpy)
├── README.md                         # [Member 1] Project documentation & integration guide
├── data/
│   ├── demo_grid.json                # [Member 1] 12-zone, 5-source Shoubra District grid (Contract A)
│   └── grid_generator.py             # [Member 2] Scalable random solvable grid generator (15-80 zones)
├── engine/                           # Standard-library Python only (no external CSP packages)
│   ├── __init__.py                   # [Member 1] Package marker
│   ├── csp_model.py                  # [Member 1] PowerGridCSP class (Contract B)
│   ├── smart_csp.py                  # [Member 1] AC-3 + Backtracking with MRV, DH, LCV (Contract C)
│   ├── solver_registry.py            # [Member 1] Unified registry for all 4 algorithms
│   ├── basic_csp.py                  # [Member 3] Plain Backtracking & Forward Checking
│   └── min_conflicts.py              # [Member 2] Min-Conflicts Local Search (Free Topic)
├── experiments/
│   ├── benchmark.py                  # [Member 2] Automated benchmark runner
│   ├── plot_results.py               # [Member 2] 300-DPI chart generator
│   └── outputs/                      # [Member 2] CSV results and PNG charts
├── app/
│   ├── __init__.py                   # [Member 1] Package marker
│   ├── server.py                     # [Member 1] Flask REST API backend (Contract D)
│   └── static/                       # [Member 3] Offline Dark SCADA UI (index.html, style.css, app.js)
└── docs/                             # Report, Poster, and Project Charter
```

| Member | Role | Core Files | Algorithms |
| :--- | :--- | :--- | :--- |
| **Member 1 (Team Lead)** | Grid Model, Informed CSP & API | `demo_grid.json`, `csp_model.py`, `smart_csp.py`, `solver_registry.py`, `server.py`, `README.md` | **AC-3 + MRV + Degree Heuristic + LCV** |
| **Member 2** | Free Topic & Benchmarks | `min_conflicts.py`, `grid_generator.py`, `benchmark.py`, `plot_results.py` | **Min-Conflicts Local Search** |
| **Member 3** | Baselines, SCADA UI & Report | `basic_csp.py`, `app/static/*`, final report compilation | **Plain Backtracking & Forward Checking** |

---

## 4. Quickstart Setup

### Windows One-Click Launch (Recommended)
1. **Start the application:** Double-click `start_project.bat` (or run `.\start_project.bat` from the project root).
   * Automatically detects `.venv`/`venv` or system Python, installs missing packages only if needed (offline-safe), starts the Flask SCADA server on port `5000`, and opens `http://127.0.0.1:5000` in your browser once ready.
2. **Stop the application:** Double-click `stop_project.bat` (or run `.\stop_project.bat`) to cleanly terminate the server and free port `5000`.

### Manual CLI Setup
1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Run the Flask SCADA backend:**
   ```bash
   python app/server.py
   ```
3. **Open the dashboard:**
   Navigate to `http://127.0.0.1:5000` in your browser.

---

## 5. Interface Contracts (For Member 2 & Member 3 Integration)

### Contract (A): Grid JSON Schema (`data/demo_grid.json`)
* All source IDs (`"T1"`, `"G1"`) and zone IDs (`"HOSPITAL"`, `"Z1"`) are `str`.
* `demo_grid.json` models **5 sources** (`T1`–`T4` totaling `60.0 MW`, standby `G1` `12.0 MW`) and **12 zones** totaling `41.0 MW` (~68% baseline load), with **7 binary `neq` constraints**:
  * **Single Fault** (`T3` faulted): Solvable with N-1 redundancy shifting.
  * **Double Fault** (`T1` + `T3` faulted): Tightly solvable (`41.0 MW` demand vs `43.0 MW` remaining) by activating `G1`.
  * **Triple Fault** (`T1` + `T2` + `T3` faulted): Exceeds remaining capacity (`28.0 MW`) and cleanly returns `solved: False`.

### Contract (B): `PowerGridCSP` (`engine/csp_model.py`)
All solvers interact with the problem exclusively via `PowerGridCSP`:
* State management: `inject_fault(source_id)`, `restore_source(source_id)`, `reset_grid()`
* Accessors: `get_variables()`, `get_active_domains()`, `get_neighbors(zone_id)`, `get_current_assignment()`
* Checking & metrics: `is_consistent(...)`, `get_remaining_capacity(...)`, `count_conflicts(...)`, `get_conflicted_variables(...)`, `total_conflicts(...)`, `compute_source_loads(...)`, `count_switch_changes(...)`

### Contract (C): Unified Solver Signature & Return Schema
* `engine/smart_csp.py` exposes `solve_csp(csp, max_steps=5000, timeout_sec=5.0) -> dict`.
* **For Member 2 (`engine/min_conflicts.py`):** Expose `solve_csp(csp, max_steps=5000, timeout_sec=5.0) -> dict` with `"algorithm": "min_conflicts"`.
* **For Member 3 (`engine/basic_csp.py`):** Expose `solve_backtracking(csp, max_steps=5000, timeout_sec=5.0) -> dict` (`"algorithm": "backtracking"`) and `solve_forward_checking(csp, max_steps=5000, timeout_sec=5.0) -> dict` (`"algorithm": "forward_checking"`).
* **Anti-Crash Rules:** Never return `NaN` or `Infinity`. When `"solved": True`, `csp.total_conflicts(result["assignment"])` must equal `0`. When unsolvable, return `"solved": False` and `"assignment": {}`.

Return keys:
```python
{
    "algorithm": str,
    "solved": bool,
    "timed_out": bool,
    "assignment": dict[str, str],
    "source_loads": dict[str, dict],
    "conflicts_remaining": int,
    "steps": int,
    "backtracks": int,
    "switch_changes": int,
    "solve_time_ms": float,
    "steps_trace": list[dict]
}
```

### Contract (D): Flask REST API (`app/server.py`)
* `GET /api/grid` — Live sources, zones, constraints, assignment, loads, blackout zones, and total conflicts.
* `POST /api/fault` — Body `{"source_id": "T3", "faulted": true}` (or `false` to restore).
* `POST /api/heal` — Body `{"algorithm": "smart_csp"}`. Returns Contract (C) dict plus `"comparison"` across all registered solvers.
* `POST /api/reset` — Resets all sources and assignments, returning `{"status": "reset_complete"}`.
