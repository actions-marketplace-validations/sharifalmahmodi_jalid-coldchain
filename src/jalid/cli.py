"""Command-line interface: jalid demo|plan|gate|serve|worker|network."""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from .jalid import plan_jalid
from .network import network_summary, parse_overpass
from .report import arabic_manifest, plan_to_dict
from .simulator import HUBS, evaluate, make_episode


def _demo(hub: str, seed: int) -> int:
    """Self-contained demo on a small synthetic day (labelled as such)."""
    rng = random.Random(seed)
    depot = HUBS[hub]
    facilities = []
    from .domain import Facility, Lot, Vehicle
    from .simulator import band_of
    from .domain import haversine_km
    for i in range(24):
        lat = depot[0] + rng.uniform(-0.7, 0.7)
        lon = depot[1] + rng.uniform(-0.7, 0.7)
        kind = rng.choice(["hospital", "clinic", "clinic", "pharmacy"])
        facilities.append(Facility(f"F{i}", f"منشأة {i}", kind, lat, lon,
                                   rng.randint(150, 900),
                                   band_of(haversine_km(depot, (lat, lon)))))
    lots = [Lot("L-short", 2500, 14.0, 3.0), Lot("L-mid", 5000, 120.0, 6.0),
            Lot("L-long", 6000, 720.0, 10.0)]
    vehicles = [Vehicle(f"V{j}", 5500) for j in range(4)]
    temps = [24 + 7 * max(0.0, 1 - abs(h - 14) / 8) for h in range(24)]
    plan = plan_jalid(depot, hub, facilities, lots, vehicles,
                      lambda h: temps[int(h) % 24])
    print(arabic_manifest(plan))
    print("\n[demo day is synthetic; benchmark numbers come from real "
          "OSM facilities + Open-Meteo temperatures]")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jalid", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo"); d.add_argument("--hub", default="Sanaa", choices=sorted(HUBS))
    d.add_argument("--seed", type=int, default=42)
    n = sub.add_parser("network"); n.add_argument("overpass_json")
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8471)
    s.add_argument("--db", default="jalid.db")
    w = sub.add_parser("worker"); w.add_argument("--db", default="jalid.db")
    p = sub.add_parser("plan"); p.add_argument("request_json")
    g = sub.add_parser("gate", help="fail (exit 1) when a candidate dispatch "
                       "request regresses planned coverage vs a baseline")
    g.add_argument("--baseline", required=True)
    g.add_argument("--candidate", required=True)
    g.add_argument("--max-coverage-drop-pp", type=float, default=2.0)
    g.add_argument("--max-far-coverage-drop-pp", type=float, default=2.0)
    g.add_argument("--max-unassigned-increase", type=int, default=0)
    g.add_argument("--max-km-per-dose-increase-pct", type=float, default=10.0)
    g.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args(argv)
    if args.cmd == "demo":
        return _demo(args.hub, args.seed)
    if args.cmd == "network":
        from .domain import InputContractError
        try:
            summary = network_summary(parse_overpass(args.overpass_json))
        except (OSError, InputContractError) as exc:
            print(f"network refused: {exc}", file=sys.stderr)
            return 3
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "serve":
        from .server import serve
        serve(port=args.port, db=args.db)
        return 0
    if args.cmd == "worker":
        from .worker import run_forever
        run_forever(args.db)
        return 0
    if args.cmd == "plan":
        from .domain import InputContractError
        from .jalid import JalidConfig
        from .request import decode_json_text, parse_plan_request
        try:
            body = decode_json_text(Path(args.request_json).read_bytes())
            req = parse_plan_request(body)
        except (OSError, InputContractError) as exc:
            print(f"request refused: {exc}", file=sys.stderr)
            return 3
        plan = plan_jalid(req.depot, req.hub, req.facilities, req.lots,
                          req.vehicles, req.ambient_at,
                          JalidConfig(seed=req.seed))
        print(json.dumps(plan_to_dict(plan), ensure_ascii=False, indent=2))
        print(arabic_manifest(plan), file=sys.stderr)
        return 0
    if args.cmd == "gate":
        from .domain import InputContractError
        from .gate import compare_requests
        from .request import decode_json_text
        try:
            baseline = decode_json_text(Path(args.baseline).read_bytes())
            candidate = decode_json_text(Path(args.candidate).read_bytes())
            result = compare_requests(
                baseline, candidate,
                max_coverage_drop_pp=args.max_coverage_drop_pp,
                max_far_coverage_drop_pp=args.max_far_coverage_drop_pp,
                max_unassigned_increase=args.max_unassigned_increase,
                max_km_per_dose_increase_pct=args.max_km_per_dose_increase_pct)
        except (OSError, InputContractError) as exc:
            print(f"gate refused: {exc}", file=sys.stderr)
            return 3
        if args.format == "json":
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            b, c = result["baseline"], result["candidate"]
            print(f"coverage {b['coverage_pct']}% -> {c['coverage_pct']}% | "
                  f"far-band {b['far_coverage_pct']}% -> "
                  f"{c['far_coverage_pct']}% | unassigned "
                  f"{b['unassigned']} -> {c['unassigned']} | km/1000 doses "
                  f"{b['km_per_1000_doses']} -> {c['km_per_1000_doses']}")
            for v in result["violations"]:
                print(f"FAIL: {v}")
            print("gate PASS" if result["passed"] else "gate FAIL")
        return 0 if result["passed"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
