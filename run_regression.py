#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""I3 رگرسیون: اجرای اسکریپت‌های کلیدی و بررسی سبز/قرمز خروجی‌ها.
استفاده: python run_regression.py  (خروجی 0 فقط اگر همه سبز باشند)"""
import json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
env = dict(__import__("os").environ); env["PYTHONIOENCODING"] = "utf-8"

def run(cmd, timeout=600):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env=env)
    return r.returncode, (r.stdout or "")[-1200:], (r.stderr or "")[-600:]

checks = []
rc, out, err = run([sys.executable, "complete_remaining_phases.py"])
checks.append(("C2/C3/P1/P3/P4/H5", rc == 0 and "remaining_phases_summary" in out, out[-300:]))

try:
    s = json.loads((ROOT / "phase_completion" / "remaining_phases_summary.json").read_text(encoding="utf-8"))
    # Iyy nominal moved 1002 -> 879 kg.m2 after the interior/internal-systems mass
    # breakdown replaced the lumped 110 kg aft closure (2026-12-20); band widened accordingly.
    checks.append(("C2 inertia bands sane", 800 < s["C2_inertia_monte_carlo"]["inertia"]["Iyy"]["foiley_nominal"] < 1100, str(s["C2_inertia_monte_carlo"]["inertia"]["Iyy"])))
    checks.append(("C3 single-point error", -5 < s["C3_airspeed_calibration"]["indicated_error_pct"] < 0, str(s["C3_airspeed_calibration"])))
    checks.append(("H5 crosswind placards", s["H5_crosswind"]["placard_takeoff_kt"] == 15 and s["H5_crosswind"]["placard_landing_kt"] == 20, str(s["H5_crosswind"])))
    checks.append(("P4 manual FF anchor ±15%", abs(s["P4_range_BSFCmap"]["manual_N83MZ_166kt_8500ft_LOP"]["ff_gph"] - 8.3) / 8.3 < 0.15, str(s["P4_range_BSFCmap"]["manual_N83MZ_166kt_8500ft_LOP"])))
except Exception as e:
    checks.append(("summary readable", False, str(e)))

rc, out, err = run([sys.executable, "new_aircraft/tools/program.py", "check"])
checks.append(("NEW-AIRCRAFT program check", rc == 0 and "RESULT: PASS" in out, (out + err)[-300:]))

ok = True
print("=== I3 REGRESSION ===")
for name, passed, detail in checks:
    print(("PASS " if passed else "FAIL ") + name)
    if not passed:
        ok = False; print("   ", detail.replace("\n", " ")[:400])
print("RESULT:", "GREEN" if ok else "RED")
sys.exit(0 if ok else 1)
