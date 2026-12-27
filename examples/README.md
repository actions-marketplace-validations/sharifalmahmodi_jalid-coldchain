# Examples

- `plan_day.py` — plan one dispatch day in-process with the SDK objects and
  print the Arabic driver manifest. Run: `python examples/plan_day.py`
- `api_client.py` — call a running server (`jalid serve`) via the SDK client.
- `ci-gate/` — baseline / passing / regressed dispatch requests for
  `jalid gate` (0.6.0); the regressed fixture (one 900-dose vehicle)
  must fail the gate.
