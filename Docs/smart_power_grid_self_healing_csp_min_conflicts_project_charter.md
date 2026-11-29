# Project Charter, System Architecture & Team Division

**Project Title:** Smart Power Grid Self-Healing System Using Constraint Satisfaction Problems (CSP) & Local Search

**Project 1 (Core Application):** CSP-Based Power Distribution Reconfiguration (`Plain Backtracking`, `Forward Checking`, `MRV + Degree Heuristic + LCV + AC-3`)

**Free Topic (Research & Integration):** `Min-Conflicts` Local Search Algorithm

**Course:** Artificial Intelligence Systems (`CCE414` & `ELE355`) — Faculty of Engineering at Shoubra, Benha University

**Sub-Team:** 3 Members (Project 1 + Free Topic Team) | **Submission Deadline:** December 12, 2026

> **Purpose of This Document:**
>
> 1. Provide a complete engineering and algorithmic blueprint for the **Smart Power Grid Self-Healing** application.
>
> 2. Ensure **all 3 members actively implement core CSP algorithms** from Chapter 5 / Free Topic so every member is fully prepared for the oral defense.
>
> 3. Define strict **Input/Output Interface Contracts** and file ownership so all 3 members can develop in parallel and integrate with zero merge conflicts or runtime bugs.

## 1. System Overview & Interactive Demo Scenarios

### Real-World Engineering Problem

In an electrical distribution network, primary substations/transformers and backup generators supply power to critical facilities (e.g., Hospitals, Water Treatment Plants, Telecom Hubs) and residential zones. When a **transformer fails** or a **feeder line trips**, connected zones suffer a blackout. Naive rerouting overloads neighboring transformers, triggering a **Cascading Blackout**.

Our AI agent models the grid as a **Constraint Satisfaction Problem (CSP)** to automatically reconfigure feeder switches in milliseconds—restoring power to all zones without exceeding any transformer's megawatt ($\text{MW}$) capacity while preserving $N-1$ redundancy for critical infrastructure.

### Live Demo Scenarios (SCADA Dashboard)

1. **Scenario 1 — Single Transformer Fault (Live Self-Healing):**
   The user clicks any active transformer (e.g., `T3`) to inject a fault. Connected zones (including the Hospital) turn red (`BLACKOUT`), and the status banner flashes `FAULT DETECTED`. Clicking **Run Self-Heal** animates the step-by-step rerouting (`REROUTED` golden cables), updates transformer load bars, and compares algorithm speeds live.

2. **Scenario 2 — Double Fault & Backup Generator Activation:**
   The user disables two primary transformers simultaneously. Remaining primary capacities tighten, forcing the CSP solver to activate the **Backup Generator (`G1`)** and shuffle secondary residential zones to keep critical facilities separated (`Redundancy Constraint`).

3. **Scenario 3 — Scalability Stress Test (Benchmark Comparison):**
   Demonstrates the dramatic performance gap between systematic backtracking (`Plain Backtracking`, `FC`, `MRV+DH+LCV+AC-3`) and `Min-Conflicts` as grid size scales from $12$ zones up to $40$, $60$, and $80$ zones.

## 2. Formal CSP Problem Formulation (Aligned with Chapter 5)

To satisfy **(1) Problem Formulation** and **(2) Technical Discussion** in the Project 1 report, the grid is formally defined as $\text{CSP} = \langle X, D, C \rangle$:

### A. Variables ($X$)

$$
X = \{Z_1, Z_2, \dots, Z_n\}
$$

Each variable $Z_i \in X$ represents a distribution zone or critical facility with two static attributes:

* $\text{load}(Z_i) \in \mathbb{R}^+$: Power demand in Megawatts ($\text{MW}$).

* $\text{priority}(Z_i) \in \{\text{"critical"}, \text{"normal"}\}$: Priority tier.

### B. Domains ($D$)

$$
D = \{D_1, D_2, \dots, D_n\}
$$

For each zone $Z_i$, its initial domain $D_i \subseteq \{T_1, \dots, T_m, G_1, \dots, G_k\}$ is the set of transformers and backup generators physically wired to $Z_i$ via tie-switches.

### C. Constraints ($C$)

The problem enforces three classes of constraints (matching Chapter 5 taxonomy):

1. **Unary Constraints (Fault Isolation & Equipment Safety):**

   * **Offline Source:** If transformer $T_k$ is faulted ($\text{status}(T_k) = \text{"faulted"}$), then $\forall Z_i \in X, \; Z_i \ne T_k$ (immediately pruned from $D_i$).

   * **Critical Stability:** Critical zones (e.g., `Hospital`) cannot be assigned to high-risk/unstable feeders.

2. **Binary Constraints ($N-1$ Redundancy & Feeder Exclusivity):**

   * **Critical Redundancy ($Z_i \ne Z_j$):** Paired critical facilities (e.g., `Hospital` and `Water_Plant`) must not draw power from the same transformer so a single subsequent failure cannot disable both simultaneously.

   * **Switch Interlock ($Z_i \ne Z_j$):** Adjacent zones sharing an exclusive tie-line cannot back-feed from the same substation bus simultaneously.

   * *(Note: These binary inequality constraints form the **Constraint Graph**, enabling standard **AC-3** and **Degree Heuristic** execution).*

3. **Global Capacity Constraints (Thermal Overload Prevention):**
   For every power source $s \in \text{Sources}$, the sum of assigned zone loads must not exceed its rated capacity $\text{Cap}(s)$:

   $$
   \sum_{Z_i \in X \,:\, \text{val}(Z_i) = s} \text{load}(Z_i) \le \text{Cap}(s)
   $$

### D. Solution Quality Metrics

A valid assignment is **Complete** (every zone is powered) and **Consistent** ($0$ constraint violations). Secondary quality metrics recorded for comparison:

* **Switching Operations ($\Delta_{\text{switches}}$):** Number of zones whose power source changed compared to their pre-fault assignment (fewer switch flips = lower hardware wear and faster physical recovery).

* **Load Balance Variance ($\sigma^2_{\text{load}}$):** Variance of utilization percentages ($\text{used}_s / \text{Cap}(s)$) across active transformers.

## 3. Selected Algorithms & Team Split

Every algorithm is implemented from scratch in Python (no external CSP solver libraries):

| Member | Dedicated Code File | Assigned Algorithms | Course Mapping | 
| :--- | :--- | :--- | :--- | 
| **Member 1 (Team Lead)** | `engine/smart_csp.py` | **AC-3 (Arc Consistency)** + **Backtracking with MRV, Degree Heuristic (DH) & LCV** | Informed CSP Filtering & Ordering (Ch5) | 
| **Member 2 (Free Topic & Benchmarks)** | `engine/min_conflicts.py` | **Min-Conflicts Local Search** (with Sideways/Random-Walk escape & Restarts) | Free Topic Extension | 
| **Member 3 (Baselines & SCADA UI)** | `engine/basic_csp.py` | **Plain Backtracking** + **Backtracking with Forward Checking (FC)** | Basic CSP & Filtering (Ch5) | 

## 4. Repository Structure & File Ownership

Each file has a **single owner** to prevent merge conflicts during parallel development:

```text
smart-grid-self-healing/
├── requirements.txt                  # [Member 1] Python dependencies (flask, matplotlib, numpy)
├── data/
│   ├── demo_grid.json                # [Member 1] 12-zone interactive SCADA grid with SVG coordinates
│   └── grid_generator.py             # [Member 2] Scalable random solvable grid generator (20-80 zones)
├── engine/
│   ├── csp_model.py                  # [Member 1] PowerGridCSP class (variables, domains, constraints, conflicts)
│   ├── basic_csp.py                  # [Member 3] Plain Backtracking & Forward Checking
│   ├── smart_csp.py                  # [Member 1] AC-3 + MRV + Degree Heuristic + LCV
│   ├── min_conflicts.py              # [Member 2] Min-Conflicts Local Search (Free Topic)
│   └── solver_registry.py            # [Member 1] Unified registry mapping algorithm names to functions
├── experiments/
│   ├── benchmark.py                  # [Member 2] Automated benchmark runner & consistency assertions
│   ├── plot_results.py               # [Member 2] High-resolution 300-DPI chart generator (PNG)
│   └── outputs/                      # [Member 2] CSV tables & charts for Report and Poster
├── app/
│   ├── server.py                     # [Member 1 + Member 3] Flask REST API backend
│   └── static/
│       ├── index.html                # [Member 3] Dark SCADA Dashboard layout
│       ├── style.css                 # [Member 3] SCADA styling, glowing lines, status badges
│       └── app.js                    # [Member 3] Interactive SVG grid, fault clicks, trace animation & charts
└── docs/                             # [Compiled by Member 3] Report sections, Poster, Task Assignment page
```

## 5. Strict Input / Output Interface Contracts

All three members must adhere strictly to Contracts **(A)** through **(D)** so components plug together seamlessly.

### Contract (A): Grid Network JSON Schema (`demo_grid.json` & Generated Grids)

> **Golden Rule:** All source IDs (`"T1"`, `"G1"`) and zone IDs (`"Z1"`, `"HOSPITAL"`) must **always be strings (`str`)**.

```json
{
  "metadata": {
    "grid_name": "Shoubra District Distribution Grid",
    "zone_count": 12,
    "source_count": 5
  },
  "sources": {
    "T1": { "name": "Substation T1", "type": "transformer", "capacity_mw": 15.0, "status": "active", "x": 180, "y": 110 },
    "T2": { "name": "Substation T2", "type": "transformer", "capacity_mw": 15.0, "status": "active", "x": 380, "y": 110 },
    "T3": { "name": "Substation T3", "type": "transformer", "capacity_mw": 14.0, "status": "active", "x": 180, "y": 280 },
    "T4": { "name": "Substation T4", "type": "transformer", "capacity_mw": 16.0, "status": "active", "x": 580, "y": 110 },
    "G1": { "name": "Backup Gen G1", "type": "generator",   "capacity_mw": 12.0, "status": "standby", "x": 420, "y": 280 }
  },
  "zones": {
    "HOSPITAL":    { "name": "General Hospital", "load_mw": 5.0, "priority": "critical", "initial_source": "T3", "allowed_sources": ["T3", "T4", "G1"], "x": 760, "y": 110 },
    "WATER_PLANT": { "name": "Water Plant",      "load_mw": 4.5, "priority": "critical", "initial_source": "T4", "allowed_sources": ["T2", "T4", "G1"], "x": 760, "y": 240 },
    "Z1":          { "name": "Residential Z1",   "load_mw": 3.5, "priority": "normal",   "initial_source": "T1", "allowed_sources": ["T1", "T2", "T3"], "x": 180, "y": 430 }
  },
  "binary_constraints": [
    { "z1": "HOSPITAL", "z2": "WATER_PLANT", "type": "neq", "reason": "N-1 Critical Redundancy" },
    { "z1": "Z1",       "z2": "Z2",          "type": "neq", "reason": "Feeder Bus Interlock" }
  ]
}
```

### Contract (B): `PowerGridCSP` Core Class (`engine/csp_model.py`)

All solvers in `basic_csp.py`, `smart_csp.py`, and `min_conflicts.py` interact with the problem exclusively through this class:

```python
class PowerGridCSP:
    def load_from_json(self, filepath: str) -> None: ...
    def load_from_dict(self, data: dict) -> None: ...

    # Fault & state management
    def inject_fault(self, source_id: str) -> None: ...
    def restore_source(self, source_id: str) -> None: ...
    def reset_grid(self) -> None: ...

    # CSP accessors
    def get_variables(self) -> list[str]: ...
    def get_active_domains(self) -> dict[str, list[str]]: ...  # Excludes faulted sources
    def get_neighbors(self, zone_id: str) -> list[str]: ...     # Binary constraint neighbors (for AC-3 & DH)
    def get_current_assignment(self) -> dict[str, str]: ...     # Pre-fault or live grid mapping {zone: source}

    # Constraint checking (for Backtracking, FC, MRV, LCV)
    def is_consistent(self, zone_id: str, source_id: str, partial_assignment: dict[str, str]) -> bool: ...
    def get_remaining_capacity(self, source_id: str, partial_assignment: dict[str, str]) -> float: ...

    # Conflict evaluation (specifically tailored for Min-Conflicts & validation)
    def count_conflicts(self, zone_id: str, candidate_source: str, full_assignment: dict[str, str]) -> int: ...
    def get_conflicted_variables(self, full_assignment: dict[str, str]) -> list[str]: ...
    def total_conflicts(self, full_assignment: dict[str, str]) -> int: ...

    # Post-solution metrics
    def compute_source_loads(self, assignment: dict[str, str]) -> dict[str, dict]: ...
    def count_switch_changes(self, assignment: dict[str, str]) -> int: ...
```

### Contract (C): Unified Solver Signature & Return Dictionary

Every solver function across `basic_csp.py`, `smart_csp.py`, and `min_conflicts.py` must strictly follow this input signature and return schema:

#### 1. Standard Function Signature

```python
def solve_csp(
    csp: PowerGridCSP,
    max_steps: int = 5000,
    timeout_sec: float = 5.0
) -> dict:
```

#### 2. Standard Return Dictionary

> **Crash-Prevention Rule:** Never return `float('inf')` or `NaN` in any field. If no valid solution is found within `max_steps` or `timeout_sec`, set `"solved": False` and `"assignment": {}` while still returning valid integer metrics (`backtracks`, `steps`, `solve_time_ms`).

```python
{
    "algorithm": "min_conflicts",               # Canonical identifier
    "solved": True,                             # bool: True iff complete assignment has 0 conflicts
    "timed_out": False,                         # bool: True if stopped due to timeout/max_steps
    "assignment": {                             # dict[str, str]: Final {zone_id: source_id}
        "HOSPITAL": "T4",
        "WATER_PLANT": "G1",
        "Z1": "T1"
    },
    "source_loads": {                           # Utilization breakdown per source for UI bars
        "T1": { "used_mw": 10.5, "capacity_mw": 15.0, "utilization_pct": 70.0, "status": "active" },
        "T3": { "used_mw": 0.0,  "capacity_mw": 14.0, "utilization_pct": 0.0,  "status": "faulted" }
    },
    "conflicts_remaining": 0,                   # int: Must be 0 when solved == True
    "steps": 12,                                # int: Assignments / conflict-resolution steps taken
    "backtracks": 0,                            # int: Number of backtracks (0 for Min-Conflicts)
    "switch_changes": 3,                        # int: Number of zones rerouted from initial_source
    "solve_time_ms": 1.42,                      # float: Runtime in milliseconds
    "steps_trace": [                            # Ordered trace for UI animation & Console Log
        {
            "step": 1,
            "zone": "HOSPITAL",
            "from_source": "T3",
            "to_source": "T4",
            "conflicts": 2,
            "message": "[Step 1] T3 faulted -> Rerouted HOSPITAL to T4 (Conflicts: 2)"
        },
        {
            "step": 2,
            "zone": "WATER_PLANT",
            "from_source": "T4",
            "to_source": "G1",
            "conflicts": 0,
            "message": "[Step 2] Resolved N-1 Redundancy -> Moved WATER_PLANT to G1 (Conflicts: 0)"
        }
    ]
}
```

### Contract (D): Backend-to-Frontend REST API Contract (`app/server.py`)

**Member 1** and **Member 3** agree on 4 REST endpoints:

1. **`GET /api/grid`**
   Returns the current state of `demo_grid.json` (sources, zones, coordinates, binary constraints, current assignment, and current loads).

2. **`POST /api/fault`**
   * **Request:** `{ "source_id": "T3", "faulted": true }` (Set `faulted: false` to restore).
   * **Response:** Updated grid state showing which zones are currently unpowered (`BLACKOUT`) and total active conflicts.

3. **`POST /api/heal`**
   * **Request:** `{ "algorithm": "min_conflicts" }`
     *(Allowed values: `"backtracking"`, `"forward_checking"`, `"smart_csp"`, `"min_conflicts"`).*
   * **Response:** Exact dictionary defined in **Contract (C)**, plus a `"comparison"` summary running all 4 algorithms silently in the background so the UI bar chart updates immediately for the exact same fault!

4. **`POST /api/reset`**
   * **Request:** `{}` (Restores all transformers and resets zones to `initial_source`).
   * **Response:** `{ "status": "reset_complete" }`

## 6. Detailed Responsibilities per Team Member

### Member 1 (Team Lead & Informed CSP Filtering/Ordering)

* **Receives:**
  1. From **Member 2:** `engine/min_conflicts.py` compliant with Contract (C), plus benchmark CSVs to validate constraint satisfaction.
  2. From **Member 3:** `engine/basic_csp.py` compliant with Contract (C), and `app/static/` UI files for final end-to-end integration.

* **Technical & Report Tasks:**
  1. Design `data/demo_grid.json` ($5$ sources: `T1`–`T4` + `G1`, and $12$ zones with clean SVG coordinates and meaningful binary redundancy/interlock constraints).
  2. Implement `engine/csp_model.py` per **Contract (B)** with exact unary, binary, and capacity checking.
  3. Implement `engine/smart_csp.py` per **Contract (C)** combining Chapter 5 techniques:
     * **AC-3 (`ac3_preprocess`):** Enforces arc consistency over binary constraints before search begins.
     * **MRV (Minimum Remaining Values):** Selects the unassigned zone with the fewest valid sources left.
     * **Degree Heuristic (DH):** Tie-breaker selecting the zone involved in the largest number of binary constraints with unassigned neighbors.
     * **LCV (Least Constraining Value):** Orders candidate transformers by highest remaining capacity and fewest neighbor domain eliminations.
  4. Build `engine/solver_registry.py` and `app/server.py` implementing all 4 REST endpoints in **Contract (D)**.
  5. **Report Contribution:** Write **(1) Problem Formulation** ($\langle X, D, C \rangle$ mathematical model) and **(2) Technical Discussion** (how AC-3, MRV, DH, and LCV prune the search tree on power grids).

* **Delivers:**
  * To **Members 2 & 3 (First Priority):** `demo_grid.json` + `engine/csp_model.py` + `requirements.txt`.
  * To **Member 2:** `engine/smart_csp.py` + `engine/solver_registry.py` (with all 4 algorithms registered).
  * To **Member 3:** Working `app/server.py` + Report Sections 1 & 2 + clean source code for the Appendix.

* **Presentation Defense Focus:** CSP mathematical formulation, why binary redundancy constraints enable AC-3, and how MRV + DH + LCV reduce backtracks compared to basic search.

### Member 2 (Free Topic — `Min-Conflicts` & Benchmarking Specialist)

* **Receives:**
  1. From **Member 1 (Immediate Start):** `demo_grid.json` + `engine/csp_model.py`.
  2. From **Member 1 (Full Evaluation):** `engine/solver_registry.py` containing all 4 solvers.

* **Technical & Report Tasks:**
  1. Implement `engine/min_conflicts.py` per **Contract (C)**:
     * Initializes from the **current live grid assignment** (only reassigning zones disconnected from faulted transformers to a valid initial source, preserving all healthy connections).
     * Iteratively picks a conflicted zone at random and assigns it to the source minimizing `csp.count_conflicts(zone, source, assignment)`.
     * **Plateau Escape Mechanism:** Includes probabilistic random-walk / sideways moves ($p = 0.05$) and random restarts to prevent getting stuck in local minima under tight capacity constraints.
  2. Implement `data/grid_generator.py` to generate guaranteed-solvable synthetic power grids of sizes $N \in \{15, 30, 50, 80\}$ zones for scalability testing.
  3. Implement `experiments/benchmark.py` and `experiments/plot_results.py` to evaluate all 4 algorithms across single-fault and double-fault scenarios, exporting `benchmark_summary.csv` and `300 DPI` charts (*Solve Time ms*, *Steps/Backtracks*, *Switch Changes*, *Success Rate under Tight Capacity*).
  4. **Report Contribution:** Write the complete **Free Topic section (Items 5, 6, and 7)**:
     * Explanation of **Min-Conflicts** (local search vs. constructive backtracking, plateau handling).
     * **Worked Hand-Traced Example:** Step-by-step trace table on a 5-zone, 2-transformer fault scenario showing conflict counts dropping to $0$.
     * **Scientific Evaluation:** Time/space complexity per step, incompleteness trade-off vs. massive speed advantage on large grids, and why minimal switch modifications make it ideal for real-world power grid self-healing.

* **Delivers:**
  * To **Member 1:** Tested `engine/min_conflicts.py` compliant with Contract (C).
  * To **Member 3:** CSV tables and PNG charts in `experiments/outputs/` + complete Free Topic report text + clean source code for the Appendix.

* **Presentation Defense Focus:** Min-Conflicts mechanics, why starting from the existing grid state beats restarting from scratch, plateau/local-minimum escape strategies, and scalability benchmark findings.

### Member 3 (Basic CSP Baselines + Dark SCADA UI + Results & Poster)

* **Receives:**
  1. From **Member 1 (Immediate Start):** `demo_grid.json` + `engine/csp_model.py` + Contracts (C) & (D).
  2. From **Member 1 (Compilation):** Working `app/server.py` + Report Sections 1 & 2 + source code.
  3. From **Member 2 (Compilation):** Benchmark CSVs/PNGs (`experiments/outputs/`) + Free Topic report text + source code.

* **Technical & Report Tasks:**
  1. Implement `engine/basic_csp.py` per **Contract (C)**:
     * **Plain Backtracking (`backtracking`):** Recursive depth-first variable assignment checking `csp.is_consistent()` incrementally (Ch5 baseline).
     * **Forward Checking (`forward_checking`):** Maintains remaining legal domains for unassigned variables and prunes inconsistent values immediately upon each assignment, backtracking early if any domain becomes empty.
  2. Build the **Dark SCADA Dashboard** in `app/static/` (`index.html`, `style.css`, `app.js` — **100% Offline** using pure HTML5 SVG/Canvas and CSS):
     * **Left Panel:** Algorithm radio selector (`Backtracking`, `Forward Checking`, `MRV + LCV + AC-3`, `Min-Conflicts`), `Inject Fault`, `Run Self-Heal`, `Reset Grid`, and simulation speed slider.
     * **Center Interactive Grid Diagram:** Renders transformers (`T1`–`T4`), backup generator (`G1`), critical icons (`Hospital`, `Water Plant`), residential zones, live utilization load bars, red fault badges, and glowing golden `REROUTED` power lines animated step-by-step from `steps_trace`.
     * **Right Analytics Panel:** KPI cards (`Solve Time`, `Conflicts`, `Steps`, `Switch Changes`), instant horizontal bar chart comparing the 4 algorithms on the active fault, and a scrolling **Console Log** printing each trace step.
  3. **Report Contribution:** Write **(3) Discussion of Results** and **(4) Results** (analyzing why Plain Backtracking slows down on larger grids, how Forward Checking cuts dead ends, and Sample Output screenshots of the SCADA UI).
  4. **Final Packaging:** Compile the complete Project 1 report (Cover Page, unified formatting, clean Appendix acknowledging external libraries by name only, and the signed **Task Assignment** page), design the **Poster** (electronic + print), and prepare the bound hardcopy + submission ZIP.

* **Delivers:**
  * To **Member 1:** Tested `engine/basic_csp.py` compliant with Contract (C), and `app/static/` for end-to-end offline testing.
  * To **Team:** Final Project 1 PDF report, Poster files, and Sample Output screenshots for the ZIP archive.

* **Presentation Defense Focus:** Plain Backtracking vs. Forward Checking domain pruning, live SCADA dashboard demonstration, and interpretation of experimental results.

## 7. Handoff & Acceptance Matrix

| From | To | Deliverable (Artifact) | Acceptance Check Before Integration | 
| :--- | :--- | :--- | :--- | 
| **Member 1** | **Members 2 & 3** | `demo_grid.json` + `csp_model.py` | Loads cleanly; `inject_fault("T3")` removes `"T3"` from active domains and `count_conflicts` returns accurate counts. | 
| **Member 3** | **Member 1** | `engine/basic_csp.py` | Both `backtracking` and `forward_checking` return `solved: True` and `conflicts_remaining: 0` on `demo_grid.json`. | 
| **Member 2** | **Member 1** | `engine/min_conflicts.py` | Resolves single and double faults on `demo_grid.json` with `conflicts_remaining: 0` and valid `steps_trace`. | 
| **Member 1** | **Member 2** | `solver_registry.py` + `smart_csp.py` | All 4 solvers execute under the identical `solve_csp(csp)` signature. | 
| **Member 3** | **Member 1** | `app/static/` | Runs completely offline in browser; clicking transformers injects faults and animates `steps_trace` smoothly. | 
| **Member 2** | **Member 3** | `experiments/outputs/` + Free Topic text | High-res 300-DPI charts with clear legends; worked manual example verified step-by-step. | 
| **Members 1 & 2** | **Member 3** | Report sections + clean source code | Appendix contains student-written code only; Task Assignment page ready for all team signatures. | 

## 8. Anti-Crash & Quality Rules

1. **String-Only Identifiers:** All source and zone keys must remain `str` across JSON, Python, and JavaScript.

2. **No `Infinity` or `NaN` in JSON:** Always serialize numbers as standard floats/ints (`0.0` instead of `NaN`). If a grid instance is unsolvable (e.g., all transformers faulted simultaneously so total demand exceeds remaining capacity), return `"solved": False` and display a clean `"INSUFFICIENT GRID CAPACITY"` warning banner in the UI.

3. **Strict Capacity + Binary Consistency:** Every solver returning `"solved": True` must satisfy `csp.total_conflicts(result["assignment"]) == 0`. Enforce an `assert` check inside `benchmark.py` to catch any logic bug immediately.

4. **Custom Algorithms Only:** Do not use external CSP packages (`python-constraint`, `ortools`, etc.) inside `engine/`. Only standard Python libraries (`random`, `time`, `copy`, `collections`) are permitted inside `engine/`.

5. **100% Offline SCADA UI:** Use native HTML5 `<svg>` and vanilla JavaScript/CSS in `app/static/` so the dashboard requires zero CDN links or internet access during the live presentation.