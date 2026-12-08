# Free Topic Report Section: Min-Conflicts Local Search Algorithm

**Course:** Artificial Intelligence Systems (`CCE414` & `ELE355`) — Faculty of Engineering at Shoubra, Benha University  
**Group:** Group 13 | **Project 1:** Smart Power Grid Self-Healing Using Constraint Satisfaction Problems (CSP)  
**Free Topic:** Min-Conflicts Local Search Algorithm  
**Author:** Paula Amer Gerges Samuel (بولا عامر جرجس صموئيل) — ID: `435088` (`bola435088@feng.bu.edu.eg`)  
**Submission Due Date:** December 12, 2026

---

## 5. Chosen Search Algorithm Explanation (`Min-Conflicts` Local Search)

### 5.1 Position in the Course Curriculum & Constructive vs. Local Search

In our course lectures on Constraint Satisfaction Problems (*Chapter 6: Constraint Satisfaction Problems*, following Russell & Norvig, 3rd ed., Sections 6.1–6.3; Chapter 5 in the 4th ed.), all covered CSP solvers—**Plain Backtracking**, **Forward Checking**, **Arc Consistency (AC-3)**, **Minimum Remaining Values (MRV)**, **Degree Heuristic (DH)**, and **Least Constraining Value (LCV)**—follow a **constructive (incremental) search** paradigm. They start from an empty assignment `{}` and assign one zone at a time, backtracking whenever a partial assignment violates a unary, binary (`neq`), or global capacity constraint. Constructive search is **complete**, guaranteeing either a valid configuration or proof of infeasibility, yet its search tree can grow exponentially when tight capacity constraints cause dead ends deep in the tree.

Our Free Topic covers **Section 6.4: Local Search for CSPs** (Russell & Norvig, 2010, pp. 220–222; Minton et al., 1992), which shifts to a **complete-state local search** formulation (connecting directly to the iterative-improvement principles from *Local Search*, Lecture 04 / AIMA Section 4.1):

1. **Complete-State Formulation:** Every zone holds a power source from the start; path history is irrelevant and only the final conflict-free grid state matters, requiring constant memory relative to the state size rather than a search tree.
2. **Online Schedule & Grid Repair (AIMA p. 222):** Russell & Norvig highlight a major practical advantage of local search over backtracking in *online* settings—such as repairing a disrupted airline schedule after bad weather at an airport starting from the current schedule so that changes are kept small. Smart power grid self-healing is a direct electrical-engineering analog: when a substation transformer faults, the SCADA system already knows the live configuration (`csp.get_current_assignment()`). Instead of resetting every healthy feeder switch and solving from `{}` like constructive search, Min-Conflicts initializes from the live grid and **repairs only zones disconnected by faulted sources**, keeping healthy zones undisturbed unless downstream conflicts force a cascade.
3. **Empirical Context from Literature:** On the classic $n$-queens benchmark, Min-Conflicts solves even the $1{,}000{,}000$-queens problem in roughly **50 steps on average** after initial placement because solutions are densely distributed (Russell & Norvig, 2010, p. 221). On real-world constrained scheduling for the **Hubble Space Telescope**, Minton et al. (1992) reduced the time required to schedule a week of observations from **three weeks down to approximately 10 minutes**.

### 5.2 Algorithm Mechanics, Plateaux, Random Walk, and Restarts

In `engine/min_conflicts.py` (`solve_csp`), textbook `MIN-CONFLICTS` (AIMA Figure 6.8, p. 221) is adapted to `PowerGridCSP` with four structured stages:

1. **Feasibility Pre-Check:** Before local search begins, if any zone has an empty active domain or total grid demand exceeds surviving non-faulted capacity ($\sum_i \text{load}(Z_i) > \sum_{s \text{ active}} \text{Cap}(s)$), the solver returns `solved=False, timed_out=False, steps=0` immediately.
2. **Live-Grid Repair Initialization (`_repair_invalid_zones`):** Starting from `a = csp.get_current_assignment()`, only zones whose current source is outside their active domain `domains[z]` are shuffled and assigned to the active source minimizing `csp.count_conflicts(z, s, a)`. Healthy zones remain fixed during initialization.
3. **Min-Conflicts Heuristic & Sideways Moves Across Plateaux:** At each step, the solver selects a conflicted zone $z$ uniformly at random from `csp.get_conflicted_variables(a)` and chooses $s^* = \arg\min_{s \in D_z} \text{count\_conflicts}(z, s, a)$, breaking ties uniformly at random. As studied in *Local Search* (Lecture 04, 8-queens benchmark: steepest-ascent hill climbing succeeds only **14%** of the time without sideways moves, jumping to **94%** when up to 100 sideways moves are allowed), allowing equal-cost sideways moves lets search cross flat **shoulders** in the conflict landscape—though sideways moves alone can still cycle on **flat local minima**.
4. **Random-Walk Escape ($p = 0.05$) & Stall-Triggered Restarts:** Following noise-injection local search (Selman, Kautz, & Cohen, 1994), with probability $p = 0.05$ the solver assigns the selected conflicted zone to a uniformly random source in $D_z$, enabling uphill escapes from local minima. If `total_conflicts(a)` fails to improve below the best score seen since the last start for `restart_after = max(100, 10n)` consecutive iterations, the algorithm resets `a` back to the live grid and re-runs randomized fault repair while **accumulating total `steps` and elapsed wall-clock time across restarts**.

### 5.3 Pseudocode (Adapted from AIMA Fig. 6.8 to `engine/min_conflicts.py`)

```text
function MIN-CONFLICTS-GRID(csp, max_steps=5000, timeout_sec=5.0, p=0.05) returns assignment or failure:
    domains <- csp.get_active_domains()
    if any(domains[z] is empty) or total_demand(csp) > surviving_capacity(csp):
        return Failure(solved=False, timed_out=False, steps=0)

    live <- csp.get_current_assignment()
    restart_limit <- max(100, 10 * |variables|)
    steps <- 0

    function REPAIR-FROM-LIVE():
        a <- copy(live)
        invalid <- shuffle([z for z in variables if a[z] not in domains[z]])
        for each z in invalid:
            if steps >= max_steps or elapsed_time() >= timeout_sec:
                return Timeout
            a[z] <- argmin_{s in domains[z]} csp.count_conflicts(z, s, a)   // random tie-break
            steps <- steps + 1
        return a

    a <- REPAIR-FROM-LIVE()
    best <- csp.total_conflicts(a)
    since_improve <- 0

    while True:
        conflicted <- csp.get_conflicted_variables(a)
        if conflicted is empty and csp.total_conflicts(a) == 0:
            return Solution(a, steps)
        if steps >= max_steps or elapsed_time() >= timeout_sec:
            return Failure(solved=False, timed_out=True, steps=steps)

        if restart_limit > 0 and since_improve >= restart_limit:
            a <- REPAIR-FROM-LIVE()
            best <- csp.total_conflicts(a)
            since_improve <- 0
            continue

        steps <- steps + 1
        z <- random_choice(conflicted)
        if random() < p:
            new_s <- random_choice(domains[z])
        else:
            new_s <- argmin_{s in domains[z]} csp.count_conflicts(z, s, a)   // random tie-break
        a[z] <- new_s

        cur <- csp.total_conflicts(a)
        if cur < best:
            best <- cur
            since_improve <- 0
        else:
            since_improve <- since_improve + 1
```

### 5.4 Capacity Plateau Weakness & Tested Tie-Break Extensions

AIMA Section 6.4 (p. 222) observes that CSP local-search landscapes typically contain vast **plateaux** where many assignments sit just one conflict from a solution, and discusses plateau-escape methods including sideways moves, tabu search, simulated annealing / random walk, and **constraint weighting** (giving violated constraints dynamic weights $W_i$ to add topography to flat plateaux).

In `engine/csp_model.py`, `PowerGridCSP.count_conflicts(zone_id, candidate_source, full_assignment)` adds a binary `0` or `1` when `candidate_source` exceeds `capacity_mw`—**regardless of whether the overload is `0.5 MW` or `10.0 MW`**—and **ignores capacity relief gained on the moved zone's previous source**. As a result, moving a zone between two overloaded transformers scores identically (`1`), creating flat capacity plateaux under tight loading.

To evaluate whether domain-aware tie-breaking beyond textbook Min-Conflicts helps break these ties while keeping `count_conflicts` as the primary score, `engine/min_conflicts.py` implements two optional extensions evaluated in Section 7.4:

* **`prefer_initial` (Non-Textbook Extension):** Among sources tied for minimum `count_conflicts`, deterministically prefer the zone's `initial_source` if present.
* **`min_overload` (Non-Textbook Extension):** Among sources tied for minimum `count_conflicts`, keep those with the smallest projected MW excess $\max(0, \text{used\_by\_others}_s + \text{load}_z - \text{Cap}_s)$, breaking remaining ties randomly.

---

## 6. Worked Hand-Traced Example (5-Zone Microgrid)

### 6.1 Microgrid Formulation

To illustrate both binary $N-1$ redundancy conflicts and global MW capacity constraints without collapsing to a trivial single-source network, we trace a **5-zone, 3-transformer microgrid (`T1`, `T2`, `T3`) where 1 transformer (`T1`) faults**, leaving **2 active transformers (`T2`, `T3`)** to absorb all 5 zones. *(If a grid had only 2 transformers total, a single fault would leave 1 source, making binary `neq` constraints immediately infeasible.)* Every conflict score below is verified programmatically against `PowerGridCSP` in `tests/test_member2.py` (`TestHandTrace`).

```json
{
  "metadata": {
    "grid_name": "Hand-Trace 5-Zone Microgrid",
    "zone_count": 5,
    "source_count": 3
  },
  "sources": {
    "T1": {"name": "Substation T1", "type": "transformer", "capacity_mw": 10.0, "status": "active", "x": 100, "y": 100},
    "T2": {"name": "Substation T2", "type": "transformer", "capacity_mw": 10.0, "status": "active", "x": 300, "y": 100},
    "T3": {"name": "Substation T3", "type": "transformer", "capacity_mw": 9.0,  "status": "active", "x": 500, "y": 100}
  },
  "zones": {
    "H": {"name": "Hospital H",    "load_mw": 4.0, "priority": "critical", "initial_source": "T1", "allowed_sources": ["T1", "T2", "T3"], "x": 100, "y": 250},
    "W": {"name": "Water Plant W", "load_mw": 3.0, "priority": "critical", "initial_source": "T2", "allowed_sources": ["T2", "T3"],       "x": 220, "y": 250},
    "A": {"name": "Zone A",        "load_mw": 3.0, "priority": "normal",   "initial_source": "T1", "allowed_sources": ["T1", "T2", "T3"], "x": 340, "y": 250},
    "B": {"name": "Zone B",        "load_mw": 3.0, "priority": "normal",   "initial_source": "T3", "allowed_sources": ["T2", "T3"],       "x": 460, "y": 250},
    "C": {"name": "Zone C",        "load_mw": 3.0, "priority": "normal",   "initial_source": "T3", "allowed_sources": ["T2", "T3"],       "x": 580, "y": 250}
  },
  "binary_constraints": [
    {"z1": "H", "z2": "W", "type": "neq", "reason": "N-1 Critical Redundancy"},
    {"z1": "A", "z2": "B", "type": "neq", "reason": "Feeder Bus Interlock"}
  ]
}
```

* **Total Demand:** $4.0 + 3.0 + 3.0 + 3.0 + 3.0 = 16.0\text{ MW}$.
* **Pre-Fault Healthy State:** `(H=T1, W=T2, A=T1, B=T3, C=T3)` -> loads `(T1: 7.0/10.0, T2: 3.0/10.0, T3: 6.0/9.0)` MW, `total_conflicts = 0`.
* **Fault Injection (`T1` Faulted):** Surviving active domains become $D_H = D_A = D_W = D_B = D_C = \{T2, T3\}$, with surviving capacity $10.0 + 9.0 = 19.0\text{ MW}$ ($84.2\%$ utilization).

### 6.2 Step-by-Step Conflict Trace Table

| Step | Phase & Selected Zone | Conflicted Zones Entering Step | Candidate `count_conflicts(z, s, a)` Scores | Chosen Move (`from -> to`) | Resulting Assignment `(H, W, A, B, C)` | Source Loads `(T1, T2, T3)` MW | `total_conflicts(a)` |
| :---: | :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **0** | Post-fault `T1` | `{H, A}` (faulted `T1`) | — | — | `(T1, T2, T1, T3, T3)` | `(7.0, 3.0, 6.0)` | **2** |
| **1** | Repair `H` | `{H, A}` | `T2: 1` (`H == W`), `T3: 1` (`6+4=10 > 9`) | `H: T1 -> T2` *(random tie)* | `(T2, T2, T1, T3, T3)` | `(3.0, 7.0, 6.0)` | **2** |
| **2** | Repair `A` | `{H, W, A}` | `T2: 0` (`7+3<=10`), `T3: 1` (`A == B`) | `A: T1 -> T2` | `(T2, T2, T2, T3, T3)` | `(0.0, 10.0, 6.0)` | **1** |
| **3** | Search picks `H` | `{H, W}` | `T2: 1` (`H == W`), `T3: 1` (`6+4=10 > 9`) | `H: T2 -> T3` *(sideways move)* | `(T3, T2, T2, T3, T3)` | `(0.0, 6.0, 10.0)` | **1** |
| **4** | Search picks `C` | `{H, B, C}` (`T3` > 9 MW) | `T2: 0` (`6+3<=10`), `T3: 1` (`10 > 9`) | `C: T3 -> T2` | `(T3, T2, T2, T3, T2)` | `(0.0, 9.0, 7.0)` | **0** |

### 6.3 Walkthrough Analysis

* **Step 1 (`total_conflicts` stays `2`):** Moving `H` off faulted `T1` onto `T2` eliminates `H`'s unary fault violation ($-1$), introduces the binary redundancy conflict `H == W` ($+1$), and leaves `A` still on faulted `T1` ($1$ unary conflict), so `total_conflicts(a)` remains `2`.
* **Step 3 (Non-Obvious Sideways Plateau Move):** Entering Step 3, only `H` and `W` are conflicted. When `H` is chosen, **neither** `T2` nor `T3` reduces `count_conflicts` (`T2: 1`, `T3: 1`). Taking the equal-cost sideways move `H: T2 -> T3` keeps `total_conflicts = 1`, but transforms the violation from a binary interlock (`H == W`) into a capacity overload on `T3` ($10.0 > 9.0\text{ MW}$) while freeing `4.0 MW` on `T2`. That unlocks a `0`-conflict move for unconstrained zone `C` (`C: T3 -> T2`) at Step 4, resolving the entire grid in `3` switch modifications (`H`, `A`, `C`).
* **Stochastic Sensitivity:** Had Step 3 randomly selected `W` instead of `H` from `{H, W}`, `count_conflicts("W", "T3", a) == 0` ($6.0 + 3.0 = 9.0 \le 9.0$) would have solved the grid in a single greedy step (`W: T2 -> T3`).

---

## 7. Evaluation of Min-Conflicts

All experimental metrics below come directly from `experiments/outputs/benchmark_summary.csv`, `experiments/outputs/ablation_demo.csv`, and `experiments/outputs/run_info.txt` (`Python 3.13.14`, `Windows-11-10.0.26300-SP0`, `12` logical CPUs, `max_steps=5000`, `timeout_sec=5.0`, `6,903` main benchmark runs with `0` exceptions/crashes).

### 7.1 Theoretical Properties & Code-Level Complexity

* **Completeness (Incomplete):** Min-Conflicts is **incomplete**. Every returned solution (`solved=True`) is strictly verified against `csp.total_conflicts(assignment) == 0`. However, stopping with `solved=False, timed_out=True` after `max_steps` or `timeout_sec` **does not prove infeasibility**. On the 12-zone Shoubra demo grid's five truly infeasible double faults (`T1+T2`, `T1+T4`, `T2+T3`, `T2+T4`, `T3+T4`—confirmed via exhaustive enumeration to have `0` valid solutions), systematic solvers prove infeasibility (`solved=False, timed_out=False`, e.g., `smart_csp` in `0–139` steps), whereas Min-Conflicts exhausts its `5000`-step budget (`timed_out=True` on `30/30` seeds). Only structural or capacity pre-check failures—such as triple fault `T1+T2+T3` (`41.0 MW > 28.0 MW` surviving capacity)—terminate immediately with `solved=False, timed_out=False, steps=0`.
* **Optimality (Non-Optimal in Switch Count):** Min-Conflicts minimizes local constraint violations rather than $\Delta_{\text{switches}}$. Live-grid initialization strongly favors low switch counts, but stochastic walks and restarts can introduce extra flips (e.g., on `T1+T3`, where exhaustive search finds a minimum of `7` switches across `16` solutions, Min-Conflicts has median `7.0` and `p95 = 9.0` over 30 benchmark seeds, and median `8.0` over 100 ablation seeds).
* **Space Complexity ($O(n + E + S)$):** For $n$ zones, $E$ binary constraints, and $S$ sources, Min-Conflicts maintains a single complete assignment map and active domain dictionary—avoiding recursion stacks and per-depth domain clones used by constructive search.
* **Per-Step Time Complexity ($O(n^2 + |D| \cdot n + E + S)$ — Not $O(|D|)$):** Inspecting `engine/csp_model.py` and `engine/min_conflicts.py` directly shows why per-step runtime scales quadratically with $n$ in this implementation:
  1. `csp.get_conflicted_variables(a)` iterates over all $n$ zones and calls `csp.count_conflicts(zid, a[zid], a)` on each.
  2. Each `count_conflicts` call iterates over `self.neighbors[zid]` ($O(\deg(zid))$) and scans the entire `full_assignment` dictionary to sum MW load on `candidate_source`, costing $O(\deg(zid) + n) = O(n)$.
  3. Therefore `get_conflicted_variables(a)` alone takes **$O(n^2)$** per iteration.
  4. Evaluating all $|D_z|$ candidate sources for the chosen zone costs $O(|D| \cdot n)$, and `csp.total_conflicts(a)` for stall detection costs $O(n + E + S)$.
  5. Thus each iteration costs **$O(n^2 + |D| \cdot n + E + S)$**. Reaching textbook $O(|D|)$ per step would require maintaining incremental per-source MW load totals and conflict-set caches across individual moves.

### 7.2 Demo Grid Results (`data/demo_grid.json`, $N = 12$)

| Scenario | Demand / Cap | Solver | Success Rate | Median Time (ms, Succ. Only) | Median Steps (All) | Median Switches (Succ. Only) | Exhaustive Min Switches |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| `none` | 0.569 | `min_conflicts` | **100%** (30/30) | **0.063** | 0.0 | **0.0** | 0 |
| `none` | 0.569 | `smart_csp` | 100% (3/3) | 0.668 | 12.0 | 2.0 | 0 |
| `T3` (Single) | 0.707 | `min_conflicts` | **100%** (30/30) | 0.126 | 3.0 | **3.0** | 3 |
| `T3` (Single) | 0.707 | `smart_csp` | 100% (3/3) | 0.654 | 12.0 | 8.0 | 3 |
| `T3` (Single) | 0.707 | `backtracking` / `fc` | 100% (3/3) | 0.060 / 0.393 | 17.0 / 12.0 | 5.0 / 5.0 | 3 |
| `T1+T3` (Double) | 0.954 | `min_conflicts` | **100%** (30/30) | **0.813** (p95: 3.015) | 21.5 | **7.0** (p95: 9.0) | 7 |
| `T1+T3` (Double) | 0.954 | `smart_csp` | 100% (3/3) | 2.925 | 89.0 (77 bt) | 10.0 | 7 |
| `T1+T3` (Double) | 0.954 | `forward_checking` | 100% (3/3) | 3.286 | 204.0 (192 bt) | 11.0 | 7 |
| `T1+T3` (Double) | 0.954 | `backtracking` | 100% (3/3) | 1.107 | 536.0 (226 bt) | 11.0 | 7 |
| `T3+G1` (Double) | 0.891 | `min_conflicts` | 100% (30/30) | 4.103 (p95: 11.524) | 97.5 | 7.0 | 5 |
| `T3+G1` (Double) | 0.891 | `smart_csp` / `bt` | 100% (3/3) | 0.615 / **0.075** | 14.0 / 17.0 | 9.0 / 5.0 | 5 |
| `T1+T2` (Infeasible) | 0.976 | `min_conflicts` | 0% (30 timeouts) | — | 5000.0 | — | N/A |
| `T1+T2` (Infeasible) | 0.976 | `smart_csp` | 0% (0 timeouts, proved) | — | 17.0 (17 bt) | — | N/A |
| `T1+T2+T3` (Triple) | 1.464 | All 4 solvers | 0% (0 timeouts, proved) | — | 0.0–10.0 | — | N/A |

### 7.3 Scalability Results Across Synthetic Grids ($N \in \{15, 30, 50, 80\}$)

Synthetic grids were generated via `data/grid_generator.py` (`10` grids per size and tightness level, `30` seeds for Min-Conflicts = `300` runs/cell; `3` timing repeats for deterministic solvers = `30` runs/cell). Measured demand-to-surviving-capacity ratios: **Loose** single `0.539–0.697`, double `0.682–0.735`; **Tight** single `0.717–0.937`, double `0.878–1.000`. Corresponding 300-DPI charts are stored in `experiments/outputs/solve_time.png`, `steps_backtracks.png`, `switch_changes.png`, `success_rate_tight.png`, and `ablation_demo.png`.

| Size & Tightness | Fault | Solver | Success Rate | Timeouts | Median Time (ms, Succ. Only) | p95 Time (ms, Succ. Only) | Median Steps (All) | Median Switches (Succ. Only) |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `15 loose` | `double` | `backtracking` | 100% | 0/30 | **0.084** | 0.154 | 21.5 | 10.0 |
| `15 loose` | `double` | `smart_csp` | 100% | 0/30 | 0.764 | 1.255 | 15.0 | 8.0 |
| `15 loose` | `double` | `min_conflicts` | 100% | 0/300 | 0.211 | 0.372 | 7.0 | **7.0** |
| `80 loose` | `double` | `backtracking` | 50% | 15/30 | **0.529** | 5.365 | 2990.0 | 50.0 |
| `80 loose` | `double` | `forward_checking` | 90% | 3/30 | 24.082 | 180.183 | 82.0 | 50.0 |
| `80 loose` | `double` | `smart_csp` | **100%** | 0/30 | 15.639 | 21.187 | 80.0 | 11.0 |
| `80 loose` | `double` | `min_conflicts` | **100%** | 0/300 | 1.145 | 1.427 | 9.0 | **9.0** |
| `15 tight` | `double` | `smart_csp` | **100%** | 0/30 | **0.864** | 2.261 | 16.0 | **8.5** |
| `15 tight` | `double` | `min_conflicts` | **100%** | 0/300 | 3.274 | 33.146 | 64.5 | 9.0 |
| `30 tight` | `double` | `smart_csp` | **100%** | 0/30 | **3.185** | 58.214 | 34.5 | **14.5** |
| `30 tight` | `double` | `min_conflicts` | 98% | 6/300 | 31.765 | 419.630 | 304.0 | 17.0 |
| `50 tight` | `single` | `backtracking` | 60% | 12/30 | **0.988** | 5.396 | 818.5 | 33.0 |
| `50 tight` | `single` | `smart_csp` | **100%** | 0/30 | 6.278 | 7.816 | 50.0 | 11.5 |
| `50 tight` | `single` | `min_conflicts` | **100%** | 0/300 | 1.905 | 5.442 | 11.0 | **9.0** |
| `50 tight` | `double` | `bt` / `fc` | 20% / 20% | 24 / 24 | 10.546 / 21.533 | 16.490 / 27.508 | 5031.5 / 5024.0 | 27.0 / 27.0 |
| `50 tight` | `double` | `smart_csp` | 80% | 6/30 | **6.150** | 9.635 | 50.0 | **20.5** |
| `50 tight` | `double` | `min_conflicts` | **82%** | 54/300 | 24.287 | 643.903 | 165.0 | 21.0 |
| `80 tight` | `single` | `bt` / `fc` | 0% / 30% | 30 / 21 | — / 67.404 | — / 551.154 | 5059.0 / 5048.5 | — / 52.0 |
| `80 tight` | `single` | `smart_csp` | **100%** | 0/30 | 14.595 | 20.758 | 80.0 | 16.0 |
| `80 tight` | `single` | `min_conflicts` | **100%** | 0/300 | **7.770** | 31.025 | 19.5 | **12.0** |
| `80 tight` | `double` | `bt` / `fc` | 0% / 0% | 30 / 30 | — / — | — / — | 5053.0 / 5041.5 | — / — |
| `80 tight` | `double` | `smart_csp` | **90%** | 3/30 | **14.582** | 192.971 | 81.0 | 27.0 |
| `80 tight` | `double` | `min_conflicts` | 68% | 96/300 | 405.946 | 2135.254 | 1924.0 | **25.0** |

### 7.4 Ablation Study & Trade-Off Conclusions

From `experiments/outputs/ablation_demo.csv`:

* **Role of Random Walk and Restarts (`demo_grid.json`, 100 seeds):** Both `p0.05_random` and `p0_random` (with `restart_after = 120`) solve **100%** of all 11 solvable demo scenarios, with `p = 0.05` reducing median steps on `T3+G1` from `172.5` down to `76.0`. Disabling both random walk and restarts (`p0_random_norestart`) drops `T1+T3` to **97%** (`3` timeouts) and collapses `T3+G1` to **37%** (`63` timeouts), empirically confirming that plateau escape is essential.
* **Tie-Break Extensions vs. Textbook Random:** On the 12-zone demo, `p0.05_prefer_initial` and `p0.05_min_overload` still reach `100%` with restarts enabled but need far more steps (`141.0` and `200.5` median steps on `T1+T3` vs. `24.5` for textbook random; `190.0` and `364.5` on `T3+G1` vs. `76.0`). On generated tight double faults (`300` runs each), `p0.05_random` beats `p0.05_min_overload` at $N=30$ (**98.0%** vs. **85.7%**, `250.5` vs. `366.0` steps), while `p0.05_min_overload` slightly edges ahead at $N=50$ (**87.7%** vs. **82.0%**, `16.0` vs. `21.0` switches). Because deterministic tie-breaking hurts convergence on demo and $N=30$ grids, textbook random tie-breaking remains the default.
* **Speed Trade-Offs:** Min-Conflicts delivers a large speed advantage over `forward_checking` and `smart_csp` on **loose grids** (`80 loose double`: `1.145 ms` vs. `15.639 ms` for `smart_csp`, while `backtracking` fails 50% of instances) and **tight single-fault grids** (`80 tight single`: `7.770 ms` vs. `14.595 ms` for `smart_csp`, while `backtracking` hits `0%` and `forward_checking` drops to `30%`). However, Min-Conflicts **loses on easy small/loose grids** to `backtracking` when no dead ends occur (`0.084–0.529 ms` median), and **loses decisively on tight double-fault grids** at $N=15, 30, 80$ to `smart_csp` (`80 tight double`: `smart_csp` achieves `90%` in `14.582 ms` vs. `68%` in `405.946 ms` for Min-Conflicts) due to binary `count_conflicts` capacity plateaux combined with the $O(n^2)$ per-step scan.
* **Switch-Modification Trade-Offs:** Live-grid repair keeps switch modifications far below unguided constructive baselines (`5–12` switches on single faults for $N=15..80$ vs. `10–52` for `backtracking`/`forward_checking`) and beats `smart_csp` on `T3` (`3` vs. `8`) and `T1+T3` (`7` vs. `10`). Under tight double faults at $N=30$ and $N=50$, however, `smart_csp`'s `not_initial` LCV term matches or slightly improves on Min-Conflicts (`14.5` vs. `17.0` and `20.5` vs. `21.0`).

### 7.5 Reproducibility & Trace Semantics

* **Reproduction commands (executed from the repository root):**
  1. `python -m unittest tests.test_member2 -v`
  2. `python experiments/benchmark.py`
  3. `python experiments/plot_results.py`
* **Trace contract note:** In `min_conflicts.py`, `steps_trace[i]["from_source"]` records the zone's source immediately *before* move `i` (whereas `basic_csp.py` and `smart_csp.py` store the pre-solve baseline source). Because `steps_trace` is capped at `200` entries for UI responsiveness, consumers must read the final grid configuration from `result["assignment"]` whenever the trace is truncated.

---

## References

1. Russell, S., & Norvig, P. (2010). *Artificial Intelligence: A Modern Approach* (3rd ed.), Chapter 6, Section 6.4 ("Local Search for CSPs"), pp. 220–222 (Figures 6.8–6.9), and Section 4.1 ("Local Search Algorithms and Optimization Problems"). Pearson. *(Corresponding material appears in Chapter 5, Section 5.4 of the 4th edition.)*
2. Minton, S., Johnston, M. D., Philips, A. B., & Laird, P. (1992). Minimizing conflicts: a heuristic repair method for constraint satisfaction and scheduling problems. *Artificial Intelligence*, 58(1–3), 161–205. DOI: `10.1016/0004-3702(92)90007-K`.
3. Selman, B., Kautz, H. A., & Cohen, B. (1994). Noise Strategies for Improving Local Search. *Proceedings of the 12th National Conference on Artificial Intelligence (AAAI-94)*.

---

## Acknowledgements & Disclosure (Course Guideline Item 8)

* **Standard & External Libraries Acknowledged by Name Only (No External Listings Included):** Python Standard Library (`random`, `time`, `copy`, `math`, `csv`, `json`, `collections`, `unittest`), `Flask` (REST API), `Matplotlib` (300-DPI chart rendering in `experiments/plot_results.py`), and `NumPy` (array indexing for plotting). No external CSP solver library was used inside `engine/`.
* **Algorithmic Sources & Assistance Disclosure:** The Min-Conflicts core follows the textbook algorithm in Russell & Norvig (Section 6.4, Fig. 6.8) and Minton et al. (1992). AI coding assistance was used as a drafting and testing aid for implementation, benchmarking, and report editing; all source code, hand-traced conflict tables, unit tests, and benchmark outputs were executed, audited, and verified by the student.
