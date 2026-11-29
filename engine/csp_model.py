"""Core Constraint Satisfaction Problem (CSP) model for the Smart Power Grid."""

from __future__ import annotations

import copy
import json
from collections import defaultdict


class PowerGridCSP:
    """Models an electrical distribution grid as a CSP <X, D, C>.

    Variables (X): Distribution zones and critical facilities (str IDs).
    Domains (D): Physically connected, non-faulted power sources per zone.
    Constraints (C):
      - Unary: Assigned source must be non-faulted and in allowed_sources.
      - Binary (neq): Redundant critical facilities and interlocked feeders
        cannot draw power from the same source simultaneously.
      - Global Capacity: Total assigned MW on any source cannot exceed capacity_mw.
    """

    def __init__(self, filepath: str | None = None) -> None:
        self.metadata: dict = {}
        self.sources: dict[str, dict] = {}
        self.original_source_status: dict[str, str] = {}
        self.zones: dict[str, dict] = {}
        self.binary_constraints: list[dict] = []
        self.neighbors: dict[str, list[str]] = {}
        self.current_assignment: dict[str, str] = {}

        if filepath is not None:
            self.load_from_json(filepath)

    def load_from_json(self, filepath: str) -> None:
        """Load a grid definition from a JSON file matching Contract (A)."""
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.load_from_dict(data)

    def load_from_dict(self, data: dict) -> None:
        """Load a grid definition from an in-memory dictionary."""
        raw = copy.deepcopy(data)
        self.metadata = dict(raw.get("metadata", {}))

        self.sources = {}
        self.original_source_status = {}
        for src_id, src_info in raw.get("sources", {}).items():
            sid = str(src_id)
            info = dict(src_info)
            info["capacity_mw"] = float(info["capacity_mw"])
            info["status"] = str(info.get("status", "active"))
            self.sources[sid] = info
            self.original_source_status[sid] = info["status"]

        self.zones = {}
        self.current_assignment = {}
        neighbor_map: dict[str, list[str]] = defaultdict(list)

        for zone_id, zone_info in raw.get("zones", {}).items():
            zid = str(zone_id)
            info = dict(zone_info)
            info["load_mw"] = float(info["load_mw"])
            info["priority"] = str(info.get("priority", "normal"))
            info["initial_source"] = str(info["initial_source"])
            info["allowed_sources"] = [str(s) for s in info.get("allowed_sources", [])]
            self.zones[zid] = info
            self.current_assignment[zid] = info["initial_source"]
            neighbor_map[zid]  # Ensure every variable exists in neighbor_map

        self.binary_constraints = []
        for constraint in raw.get("binary_constraints", []):
            z1 = str(constraint["z1"])
            z2 = str(constraint["z2"])
            ctype = str(constraint.get("type", "neq"))
            reason = str(constraint.get("reason", ""))
            self.binary_constraints.append({
                "z1": z1,
                "z2": z2,
                "type": ctype,
                "reason": reason,
            })
            if ctype == "neq" and z1 != z2:
                if z2 not in neighbor_map[z1]:
                    neighbor_map[z1].append(z2)
                if z1 not in neighbor_map[z2]:
                    neighbor_map[z2].append(z1)

        self.neighbors = {zid: list(nbrs) for zid, nbrs in neighbor_map.items()}

    # ------------------------------------------------------------------
    # Fault & state management
    # ------------------------------------------------------------------

    def inject_fault(self, source_id: str) -> None:
        """Mark a power source as faulted (unavailable for all zones)."""
        sid = str(source_id)
        if sid not in self.sources:
            raise KeyError(f"Unknown source_id: {sid}")
        self.sources[sid]["status"] = "faulted"

    def restore_source(self, source_id: str) -> None:
        """Restore a power source to its original status ('active' or 'standby')."""
        sid = str(source_id)
        if sid not in self.sources:
            raise KeyError(f"Unknown source_id: {sid}")
        self.sources[sid]["status"] = self.original_source_status[sid]

    def reset_grid(self) -> None:
        """Restore all sources and reset assignments to initial_source."""
        for sid, orig_status in self.original_source_status.items():
            self.sources[sid]["status"] = orig_status
        self.current_assignment = {
            zid: zinfo["initial_source"] for zid, zinfo in self.zones.items()
        }

    # ------------------------------------------------------------------
    # CSP accessors
    # ------------------------------------------------------------------

    def get_variables(self) -> list[str]:
        """Return the ordered list of all zone variable IDs."""
        return list(self.zones.keys())

    def get_active_domains(self) -> dict[str, list[str]]:
        """Return valid, non-faulted allowed sources for each zone."""
        domains: dict[str, list[str]] = {}
        for zid, zinfo in self.zones.items():
            domains[zid] = [
                sid
                for sid in zinfo["allowed_sources"]
                if sid in self.sources and self.sources[sid]["status"] != "faulted"
            ]
        return domains

    def get_neighbors(self, zone_id: str) -> list[str]:
        """Return binary-constraint neighbors of the given zone."""
        return list(self.neighbors.get(str(zone_id), []))

    def get_current_assignment(self) -> dict[str, str]:
        """Return a copy of the current live grid assignment {zone_id: source_id}."""
        return dict(self.current_assignment)

    # ------------------------------------------------------------------
    # Constraint checking (Backtracking, FC, AC-3, MRV, LCV)
    # ------------------------------------------------------------------

    def get_remaining_capacity(
        self, source_id: str, partial_assignment: dict[str, str]
    ) -> float:
        """Compute remaining MW capacity on source_id given a partial assignment."""
        sid = str(source_id)
        if sid not in self.sources:
            return 0.0
        used = sum(
            self.zones[zid]["load_mw"]
            for zid, assigned_src in partial_assignment.items()
            if assigned_src == sid and zid in self.zones
        )
        return round(self.sources[sid]["capacity_mw"] - used, 6)

    def is_consistent(
        self, zone_id: str, source_id: str, partial_assignment: dict[str, str]
    ) -> bool:
        """Check whether assigning zone_id = source_id is consistent with partial_assignment."""
        zid = str(zone_id)
        sid = str(source_id)

        if zid not in self.zones or sid not in self.sources:
            return False

        # Unary checks: source must not be faulted and must be allowed for this zone
        if self.sources[sid]["status"] == "faulted":
            return False
        if sid not in self.zones[zid]["allowed_sources"]:
            return False

        # Binary 'neq' checks against already assigned neighbors
        for nbr in self.neighbors.get(zid, []):
            if nbr in partial_assignment and partial_assignment[nbr] == sid:
                return False

        # Global capacity check (exclude zid if already present in partial_assignment)
        used_by_others = sum(
            self.zones[other_z]["load_mw"]
            for other_z, assigned_src in partial_assignment.items()
            if other_z != zid and assigned_src == sid and other_z in self.zones
        )
        projected_load = used_by_others + self.zones[zid]["load_mw"]
        return projected_load <= self.sources[sid]["capacity_mw"] + 1e-9

    # ------------------------------------------------------------------
    # Conflict evaluation (Min-Conflicts & validation)
    # ------------------------------------------------------------------

    def count_conflicts(
        self, zone_id: str, candidate_source: str, full_assignment: dict[str, str]
    ) -> int:
        """Count unary, binary, and capacity conflicts if zone_id uses candidate_source."""
        zid = str(zone_id)
        sid = str(candidate_source)
        if zid not in self.zones:
            return 1

        conflicts = 0

        # 1. Unary constraints
        if sid not in self.sources or self.sources[sid]["status"] == "faulted":
            conflicts += 1
        if sid not in self.zones[zid]["allowed_sources"]:
            conflicts += 1

        # 2. Binary 'neq' constraints
        for nbr in self.neighbors.get(zid, []):
            if full_assignment.get(nbr) == sid:
                conflicts += 1

        # 3. Capacity constraint on candidate_source
        if sid in self.sources:
            used_by_others = sum(
                self.zones[other_z]["load_mw"]
                for other_z, assigned_src in full_assignment.items()
                if other_z != zid and assigned_src == sid and other_z in self.zones
            )
            projected_load = used_by_others + self.zones[zid]["load_mw"]
            if projected_load > self.sources[sid]["capacity_mw"] + 1e-9:
                conflicts += 1

        return conflicts

    def get_conflicted_variables(self, full_assignment: dict[str, str]) -> list[str]:
        """Return all zones that are unassigned or currently have >= 1 conflict."""
        conflicted: list[str] = []
        for zid in self.zones:
            if zid not in full_assignment:
                conflicted.append(zid)
            elif self.count_conflicts(zid, full_assignment[zid], full_assignment) > 0:
                conflicted.append(zid)
        return conflicted

    def total_conflicts(self, full_assignment: dict[str, str]) -> int:
        """Return total constraint violations across the entire assignment.

        Returns 0 if and only if the assignment is complete, all unary and
        binary constraints are satisfied, and no source exceeds capacity_mw.
        """
        conflicts = 0

        # Unassigned and unary violations
        for zid, zinfo in self.zones.items():
            if zid not in full_assignment:
                conflicts += 1
                continue
            sid = str(full_assignment[zid])
            if sid not in self.sources or self.sources[sid]["status"] == "faulted":
                conflicts += 1
            if sid not in zinfo["allowed_sources"]:
                conflicts += 1

        # Binary constraint violations (each edge counted once)
        for constraint in self.binary_constraints:
            if constraint["type"] != "neq":
                continue
            z1 = constraint["z1"]
            z2 = constraint["z2"]
            if z1 in full_assignment and z2 in full_assignment:
                if full_assignment[z1] == full_assignment[z2]:
                    conflicts += 1

        # Global capacity violations (one per overloaded source)
        source_used: dict[str, float] = defaultdict(float)
        for zid, sid in full_assignment.items():
            if zid in self.zones:
                source_used[str(sid)] += self.zones[zid]["load_mw"]

        for sid, sinfo in self.sources.items():
            if source_used[sid] > sinfo["capacity_mw"] + 1e-9:
                conflicts += 1

        return conflicts

    # ------------------------------------------------------------------
    # Post-solution metrics
    # ------------------------------------------------------------------

    def compute_source_loads(self, assignment: dict[str, str]) -> dict[str, dict]:
        """Return per-source load, capacity, utilization percentage, and status."""
        used_map: dict[str, float] = {sid: 0.0 for sid in self.sources}
        for zid, sid in assignment.items():
            if zid in self.zones and str(sid) in used_map:
                used_map[str(sid)] += self.zones[zid]["load_mw"]

        loads: dict[str, dict] = {}
        for sid, sinfo in self.sources.items():
            used = round(used_map[sid], 2)
            cap = round(sinfo["capacity_mw"], 2)
            util = round((used / cap) * 100.0, 2) if cap > 0 else 0.0
            status = sinfo["status"]
            # Reflect standby backup generator activation when carrying load
            if status == "standby" and used > 0.0:
                status = "active"
            loads[sid] = {
                "used_mw": used,
                "capacity_mw": cap,
                "utilization_pct": util,
                "status": status,
            }
        return loads

    def count_switch_changes(self, assignment: dict[str, str]) -> int:
        """Count how many zones switched away from their initial_source."""
        return sum(
            1
            for zid, zinfo in self.zones.items()
            if assignment.get(zid) != zinfo["initial_source"]
        )
