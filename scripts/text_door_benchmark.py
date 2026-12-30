"""Strict JSON text-door benchmark (0.8.0).

Pre-registered bars (written before the fix, 2026-12-30). The 0.4.0
request contract validates the *parsed* dict, but every door decoded JSON
text with plain ``json.loads`` first -- which is last-wins on duplicate
object keys and accepts the non-standard constants NaN/Infinity. So a
request file carrying ``"demand": 300, "demand": 10`` planned 10 doses
and exited 0 (the 300 was silently discarded), an API job body with a
duplicate key or ``"seed": NaN`` was enqueued (202) and only failed
later in the worker, an Overpass export with a NaN latitude was counted
as a facility "beyond" every hub, and the SDK accepted a response whose
duplicate ``planned_doses`` keys disagreed. Separately, gate thresholds
were never validated: ``--max-coverage-drop-pp nan`` (and friends) made
every comparison False, so a candidate collapsing coverage 100% -> 3.33%
printed ``gate PASS`` and exited 0. Oversized integer literals and
deeply nested JSON crashed the CLI with unnamed tracebacks.

Bars (all must be true after the fix; B5 is the control bar):
  B1 duplicate JSON object keys are refused by name at every text door
     (CLI plan/gate/network exit 3, API plan/jobs HTTP 400, SDK response
     decode raises) -- never planned/enqueued/counted last-wins.
  B2 non-standard constants (NaN/Infinity/-Infinity), float-overflow
     literals (1e999), oversized integer literals and deeply nested JSON
     are refused by name (exit 3 / HTTP 400), never silently accepted
     and never an unnamed crash.
  B3 gate thresholds that are non-finite or negative are refused by name
     (CLI exit 3; compare_requests raises) -- a regression can never
     PASS through a NaN threshold.
  B4 zero writes on refusal: refused API calls leave plans/jobs/audit
     counts unchanged; refused CLI calls print no plan/gate verdict.
  B5 controls unchanged: a valid request plans byte-identically to the
     0.7.0 recording (stdout + Arabic manifest sha256 below), valid gate
     pass/fail exits, valid Overpass summary and valid API plan are
     exactly as before.

Legacy = measured live on unmodified 0.7.0 with this script before the
fix (2026-12-30); see LEGACY_0_7_0. Headline planning benchmark is not
re-run: valid payloads decode to the identical dict, so plans cannot
change; only previously-silent reinterpretations become refusals.
"""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
os.environ.pop("JALID_API_TOKEN", None)  # local door probe, no auth in play

from jalid.cli import main as cli_main  # noqa: E402
from jalid.client import JalidClient  # noqa: E402
from jalid.gate import compare_requests  # noqa: E402
from jalid.server import make_handler  # noqa: E402
from jalid.store import Store  # noqa: E402

VALID = {"hub": "Sanaa",
         "facilities": [{"id": "F1", "name": "Clinic", "kind": "clinic",
                         "lat": 15.42, "lon": 44.24, "demand": 300}],
         "lots": [{"lot_id": "L1", "doses": 1000, "expiry_hours": 72.0,
                   "thermal_budget": 3.0}],
         "vehicles": [{"vid": "V1", "capacity": 1500}],
         "hourly_temps": [26.0] * 24, "seed": 7}
VALID_TEXT = json.dumps(VALID)
DUP_DEMAND_TEXT = VALID_TEXT.replace('"demand": 300',
                                     '"demand": 300, "demand": 10')
REGRESSED = json.loads(VALID_TEXT)
REGRESSED["vehicles"] = [{"vid": "V1", "capacity": 10}]
OVERPASS_VALID = json.dumps({"elements": [
    {"id": 1, "lat": 15.4, "lon": 44.2,
     "tags": {"amenity": "clinic", "name": "A"}},
    {"id": 2, "lat": 12.8, "lon": 45.0,
     "tags": {"amenity": "hospital", "name": "B"}}]})
OVERPASS_DUP = ('{"elements":[{"id":1,"id":2,"lat":15.4,"lon":44.2,'
                '"tags":{"amenity":"clinic","name":"A"}}]}')
OVERPASS_NAN = ('{"elements":[{"id":3,"lat":NaN,"lon":44.2,'
                '"tags":{"amenity":"hospital"}}]}')

# Measured live on unmodified 0.7.0 with this script, 2026-12-30, before
# the fix: B1-B4 false, B5 true.
LEGACY_0_7_0 = {
    "dup_cli_plan": {"exit": 0, "planned_doses": 10,
                     "note": "demand 300 silently discarded for 10"},
    "dup_cli_gate_exit": 1,
    "dup_cli_network_exit": 0,
    "dup_api_plan": {"status": 201, "planned_doses": 10},
    "dup_api_jobs_status": 202,
    "nan_api_jobs_status": 202,
    "nan_cli_network": {"exit": 0, "counted_as": "beyond every hub"},
    "dup_sdk_response_returned": {"planned_doses": 10},
    "gate_nan_thresholds": {"exit": 0, "verdict": "gate PASS",
                            "coverage": "100.0% -> 3.33%"},
    "compare_inf_thresholds_passed": True,
    "compare_negative_threshold_violation":
        "unassigned facilities increased by 0 (0 -> 0), allowed -1",
    "huge_int_cli": "raised ValueError (4300-digit limit), no exit code",
    "deep_nesting_cli": "raised RecursionError, no exit code",
    "api_stats_after_refusals": {"facilities": 0, "plans": 1, "jobs": 2,
                                 "audit_events": 1},
    "bars": {"B1": False, "B2": False, "B3": False, "B4": False,
             "B5": True},
}
CONTROL_STDOUT_SHA256 = \
    "64853c388a9730802452418fd12b5b99a718ec96e07d9b14d8c8d5ad655fe01f"
CONTROL_STDERR_SHA256 = \
    "54349d72d99c50f8aa26798366ae95776a1f4af10da4b68b1a316913d3d2c90b"


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(argv)
        return {"exit": code, "stdout": out.getvalue(),
                "stderr": err.getvalue()}
    except Exception as exc:  # unnamed crash on legacy code paths
        return {"exit": None, "stdout": out.getvalue(),
                "stderr": err.getvalue(),
                "raised": f"{type(exc).__name__}: {exc}"[:160]}


def post(base, path, raw: bytes):
    req = urllib.request.Request(base + path, data=raw, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:  # dropped connection on legacy crash paths
        return None, f"{type(exc).__name__}: {exc}"[:160]


def probe() -> dict:
    r = {}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        valid_f = td / "valid.json"; valid_f.write_text(VALID_TEXT)
        dup_f = td / "dup.json"; dup_f.write_text(DUP_DEMAND_TEXT)
        reg_f = td / "regressed.json"; reg_f.write_text(json.dumps(REGRESSED))
        ov_f = td / "ov.json"; ov_f.write_text(OVERPASS_VALID)
        ov_dup = td / "ov_dup.json"; ov_dup.write_text(OVERPASS_DUP)
        ov_nan = td / "ov_nan.json"; ov_nan.write_text(OVERPASS_NAN)

        # --- B5 controls first (valid doors) ---
        ctl = run_cli(["plan", str(valid_f)])
        r["control_plan_exit"] = ctl["exit"]
        r["control_plan_planned"] = (json.loads(ctl["stdout"])["planned_doses"]
                                     if ctl["exit"] == 0 else None)
        r["control_stdout_sha256"] = hashlib.sha256(
            ctl["stdout"].encode()).hexdigest()
        r["control_stderr_sha256"] = hashlib.sha256(
            ctl["stderr"].encode()).hexdigest()
        r["control_gate_pass_exit"] = run_cli(
            ["gate", "--baseline", str(valid_f),
             "--candidate", str(valid_f)])["exit"]
        r["control_gate_fail_exit"] = run_cli(
            ["gate", "--baseline", str(valid_f),
             "--candidate", str(reg_f)])["exit"]
        ov = run_cli(["network", str(ov_f)])
        r["control_network_exit"] = ov["exit"]
        r["control_network"] = (json.loads(ov["stdout"])
                                if ov["exit"] == 0 else ov["stderr"][:160])

        # --- B1 duplicate keys at CLI doors ---
        d = run_cli(["plan", str(dup_f)])
        r["dup_cli_plan"] = {"exit": d["exit"],
                             "planned": (json.loads(d["stdout"])["planned_doses"]
                                         if d["exit"] == 0 else None),
                             "stdout_empty": d["stdout"] == "",
                             "stderr": d["stderr"].strip()[:200],
                             "raised": d.get("raised")}
        g = run_cli(["gate", "--baseline", str(valid_f),
                     "--candidate", str(dup_f)])
        r["dup_cli_gate"] = {"exit": g["exit"],
                             "stdout_empty": g["stdout"] == "",
                             "stderr": g["stderr"].strip()[:200],
                             "raised": g.get("raised")}
        n = run_cli(["network", str(ov_dup)])
        r["dup_cli_network"] = {"exit": n["exit"],
                                "stdout": n["stdout"].strip()[:200],
                                "stderr": n["stderr"].strip()[:200],
                                "raised": n.get("raised")}

        # --- B2 constants / overflow / oversized / nesting (CLI) ---
        cases = {
            "nan_demand": VALID_TEXT.replace('"demand": 300',
                                             '"demand": NaN'),
            "inf_expiry": VALID_TEXT.replace('"expiry_hours": 72.0',
                                             '"expiry_hours": Infinity'),
            "overflow_temp": VALID_TEXT.replace("26.0", "1e999", 1),
            "huge_int": VALID_TEXT.replace('"demand": 300',
                                           '"demand": ' + "9" * 5000),
            "deep_nesting": "[" * 200000 + "]" * 200000,
        }
        r["cli_bad_json"] = {}
        for name, text in cases.items():
            f = td / f"{name}.json"; f.write_text(text)
            res = run_cli(["plan", str(f)])
            r["cli_bad_json"][name] = {
                "exit": res["exit"], "stdout_empty": res["stdout"] == "",
                "stderr": res["stderr"].strip()[:200],
                "raised": res.get("raised")}
        n = run_cli(["network", str(ov_nan)])
        r["nan_cli_network"] = {"exit": n["exit"],
                                "stdout": n["stdout"].strip()[:300],
                                "stderr": n["stderr"].strip()[:200],
                                "raised": n.get("raised")}

        # --- B3 gate thresholds ---
        nan_gate = run_cli(["gate", "--baseline", str(valid_f),
                            "--candidate", str(reg_f),
                            "--max-coverage-drop-pp", "nan",
                            "--max-far-coverage-drop-pp", "nan",
                            "--max-km-per-dose-increase-pct", "nan"])
        r["gate_nan_thresholds"] = {"exit": nan_gate["exit"],
                                    "stdout": nan_gate["stdout"].strip()[:200],
                                    "stderr": nan_gate["stderr"].strip()[:200],
                                    "raised": nan_gate.get("raised")}
        r["compare_bad_thresholds"] = {}
        for name, kwargs in {
                "nan": {"max_coverage_drop_pp": float("nan")},
                "inf": {"max_coverage_drop_pp": float("inf"),
                        "max_far_coverage_drop_pp": float("inf"),
                        "max_km_per_dose_increase_pct": float("inf")},
                "negative": {"max_unassigned_increase": -1},
                "bool": {"max_coverage_drop_pp": True}}.items():
            try:
                res = compare_requests(VALID, REGRESSED, **kwargs)
                r["compare_bad_thresholds"][name] = {
                    "passed": res["passed"], "violations": res["violations"]}
            except Exception as exc:
                r["compare_bad_thresholds"][name] = {
                    "raised": f"{type(exc).__name__}: {exc}"[:200]}

        # --- B1/B2/B4 API doors + zero writes, B5 valid API plan ---
        store = Store(td / "api.db")
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            before = store.stats()
            code, body = post(base, "/api/plan", DUP_DEMAND_TEXT.encode())
            r["dup_api_plan"] = {"status": code, "body": body[:200]}
            code, body = post(base, "/api/jobs",
                              b'{"kind": "plan", "kind": "plan", '
                              + VALID_TEXT[1:].encode())
            r["dup_api_jobs"] = {"status": code, "body": body[:200]}
            code, body = post(base, "/api/jobs",
                              VALID_TEXT.replace('"seed": 7',
                                                 '"seed": NaN').encode())
            r["nan_api_jobs"] = {"status": code, "body": body[:200]}
            r["api_stats_before_refusals"] = before
            r["api_stats_after_refusals"] = store.stats()
            code, body = post(base, "/api/plan", VALID_TEXT.encode())
            r["control_api_plan"] = {
                "status": code,
                "planned": (json.loads(body)["plan"]["planned_doses"]
                            if code == 201 else None)}
        finally:
            server.shutdown()

        # --- B1 SDK response door (stub server, duplicate keys) ---
        class Stub(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                data = b'{"planned_doses": 300, "planned_doses": 10}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        stub = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        try:
            client = JalidClient(f"http://127.0.0.1:{stub.server_address[1]}")
            try:
                r["dup_sdk_response"] = {"returned": client.health()}
            except Exception as exc:
                r["dup_sdk_response"] = {
                    "raised": f"{type(exc).__name__}: {exc}"[:200]}
        finally:
            stub.shutdown()
    return r


def bars(r: dict) -> dict:
    dup_named = lambda s: "duplicate" in s.lower()  # noqa: E731
    b1 = (r["dup_cli_plan"]["exit"] == 3
          and dup_named(r["dup_cli_plan"]["stderr"])
          and r["dup_cli_gate"]["exit"] == 3
          and dup_named(r["dup_cli_gate"]["stderr"])
          and r["dup_cli_network"]["exit"] == 3
          and dup_named(r["dup_cli_network"]["stderr"])
          and r["dup_api_plan"]["status"] == 400
          and dup_named(r["dup_api_plan"]["body"])
          and r["dup_api_jobs"]["status"] == 400
          and dup_named(r["dup_api_jobs"]["body"])
          and dup_named(r["dup_sdk_response"].get("raised", "")))
    bad = r["cli_bad_json"]
    b2 = (all(v["exit"] == 3 and v["stdout_empty"] and not v["raised"]
              for v in bad.values())
          and "NaN" in bad["nan_demand"]["stderr"]
          and "Infinity" in bad["inf_expiry"]["stderr"]
          and r["nan_cli_network"]["exit"] == 3
          and "NaN" in r["nan_cli_network"]["stderr"]
          and r["nan_api_jobs"]["status"] == 400
          and "NaN" in r["nan_api_jobs"]["body"])
    b3 = (r["gate_nan_thresholds"]["exit"] == 3
          and "PASS" not in r["gate_nan_thresholds"]["stdout"]
          and all("raised" in v for v in r["compare_bad_thresholds"].values()))
    b4 = (r["api_stats_before_refusals"] == r["api_stats_after_refusals"]
          and r["dup_cli_plan"]["stdout_empty"]
          and r["dup_cli_gate"]["stdout_empty"])
    b5 = (r["control_plan_exit"] == 0 and r["control_plan_planned"] == 300
          and r["control_gate_pass_exit"] == 0
          and r["control_gate_fail_exit"] == 1
          and r["control_network_exit"] == 0
          and r["control_network"]["facilities"] == 2
          and r["control_api_plan"] == {"status": 201, "planned": 300}
          and (CONTROL_STDOUT_SHA256 is None
               or r["control_stdout_sha256"] == CONTROL_STDOUT_SHA256)
          and (CONTROL_STDERR_SHA256 is None
               or r["control_stderr_sha256"] == CONTROL_STDERR_SHA256))
    return {"B1_duplicate_keys_refused_every_door": b1,
            "B2_constants_overflow_oversized_refused": b2,
            "B3_gate_thresholds_validated": b3,
            "B4_zero_writes_on_refusal": b4,
            "B5_controls_unchanged": b5}


def main():
    current = probe()
    out = {"legacy_0_7_0_measured_live": LEGACY_0_7_0,
           "current": current,
           "bars": bars(current),
           "residual": "strict decoding only: quantities remain unbounded "
                       "above (a finite 10^20-dose day still plans), and "
                       "structurally malformed Overpass elements (e.g. "
                       "missing id) still raise unnamed; headline "
                       "benchmark not re-run, valid payloads decode to "
                       "the identical dict"}
    (ROOT / "docs" / "text-door.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
