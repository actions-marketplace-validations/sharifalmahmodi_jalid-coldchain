"""CI dispatch gate (0.6.0): fail a pipeline when a dispatch-config change
collapses planned coverage.

Before 0.6.0 Jalid had no gate subcommand and no GitHub Action, so a
fleet cut, shorter-dated lots or a hotter day that left most facilities
unassigned still exited 0 from `jalid plan` — the regression was visible
only to a human reading the manifest. `jalid gate` plans a baseline and a
candidate request with the same planner and compares planned coverage,
far-band coverage (the equity axis: remote facilities must not be the
ones silently dropped), unassigned count and km per planned dose.

This is a policy gate over planned metrics, not realised outcomes:
thresholds are the operator's choice, and passing does not prove field
performance. Requests are parsed by the same strict contract as the API,
CLI and worker; anything uninterpretable is refused by name.

0.8.0: thresholds themselves are validated. Before, a NaN threshold made
every comparison False, so ``--max-coverage-drop-pp nan`` printed
``gate PASS`` (exit 0) on a candidate collapsing coverage 100% -> 3.33%;
an infinite threshold silently disabled its check and a negative one
failed even identical requests. Non-finite, negative, boolean or
fractional-count thresholds are now refused by name (CLI exit 3) before
anything is planned. To disable a check, set a large finite allowance.
"""
from __future__ import annotations

import math

from .domain import InputContractError
from .jalid import JalidConfig, plan_jalid
from .request import parse_plan_request
from .routing import route_km


def plan_metrics(body) -> dict:
    """Plan one request body and return the gate's comparison metrics."""
    req = parse_plan_request(body)
    plan = plan_jalid(req.depot, req.hub, req.facilities, req.lots,
                      req.vehicles, req.ambient_at,
                      JalidConfig(seed=req.seed))
    demand = sum(f.demand for f in req.facilities)
    far_demand = sum(f.demand for f in req.facilities if f.band == "far")
    far_planned = sum(doses for route in plan.routes for stop in route.stops
                      if stop.facility.band == "far"
                      for _lot, doses in stop.allocations)
    planned = plan.planned_doses()
    km = sum(route_km(plan.depot, route) for route in plan.routes)
    return {
        "hub": req.hub,
        "demand": demand,
        "planned_doses": planned,
        "coverage_pct": round(100.0 * planned / demand, 2) if demand else 100.0,
        "far_demand": far_demand,
        "far_planned_doses": far_planned,
        "far_coverage_pct": (round(100.0 * far_planned / far_demand, 2)
                             if far_demand else None),
        "unassigned": len(plan.unassigned),
        "unassigned_ids": list(plan.unassigned),
        "km": round(km, 1),
        "km_per_1000_doses": round(1000.0 * km / planned, 2) if planned else None,
    }


def compare_requests(baseline_body, candidate_body, *,
                     max_coverage_drop_pp: float = 2.0,
                     max_far_coverage_drop_pp: float = 2.0,
                     max_unassigned_increase: int = 0,
                     max_km_per_dose_increase_pct: float = 10.0) -> dict:
    """Compare candidate against baseline; return metrics + violations."""
    for name, value in (("max_coverage_drop_pp", max_coverage_drop_pp),
                        ("max_far_coverage_drop_pp",
                         max_far_coverage_drop_pp),
                        ("max_km_per_dose_increase_pct",
                         max_km_per_dose_increase_pct)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or value < 0:
            raise InputContractError(
                f"gate threshold {name} must be a finite number >= 0, "
                f"got {value!r}")
    if isinstance(max_unassigned_increase, bool) \
            or not isinstance(max_unassigned_increase, (int, float)) \
            or not math.isfinite(max_unassigned_increase) \
            or int(max_unassigned_increase) != max_unassigned_increase \
            or max_unassigned_increase < 0:
        raise InputContractError(
            "gate threshold max_unassigned_increase must be a whole "
            f"number >= 0, got {max_unassigned_increase!r}")
    base = plan_metrics(baseline_body)
    cand = plan_metrics(candidate_body)
    violations = []
    drop = round(base["coverage_pct"] - cand["coverage_pct"], 2)
    if drop > max_coverage_drop_pp:
        violations.append(
            f"coverage dropped {drop}pp ({base['coverage_pct']}% -> "
            f"{cand['coverage_pct']}%), allowed {max_coverage_drop_pp}pp")
    if base["far_coverage_pct"] is not None and \
            cand["far_coverage_pct"] is not None:
        far_drop = round(base["far_coverage_pct"] - cand["far_coverage_pct"], 2)
        if far_drop > max_far_coverage_drop_pp:
            violations.append(
                f"far-band coverage dropped {far_drop}pp "
                f"({base['far_coverage_pct']}% -> {cand['far_coverage_pct']}%), "
                f"allowed {max_far_coverage_drop_pp}pp")
    increase = cand["unassigned"] - base["unassigned"]
    if increase > max_unassigned_increase:
        violations.append(
            f"unassigned facilities increased by {increase} "
            f"({base['unassigned']} -> {cand['unassigned']}: "
            f"{cand['unassigned_ids']}), allowed {max_unassigned_increase}")
    if base["km_per_1000_doses"] and cand["km_per_1000_doses"]:
        pct = round(100.0 * (cand["km_per_1000_doses"]
                             - base["km_per_1000_doses"])
                    / base["km_per_1000_doses"], 2)
        if pct > max_km_per_dose_increase_pct:
            violations.append(
                f"km per 1000 planned doses rose {pct}% "
                f"({base['km_per_1000_doses']} -> {cand['km_per_1000_doses']}), "
                f"allowed {max_km_per_dose_increase_pct}%")
    return {"baseline": base, "candidate": cand,
            "violations": violations, "passed": not violations}
