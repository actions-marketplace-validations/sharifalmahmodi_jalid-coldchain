# CLI and API reference

## CLI
- `jalid demo [--hub Sanaa] [--seed 42]` — synthetic demo day, Arabic manifest.
- `jalid plan request.json` — plan from a JSON request (hub, facilities,
  lots, vehicles, hourly_temps); JSON plan to stdout, Arabic manifest to stderr.
- `jalid network facilities.json` — summarise an Overpass export by hub/band
  (undecodable export refused, exit 3).
- `jalid gate --baseline day.json --candidate day-v2.json` — fail (exit 1,
  violations named) when planned/far-band coverage, unassigned count or
  km per planned dose regress beyond the `--max-*` thresholds
  (defaults 2pp / 2pp / 0 / 10%); uninterpretable input or thresholds
  refused, exit 3.
- `jalid serve [--port 8471] [--db jalid.db]` — HTTP API + Arabic console.
- `jalid worker [--db jalid.db]` — process queued planning jobs.

## HTTP API
- `GET /health` → `{"status":"ok"}`
- `GET /stats` → store counts
- `GET /console` → Arabic RTL operations console
- `POST /api/plan` (auth) → `{plan_id, plan, manifest_ar}`
- `GET /api/plans/<id>` → stored plan payload
- `POST /api/jobs` (auth) → queue a planning job for the worker

Plan requests (API, CLI file, worker job) share one strict contract
(`jalid.request.parse_plan_request`, 0.4.0): whole-number doses/demand/
capacity, finite numeric coordinates/temperatures, `hourly_temps` exactly
24 values when supplied (absent = flat 26 °C), no unknown keys, known hub.
Violations are refused by name: HTTP 400, CLI exit 3, worker job `failed`
with the reason. `coldbox_k` and `seed` are honoured at every door.

JSON *text* is decoded strictly at every door first
(`jalid.request.decode_json_text`, 0.8.0): duplicate object keys,
non-standard constants (`NaN`, `Infinity`, `-Infinity`), float-overflow
literals (`1e999`), oversized integer literals and deeply nested JSON
are refused by name (CLI exit 3, HTTP 400 with zero writes, SDK raises)
instead of being silently last-wins/accepted. Gate thresholds must be
finite and non-negative (whole number for `--max-unassigned-increase`);
to disable a gate check, pass a large finite allowance.

## Python SDK
`from jalid import plan_jalid, Facility, Lot, Vehicle` for in-process use;
`from jalid.client import JalidClient` for the HTTP API; it refuses to
send NaN/Infinity payloads and raises on duplicate-key responses.
See `examples/`.
