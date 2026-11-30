# Free Topic Report Section: Min-Conflicts Local Search for Power Grid Self-Healing

**Author:** Paula Amer (Member 2)  
**Course:** Artificial Intelligence Systems (`CCE414` & `ELE355`) — Faculty of Engineering at Shoubra, Benha University  
**Module Scope:** `engine/min_conflicts.py`, `data/grid_generator.py`, `experiments/benchmark.py`, `experiments/plot_results.py`, `tests/test_member2.py`

---

## 5. Explanation of the Chosen Search Algorithm (`Min-Conflicts`)

### 5.1 Constructive Systematic Search vs. Complete-State Local Search

The baseline and informed CSP solvers in this project (`Plain Backtracking`, `Forward Checking`, and `AC-3 + MRV + DH + LCV` in `engine/basic_csp.py` and `engine/smart_csp.py`) are **constructive search** algorithms. They start from an empty assignment `{}` and incrementally assign one zone at a time, backtracking whenever a partial assignment violates unary, binary (`neq`), or capacity constraints. While constructive search is **complete**—guaranteed to find a solution if one exists or prove infeasibility—its worst-case search tree grows exponentially when tight capacity constraints cause late dead ends.

By contrast, **Min-Conflicts** (Minton et al., 1992; Russell & Norvig, Ch. 5) uses a **complete-state local search** formulation:

1. Every zone holds an assigned source from the very start.
2. In power distribution self-healing, the grid already has a **live pre-fault configuration** (`csp.get_current_assignment()`). Rather than discarding every healthy feeder switch and rebuilding from `{}` (as constructive search does), Min-Conflicts initializes from the live grid and **repairs only the zones disconnected by faulted sources**, leaving healthy connections undisturbed until conflicts force a cascade.
3. At each iteration, the algorithm selects a currently conflicted zone at random and moves it to a source that minimizes its conflict count.

### 5.2 Algorithm Mechanics, Random Walk, and Restarts

In `engine/min_conflicts.py` (`solve_csp`), textbook Min-Conflicts is adapted to the `PowerGridCSP` interface with three mechanisms:

1. **Feasibility Pre-Check:** If any zone has an empty active domain or total grid demand exceeds non-faulted source capacity (`total_demand > available_capacity + 1e-9`), the solver returns `solved=False, timed_out=False, steps=0` immediately.
2. **Live-Grid Repair Initialization (`_repair_invalid_zones`):** Starting from `a = csp.get_current_assignment()`, only zones whose current source is outside `domains[z]` are shuffled and assigned to the active source minimizing `csp.count_conflicts(z, s, a)`.
3. **Iterative Min-Conflicts with Random-Walk Escape and Restarts:**
   - **Min-Conflicts Heuristic:** Pick a random conflicted variable $z \in \text{conflicted}(a)$ and choose $s^* = \arg\min_{s \in D_z} \text{count\_conflicts}(z, s, a)$ (random tie-break by default).
   - **Sideways Moves & Plateaus:** Because `count_conflicts` returns an integer count, distinct sources frequently tie (e.g., shifting load between two overloaded feeders yields `count_conflicts = 1` on both). Random tie-breaking naturally performs sideways moves across equal-cost states.
   - **Random Walk ($p = 0.05$):** Following noise-injection principles (Selman, Kautz, & Cohen, 1994), with probability $p = 0.05$ the solver assigns $z$ to a uniformly random source in $D_z$ instead of the greedy minimum, allowing it to climb out of strict local minima.
   - **Stall-Triggered Restarts:** If `total_conflicts(a)` fails to improve below the current run's best score for `restart_after = max(100, 10n)` consecutive iterations, the search resets `a` back to the live assignment and re-runs randomized fault repair while **preserving cumulative `steps` and elapsed wall-clock time**.

### 5.3 Pseudocode (Adapted to `engine/min_conflicts.py`)

```text
function MIN-CONFLICTS-GRID(csp, max_steps=5000, timeout_sec=5.0, p=0.05):
    domains <- csp.get_active_domains()
    if any(domains[z] is empty) or total_demand(csp) > surviving_capacity(csp):
        return Unsolved(solved=False, timed_out=False, steps=0)

    live <- csp.get_current_assignment()
    restart_limit <- max(100, 10 * |variables|)
    steps <- 0

    function REPAIR-FROM-LIVE():
        a <- copy(live)
        invalid <- shuffle([z for z in variables if a[z] not in domains[z]])
        for each z in invalid:
            check_budget(steps, max_steps, timeout_sec)
            a[z] <- argmin_{s in domains[z]} csp.count_conflicts(z, s, a)  // random tie-break
            steps <- steps + 1
        return a

    a <- REPAIR-FROM-LIVE()
    best <- csp.total_conflicts(a)
    since_improve <- 0

    while True:
        conflicted <- csp.get_conflicted_variables(a)
        if conflicted is empty and csp.total_conflicts(a) == 0:
            return Solved(a, steps)
        if steps >= max_steps or elapsed_time() >= timeout_sec:
            return Unsolved(solved=False, timed_out=True, steps=steps)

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
            new_s <- argmin_{s in domains[z]} csp.count_conflicts(z, s, a)  // random tie-break
        a[z] <- new_s

        cur <- csp.total_conflicts(a)
        if cur < best:
            best <- cur
            since_improve <- 0
        else:
            since_improve <- since_improve + 1
```

### 5.4 Known `count_conflicts` Plateau Weakness and Tested Extensions

In `engine/csp_model.py`, `PowerGridCSP.count_conflicts(zone_id, candidate_source, full_assignment)` adds `0` or `1` for global capacity violation on `candidate_source`, **regardless of how many MW above `capacity_mw` the source sits**, and **ignores the capacity relief gained on the zone's old source**. Consequently, moving a 3.5 MW zone between two overloaded transformers scores identically (`1`), flattening the objective landscape into large capacity plateaus.

To test whether heuristic tie-breaking beyond textbook Min-Conflicts improves convergence while keeping `count_conflicts` as the primary score, `engine/min_conflicts.py` exposes two optional non-textbook tie-break extensions (evaluated empirically in Section 7.4):

* **`prefer_initial` (Extension):** Among minimum-conflict candidates, deterministically pick `initial_source` if present.
* **`min_overload` (Extension):** Among minimum-conflict candidates, narrow ties to those with the smallest projected MW overload $\max(0, \text{used\_by\_others}_s + \text{load}_z - \text{Cap}_s)$.

---

## 6. Worked Hand-Traced Example (5-Zone Microgrid)

### 6.1 Charter Interpretation Note

The project charter specifies *"a 5-zone, 2-transformer fault scenario"*. On a grid with only 2 transformers total, fault-injecting one transformer leaves 1 surviving source—making $N-1$ binary `neq` constraints immediately trivial or infeasible—and fault-injecting both leaves 0 sources. We therefore interpret this cleanly as a **5-zone, 3-transformer microgrid (`T1`, `T2`, `T3`) where 1 transformer (`T1`) faults**, leaving **2 surviving transformers (`T2`, `T3`)** competing under both binary `neq` constraints and tight MW capacity limits.

### 6.2 Microgrid Definition (Contract A JSON)

Every number below is checked automatically against `PowerGridCSP` in `tests/test_member2.py` (`TestHandTrace`).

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

* **Total demand:** $4.0 + 3.0 + 3.0 + 3.0 + 3.0 = 16.0\text{ MW}$.
* **Pre-fault state:** `H=T1, W=T2, A=T1, B=T3, C=T3` (`T1: 7.0/10.0 MW`, `T2: 3.0/10.0 MW`, `T3: 6.0/9.0 MW`), `total_conflicts = 0`.
* **Inject Fault `T1`:** Active domains become $D_H = D_A = \{T2, T3\}$, $D_W = D_B = D_C = \{T2, T3\}$. Surviving capacity is $10.0 + 9.0 = 19.0\text{ MW}$ ($84.2\%$ utilization).

### 6.3 Step-by-Step Execution Trace

| Step | Phase & Selected Zone | Conflicted Zones Entering Step | Candidate `count_conflicts(z, s, a)` Scores | Chosen Move (`from -> to`) | Resulting Assignment `(H, W, A, B, C)` | Source Loads `(T1, T2, T3)` MW | `total_conflicts(a)` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| **0** | Post-fault `T1` | `{H, A}` (invalid on `T1`) | — | — | `(T1, T2, T1, T3, T3)` | `(7.0, 3.0, 6.0)` | **2** |
| **1** | Repair `H` | `{H, A}` | `T2: 1` (`H == W`), `T3: 1` (`6+4=10 > 9`) | `H: T1 -> T2` *(random tie)* | `(T2, T2, T1, T3, T3)` | `(3.0, 7.0, 6.0)` | **2** |
| **2** | Repair `A` | `{H, W, A}` | `T2: 0` (`7+3<=10`), `T3: 1` (`A == B`) | `A: T1 -> T2` | `(T2, T2, T2, T3, T3)` | `(0.0, 10.0, 6.0)` | **1** |
| **3** | Search picks `H` | `{H, W}` | `T2: 1` (`H == W`), `T3: 1` (`6+4=10 > 9`) | `H: T2 -> T3` *(sideways move)* | `(T3, T2, T2, T3, T3)` | `(0.0, 6.0, 10.0)` | **1** |
| **4** | Search picks `C` | `{H, B, C}` (`T3` over 9 MW) | `T2: 0` (`6+3<=10`), `T3: 1` (`10 > 9`) | `C: T3 -> T2` | `(T3, T2, T2, T3, T2)` | `(0.0, 9.0, 7.0)` | **0** |

**Key Observations from the Trace:**

* **Why Step 1 keeps `total_conflicts = 2`:** Moving `H` from faulted `T1` to `T2` removes the unary fault on `H` ($-1$), introduces the binary redundancy conflict `H == W` ($+1$), while `A` remains on faulted `T1` ($1$ unary conflict), leaving `total_conflicts = 2`.
* **Non-obvious sideways move at Step 3:** At Step 2, `H` and `W` are the only conflicted variables. If the random pick selects `H`, **neither** `T2` nor `T3` improves `count_conflicts` (`T2: 1`, `T3: 1`). Taking the equal-cost sideways move `H -> T3` converts the conflict type from a binary `H != W` edge violation into a capacity overload on `T3` ($10.0 > 9.0\text{ MW}$), freeing `T2` down to $6.0\text{ MW}$. That immediately makes `C` (an unconstrained normal zone) solvable at Step 4 via `C -> T2` (`count_conflicts = 0`), resolving the entire grid in `3` switch changes (`H`, `A`, `C`).
* **Order sensitivity:** Had Step 3 randomly picked `W` instead of `H` from `{H, W}`, `count_conflicts("W", "T3", a) == 0` ($6.0 + 3.0 = 9.0 \le 9.0$) would have solved the grid immediately in one greedy move (`W -> T3`).

---

## 7. Scientific & Empirical Evaluation

All metrics below are taken directly from `experiments/outputs/benchmark_summary.csv`, `experiments/outputs/ablation_demo.csv`, and `experiments/outputs/run_info.txt` (`Python 3.13.14`, `Windows-11-10.0.26300-SP0`, `12` logical CPUs, `max_steps=5000`, `timeout_sec=5.0`, git commit `77b9e03`, `0` runtime errors across `6,903` benchmark runs).

### 7.1 Theoretical Complexity & Correctness Properties

* **Completeness (Incomplete):** Min-Conflicts is an **incomplete** stochastic local search algorithm. When all surviving configurations exist (`solved=True`), every solution returned by `solve_csp` is strictly verified to satisfy `csp.total_conflicts(assignment) == 0`. However, returning `solved=False, timed_out=True` after exhausting `max_steps` or `timeout_sec` **never proves infeasibility**. On the 12-zone demo grid's 5 truly infeasible double faults (`T1+T2`, `T1+T4`, `T2+T3`, `T2+T4`, `T3+T4`—confirmed via exhaustive search to have `0` solutions), all three systematic solvers terminate with `solved=False, timed_out=False` (e.g., `smart_csp` proves infeasibility in `0–139` steps), whereas Min-Conflicts hits `max_steps=5000` (`timed_out=True` on `30/30` runs). Only when the upfront empty-domain or capacity pre-check fails (such as triple fault `T1+T2+T3`, `41.0 MW > 28.0 MW` surviving capacity) does Min-Conflicts return `solved=False, timed_out=False, steps=0` immediately.
* **Optimality (Non-Optimal in Switch Count):** Min-Conflicts optimizes local conflict counts, not $\Delta_{\text{switches}}$. While live-grid initialization avoids moving healthy zones unnecessarily, random walks and restarts can introduce extra switch flips. For example, on `demo_grid.json` double fault `T1+T3` (exhaustive minimum = `7` switches), Min-Conflicts achieves a median of `7.0` switches (`30` benchmark seeds) with a 95th percentile of `9.0` (and median `8.0` across `100` ablation seeds).
* **Space Complexity ($O(n + E + S)$):** Where $n = |X|$ zones, $E$ binary `neq` constraints, and $S$ sources. Unlike backtracking search trees (which store recursion stack frames and cloned domain dictionaries at every depth), Min-Conflicts stores only a single complete assignment dictionary of size $n$ and the active domain map.
* **Time Complexity per Step ($O(n^2 + |D| \cdot n + E + S)$ — NOT $O(|D|)$):** Inspecting `engine/csp_model.py` and `engine/min_conflicts.py` reveals why a naive $O(|D|)$ estimate is wrong for this codebase:
  1. `csp.get_conflicted_variables(a)` loops over all $n$ zones and invokes `csp.count_conflicts(zid, a[zid], a)` on each.
  2. Each `count_conflicts` call iterates over `neighbors[zid]` ($O(\deg(zid))$) and scans the entire `full_assignment` dictionary (`for other_z, assigned_src in full_assignment.items()`) to compute `used_by_others`, costing $O(\deg(zid) + n) = O(n)$ per call.
  3. Thus `get_conflicted_variables(a)` alone costs **$O(n^2)$** per iteration.
  4. Scoring candidate sources $s \in D_z$ calls `count_conflicts` $|D_z|$ times ($O(|D| \cdot n)$), and `csp.total_conflicts(a)` for stall tracking scans zones, binary edges, and sources ($O(n + E + S)$).
  5. Consequently, **each iteration takes $O(n^2 + |D| \cdot n + E + S)$ time**. Achieving textbook $O(|D|)$ per step would require maintaining incremental per-source MW loads and per-zone conflict caches across moves.

### 7.2 Demo Grid Results (`demo_grid.json`, $N = 12$)

| Scenario | Demand / Cap | Solver | Success Rate | Median Time (ms, Succ.) | Median Steps (All) | Median Switches (Succ.) | Exhaustive Min Switches |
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
| `T3+G1` (Double) | 0.891 | `min_conflicts` | 100% (30/30) | **4.103** (p95: 11.524) | 97.5 | 7.0 | 5 |
| `T3+G1` (Double) | 0.891 | `smart_csp` / `bt` | 100% (3/3) | 0.615 / **0.075** | 14.0 / 17.0 | 9.0 / 5.0 | 5 |
| `T1+T2` (Infeasible) | 0.976 | `min_conflicts` | 0% (30 timeouts) | — | 5000.0 | — | N/A |
| `T1+T2` (Infeasible) | 0.976 | `smart_csp` | 0% (0 timeouts, proved) | — | 17.0 (17 bt) | — | N/A |
| `T1+T2+T3` (Triple) | 1.464 | All 4 solvers | 0% (0 timeouts, proved) | — | 0–10.0 | — | N/A |

### 7.3 Scalability Results Across Generated Grids ($N \in \{15, 30, 50, 80\}$)

*(Charter mismatch note: the charter lists `20–80` zones in Section 4, `12/40/60/80` in Section 1, and `15/30/50/80` in Section 6; benchmarks follow Section 6 using `15/30/50/80` across 10 seeds $\times$ 2 tightness levels alongside the 12-zone demo. Demand/surviving-capacity ratios across generated grids: **Loose** single `0.539–0.697`, double `0.682–0.735`; **Tight** single `0.717–0.937`, double `0.878–1.000`.)*

| Size & Tightness | Fault | Solver | Success Rate | Timeouts | Median Time (ms, Succ. Only) | p95 Time (ms, Succ. Only) | Median Steps (All) | Median Switches (Succ. Only) |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `15 loose` | `double` | `backtracking` | 100% | 0 | **0.084** | 0.154 | 21.5 | 10.0 |
| `15 loose` | `double` | `smart_csp` | 100% | 0 | 0.764 | 1.255 | 15.0 | 8.0 |
| `15 loose` | `double` | `min_conflicts` | 100% | 0 | 0.211 | 0.372 | 7.0 | **7.0** |
| `80 loose` | `double` | `backtracking` | 50% | 15/30 | **0.529** | 5.365 | 2990.0 | 50.0 |
| `80 loose` | `double` | `forward_checking` | 90% | 3/30 | 24.082 | 180.183 | 82.0 | 50.0 |
| `80 loose` | `double` | `smart_csp` | **100%** | 0/30 | 15.639 | 21.187 | 80.0 | 11.0 |
| `80 loose` | `double` | `min_conflicts` | **100%** | 0/30 | 1.145 | 1.427 | 9.0 | **9.0** |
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

### 7.4 Ablation Findings & Critical Assessment of Charter Hypotheses

From `experiments/outputs/ablation_demo.csv`:

* **Random Walk and Restarts (`demo_grid.json`, 100 seeds):** Both `p0.05_random` and `p0_random` (with `restart_after = 120`) achieve **100%** success across all 11 solvable demo scenarios, with `p=0.05` cutting median steps on `T3+G1` from `172.5` down to `76.0`. Disabling both random walk and restarts (`p0_random_norestart`) drops `T1+T3` to **97%** (`3` timeouts) and collapses `T3+G1` to **37%** (`63` timeouts).
* **Tie-Break Extensions vs. Textbook Random:** On the demo grid, `p0.05_prefer_initial` and `p0.05_min_overload` solve 100% only by taking far more steps (`141.0` and `200.5` median steps on `T1+T3` vs `24.5` for textbook random; `190.0` and `364.5` on `T3+G1` vs `76.0`). On generated tight double faults (`300` runs each), `p0.05_random` leads at $N=30$ (**98.0%** vs `96.7%` for `p0_random` and `85.7%` for `p0.05_min_overload`), while at $N=50$ `p0.05_min_overload` edges ahead (**87.7%** vs `82.0%` for `p0.05_random`, with fewer switches `16.0` vs `21.0`). Because `min_overload` hurts on demo grids and $N=30$ tight packing, textbook random tie-breaking remains the default.
* **Charter Hypothesis 1 ("Massive Speed Advantage on Large Grids"):** **Conditionally confirmed on loose and single-fault tight grids, but refuted on tight double-fault scaling and small/easy grids.** On `80 loose double` (`100%` in `1.145 ms` vs `smart_csp` `15.639 ms`) and `80 tight single` (`100%` in `7.770 ms` vs `14.595 ms`), Min-Conflicts excels while `backtracking` and `forward_checking` collapse. Conversely, on easy/loose grids `backtracking` has lower median runtime when it avoids dead ends (`0.084–0.529 ms`), and on **tight double-fault grids** `smart_csp` decisively beats Min-Conflicts at $N=15$ (`0.864` vs `3.274 ms`), $N=30$ (`3.185` vs `31.765 ms`, `100%` vs `98%`), and $N=80$ (`14.582` vs `405.946 ms`, `90%` vs `68%`) due to `count_conflicts` plateaus and the $O(n^2)$ per-step scan.
* **Charter Hypothesis 2 ("Minimal Switch Modifications"):** **Supported relative to unguided constructive baselines, not globally optimal.** Because Min-Conflicts repairs only stranded zones from `live_assignment`, it flips `5–12` switches on single faults (`N=15..80`) vs `10–52` on `backtracking`/`forward_checking`, and beats `smart_csp` on `T3` (`3` vs `8`) and `T1+T3` (`7` vs `10`). On $N=30$ and $N=50$ tight double faults, however, `smart_csp`'s `not_initial` LCV term matches or beats Min-Conflicts (`14.5` vs `17.0`, `20.5` vs `21.0`).

### 7.5 Reproduction & Member 3 Integration Notes

* **Trace semantics for SCADA UI (`app/static/`):** In `min_conflicts.py`, `steps_trace[i]["from_source"]` records the zone's source immediately *before* move `i`, whereas `basic_csp.py` and `smart_csp.py` record the pre-solve baseline source. Furthermore, because `steps_trace` is capped at `200` entries, the UI must render the final state from `result["assignment"]`, not by replaying truncated traces.
* **Reproduction commands (run from repository root):**
  1. `python -m unittest tests.test_member2 -v`
  2. `python experiments/benchmark.py`
  3. `python experiments/plot_results.py`

---

## References

1. Minton, S., Johnston, M. D., Philips, A. B., & Laird, P. (1992). Minimizing conflicts: a heuristic repair method for constraint satisfaction and scheduling problems. *Artificial Intelligence*, 58(1–3), 161–205. DOI: `10.1016/0004-3702(92)90007-K`. *(Verified via bibliographic web lookup.)*
2. Russell, S., & Norvig, P. *Artificial Intelligence: A Modern Approach*, Chapter 5 ("Constraint Satisfaction Problems", Section "Local Search for CSPs"). *(Verified via bibliographic web lookup; edition page numbers omitted intentionally.)*
3. Selman, B., Kautz, H. A., & Cohen, B. (1994). Noise Strategies for Improving Local Search. *Proceedings of the 12th National Conference on Artificial Intelligence (AAAI-94)*. *(Verified via bibliographic web lookup.)*

---

## Code & AI Assistance Disclosure

* All files under `engine/`, `data/`, `experiments/`, and `tests/` written by Member 2 use only the Python standard library inside `engine/` and `data/` (with `matplotlib` and `numpy` restricted to plotting in `experiments/plot_results.py`).
* No external CSP solver library or copied third-party source code was used; the Min-Conflicts core follows the textbook formulation in Russell & Norvig (Ch. 5) and Minton et al. (1992).
* AI coding assistance (Antigravity coding assistant) was used to draft implementation code, unit tests, benchmark/plotting scripts, and report text; all code, trace numbers, and experimental outputs were executed, verified, and reviewed by the student.
