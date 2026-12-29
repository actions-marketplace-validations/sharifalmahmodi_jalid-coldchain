"""Route-duration invariant benchmark (0.7.0).

Pre-registered bars (written before the fix, 2026-12-29): MAX_ROUTE_HOURS
(10.5 h, the driver-day / cold-box planning limit in jalid.domain) is a hard
limit every construction operator checks -- greedy insertion, nearest
neighbour, Clarke-Wright merging, second-chance insertion, 2-opt and swaps
all refuse a route over it. The gap trips if the seeded sweep below finds
>= 5 routes over the limit with worst duration > 12 h in plans returned by
plan_jalid. After the fix the bar is 0 violating routes; any planned-dose
or km change vs the legacy numbers is reported, not hidden.

Sweep: 60 synthetic dispatch days (labelled synthetic; facility scatter
around Sanaa, modeled lots/fleet/ambient as in the code below), seeds
0..59, planner seed = day seed. Legacy = measured live on unmodified
0.6.0 with this exact sweep before the fix.
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from jalid.domain import Facility, Lot, Vehicle, haversine_km  # noqa: E402
from jalid.jalid import JalidConfig, plan_jalid  # noqa: E402
from jalid.routing import route_duration, route_km  # noqa: E402
from jalid.simulator import band_of  # noqa: E402

DEPOT = (15.3694, 44.1910)
LIMIT_H = 10.5

LEGACY_0_6_0 = {"plans": 60, "routes": 239, "violating_routes": 11,
                "plans_with_violation": 9, "worst_duration_hours": 14.85,
                "planned_doses": 448467, "demand": 819622,
                "unassigned": 810, "km": 72125.5, "partial_stops": 21}


def sweep() -> dict:
    m = dict(plans=0, routes=0, violating_routes=0, plans_with_violation=0,
             worst_duration_hours=0.0, planned_doses=0, demand=0,
             unassigned=0, km=0.0, partial_stops=0)
    for seed in range(60):
        rng = random.Random(1000 + seed)
        facs = []
        for i in range(rng.choice([16, 24, 32, 40])):
            lat = DEPOT[0] + rng.uniform(-1.1, 1.1)
            lon = DEPOT[1] + rng.uniform(-1.1, 1.1)
            facs.append(Facility(
                f"F{i}", "x", "clinic", lat, lon, rng.randint(100, 900),
                band_of(haversine_km(DEPOT, (lat, lon)))))
        lots = [Lot("L-short", 3000, 14.0, 3.0), Lot("L-mid", 8000, 120.0, 6.0),
                Lot("L-long", 12000, 720.0, 10.0)]
        vehs = [Vehicle(f"V{j}", rng.choice([3000, 4500, 5500]),
                        coldbox_k=rng.choice([0.035, 0.045, 0.055]))
                for j in range(rng.choice([3, 4, 5]))]
        temps = [24 + 7 * max(0.0, 1 - abs(h - 14) / 8) for h in range(24)]
        plan = plan_jalid(DEPOT, "Sanaa", facs, lots, vehs,
                          lambda h: temps[int(h) % 24],
                          JalidConfig(seed=seed))
        m["plans"] += 1
        m["planned_doses"] += plan.planned_doses()
        m["demand"] += sum(f.demand for f in facs)
        m["unassigned"] += len(plan.unassigned)
        bad = False
        for route in plan.routes:
            m["routes"] += 1
            dur = route_duration(DEPOT, route)
            m["km"] += route_km(DEPOT, route)
            m["worst_duration_hours"] = max(m["worst_duration_hours"], dur)
            if dur > LIMIT_H + 1e-9:
                m["violating_routes"] += 1
                bad = True
            for stop in route.stops:
                if stop.doses < stop.facility.demand:
                    m["partial_stops"] += 1
        m["plans_with_violation"] += bad
    m["worst_duration_hours"] = round(m["worst_duration_hours"], 2)
    m["km"] = round(m["km"], 1)
    return m


def main():
    current = sweep()
    out = {
        "limit_hours": LIMIT_H,
        "sweep": "60 synthetic dispatch days, seeds 0..59 (see docstring)",
        "legacy_0_6_0_measured_live": LEGACY_0_6_0,
        "current": current,
        "planned_doses_delta_vs_legacy":
            current["planned_doses"] - LEGACY_0_6_0["planned_doses"],
        "km_delta_vs_legacy": round(current["km"] - LEGACY_0_6_0["km"], 1),
        "residual": "duration is the deterministic planning duration "
                    "(road-factor distance at modeled speed + service "
                    "time); realised days with closures can still run "
                    "longer -- the limit constrains the plan, it does "
                    "not guarantee the day",
    }
    (ROOT / "docs" / "route-duration.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
