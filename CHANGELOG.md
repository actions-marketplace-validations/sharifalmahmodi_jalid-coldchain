# Changelog

## 0.8.0 — 2026-12-30

- Strict JSON text doors: one strict decoder
  (`jalid.request.decode_json_text`) for CLI plan/gate/network files, API
  bodies, Overpass exports and SDK responses, underneath the 0.4.0
  request contract. Before, plain `json.loads` was last-wins on
  duplicate object keys and accepted the non-standard constants
  NaN/Infinity: `"demand": 300, "demand": 10` planned 10 doses and
  exited 0, a duplicate-key API plan returned 201, duplicate/NaN job
  bodies were enqueued (202), a NaN Overpass latitude counted as a
  facility beyond every hub, the SDK silently last-won a duplicate-key
  response, and oversized integer literals (5000 digits) and deeply
  nested JSON crashed the CLI with unnamed `ValueError`/`RecursionError`.
  Now all of these — plus float-overflow literals such as `1e999` and
  invalid UTF-8 — are refused by name: CLI exit 3 (including `network`,
  which previously tracebacked on a missing/undecodable file), API
  HTTP 400 with zero writes (plans/jobs/audit unchanged), SDK raises;
  the SDK also refuses to send NaN/Infinity payloads. Gate thresholds
  are validated too: non-finite, negative, boolean or fractional-count
  thresholds are refused before planning — before, NaN thresholds made
  every comparison False and a 100% -> 3.33% coverage collapse printed
  `gate PASS` (exit 0), infinite thresholds silently disabled checks,
  and a negative threshold failed identical requests. Declared breaking
  changes: last-wins duplicate keys, NaN/Infinity literals and
  infinite/negative gate thresholds now fail closed; disable a gate
  check with a large finite allowance instead. Valid payloads decode to
  the identical dict — control plan byte-identical to its 0.7.0
  recording (stdout + Arabic manifest sha256 in the benchmark).
  Benchmark: `scripts/text_door_benchmark.py`, `docs/text-door.json`
  (legacy measured live on 0.7.0; bars B1-B5). Residual: quantities
  remain unbounded above and structurally malformed Overpass elements
  still raise unnamed. Headline benchmark unchanged, declared not
  re-run. 37 tests.

## 0.7.0 — 2026-12-29

- Route-duration invariant: every returned route now respects
  `MAX_ROUTE_HOURS` (10.5 h driver-day / cold-box planning limit). Before,
  two operators bypassed the limit every other operator enforces: relocate
  checked capacity only, and Clarke–Wright vehicle assignment never
  duration-checked the assigned route (a never-merged far singleton could
  be dispatched on a round trip over the limit). Measured first on 0.6.0
  over 60 seeded synthetic dispatch days: 11 of 239 routes over 10.5 h in
  9 plans, worst 14.85 h. Now relocate refuses moves that push the target
  route over the limit, and Clarke–Wright trims an over-limit assigned
  route (dropping the stop whose removal saves the most duration; a
  dropped stop that fits alone requeues for another vehicle, one that
  does not fit even alone stays unassigned; an emptied sequence no longer
  consumes the vehicle). Same sweep after: 0 violating routes, worst
  10.5 h. Declared loss: planned doses 448,467 -> 444,573 (-3,894,
  -0.87% — doses previously counted on infeasible over-limit routes),
  unassigned 810 -> 813, km 72,125.5 -> 71,115.4. `plan_to_dict` routes
  gain additive `duration_hours`; the Arabic manifest prints route
  duration. Benchmark: `scripts/route_duration_benchmark.py`,
  `docs/route-duration.json` (legacy measured live on 0.6.0). Headline
  benchmark unchanged, declared not re-run; its plans may shift slightly
  where relocate/CW previously exploited over-limit routes. 31 tests.

## 0.6.0 — 2026-12-27

- CI dispatch gate: `jalid gate --baseline --candidate` plans both
  requests with the same planner and fails (exit 1, violations named)
  when planned coverage or far-band coverage drops >2pp, unassigned
  facilities increase, or km per planned dose rises >10% (all
  configurable; `--format json`; uninterpretable input refused exit 3).
  Composite `action.yml`; CI runs the shipped action on a passing pair
  and asserts a regressed pair fails. Before: no gate subcommand, no
  action, `jalid plan` exited 0 planning 900/2,500 doses with 4
  unassigned on the regressed fixture (measured live on 0.5.0).
  Benchmark: `scripts/ci_gate_benchmark.py`, `docs/ci-gate.json`,
  fixtures `examples/ci-gate/`. Policy gate over planned metrics;
  headline benchmark unchanged, not re-run. 28 tests.

## 0.5.0 — 2026-12-26

- Job/HTTP integrity: atomic job claiming under a store lock (10 threads
  draining 30 jobs: 31 claims + 4 errors before, 30/30 unique + 0 after),
  terminal done/failed states immutable, worker fails unexpected planning
  errors by name instead of leaving jobs `running`, `JALID_API_TOKEN` now
  guards `/stats` and `/api/plans/<id>` (was POST-only), query-string
  routing, 5MB body cap (413), constant-time token compare, security
  headers. Benchmark: `scripts/job_integrity_benchmark.py`,
  `docs/job-integrity.json` (legacy measured live on 0.4.0). Headline
  planning benchmark unchanged; integrity only.

## 0.4.0 — 2026-12-25

- Request contract: one strict parser (`jalid.request.parse_plan_request`)
  for API, CLI and worker. Before, each door parsed the dispatch-day JSON
  itself: CLI/worker silently dropped `coldbox_k` and `seed` (same payload,
  different plan), fractional/string/boolean quantities were coerced,
  empty or typo'd `hourly_temps` silently defaulted to 26 °C, short temp
  lists and unknown hubs crashed unnamed, and NaN temperatures made
  degree-hours accumulate nothing — a heat-refused 16-stop day planned
  1,600 doses instead of 1,400. Now every uninterpretable request is
  refused by name (API HTTP 400, CLI exit 3, worker job `failed` with the
  reason instead of stuck `running`); valid payloads plan identically.
  Benchmark: `scripts/request_contract_benchmark.py`,
  `docs/request-contract.json` (legacy = labelled 0.3.0 reproduction).
  Headline benchmark/model unchanged; parser only.

## 0.3.0 — 2026-12-24

- Identity/input contract: `validate_inputs` refuses duplicate
  facility/lot/vehicle ids, empty ids, negative or non-finite
  demand/doses/capacity/expiry/thermal budget, out-of-range coordinates
  and non-positive coldbox_k, in JALID and both classical baselines;
  the API returns HTTP 400. Before, a duplicate lot_id silently
  discarded one lot record (400 of 800 doses planned) and negative
  demand / NaN coordinates were accepted and quietly dropped.
  Benchmark: `scripts/identity_benchmark.py`,
  `docs/identity-contract.json`. Valid days plan identically;
  headline benchmark unchanged.

## 0.2.0 — 2026-12-23
- Thermal fidelity fix: `degree_hours` now integrates Newton's law
  dT/dt = k(T_amb(t) - T) exactly per ambient segment (analytic step and
  8C-crossing integral). The pre-0.2.0 form applied the constant-ambient
  closed form at the instantaneous ambient, under-counting damage by
  0.60 degree-hours MAE and flipping survival classification on 3.5% of
  trip x budget cells over 56,700 trips on real hourly ambient
  (docs/thermal-fidelity.json, scripts/thermal_benchmark.py).
- Held-out benchmark re-run under corrected physics: JALID usable
  89.8% (was 90.7%), worst-band 78.6%; baselines moved similarly,
  ordering unchanged. 17 tests (2 new thermal regression tests).

## 0.1.0 — 2026-12-20
- First release: JALID joint lot/route/departure optimiser with multi-start
  portfolio and expected-objective local search; adapted Clarke–Wright and
  harmonic-hybrid temperature forecast; HTTP API + Arabic RTL console,
  worker queue, SQLite store with audit log, CLI, Python SDK, Arabic driver
  manifests, Docker Compose deployment.
- Benchmark on real OpenStreetMap Yemen facilities (4,009) and Open-Meteo
  hourly temperatures, held-out test seeds, with ablations. Simulation
  evidence only; no pilot yet.
