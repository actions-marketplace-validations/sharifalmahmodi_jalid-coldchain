"""Reproduce docs/ci-gate.json: legacy 0.5.0 behaviour (measured live
before the fix, recorded below) vs the 0.6.0 gate on the shipped fixtures."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "examples" / "ci-gate"

# Measured live on unmodified 0.5.0 (2026-12-27): `jalid gate ...` ->
# "invalid choice: 'gate'", exit 2; no action.yml; `jalid plan` on the
# regressed fixture exited 0 with 900/2500 doses planned, 4 unassigned.
LEGACY = {"gate_subcommand": "invalid choice, exit 2", "action_yml": False,
          "plan_regressed_exit": 0, "plan_regressed_planned_doses": 900,
          "plan_regressed_unassigned": ["C1", "C2", "C3", "C4"]}


def run(candidate):
    proc = subprocess.run(
        [sys.executable, "-m", "jalid", "gate", "--baseline",
         str(FIX / "baseline.json"), "--candidate", str(FIX / candidate),
         "--format", "json"], capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


def main():
    pass_code, passing = run("candidate-pass.json")
    fail_code, regressed = run("candidate-regressed.json")
    missing = subprocess.run(
        [sys.executable, "-m", "jalid", "gate", "--baseline",
         str(FIX / "baseline.json"), "--candidate", "/nonexistent.json"],
        capture_output=True, text=True)
    out = {"legacy_0_5_0_measured_live": LEGACY,
           "passing_exit": pass_code, "passing": passing,
           "regressed_exit": fail_code, "regressed": regressed,
           "missing_candidate_exit": missing.returncode,
           "residual": "policy gate over planned metrics, not realised "
                       "outcomes; thresholds are operator choice"}
    (ROOT / "docs" / "ci-gate.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
