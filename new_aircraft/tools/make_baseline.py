#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Freeze the COZY Mark IV v1 model as the baseline of the next-aircraft program.

Creates/updates (only on first freeze; refuses silent overwrite):
  new_aircraft/baseline/baseline_spec.json  (byte copy of cozy_design_spec.json)
  new_aircraft/baseline/baseline.json       (hashes + performance anchors)

Run:  python new_aircraft/tools/make_baseline.py
      python new_aircraft/tools/make_baseline.py --force   (only with a new ADR)
"""
import argparse
import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROG = ROOT / "new_aircraft"
BASE = PROG / "baseline"

SOURCE_FILES = {
    "design_spec": "cozy_design_spec.json",
    "design_spec_snapshot": "new_aircraft/baseline/baseline_spec.json",
    "flight_conditions": "flight_conditions.json",
    "flight_profile": "flight_test_db/flight_profile.json",
    "foiley_project": "foiley/cozy_mark4.foiley",
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def git_commit():
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                           capture_output=True, text=True, timeout=15)
        if r.returncode == 0:
            return r.stdout.strip()
    except Exception:
        pass
    return "unknown"


def build():
    spec_src = ROOT / "cozy_design_spec.json"
    spec_dst = BASE / "baseline_spec.json"
    BASE.mkdir(parents=True, exist_ok=True)

    src_bytes = spec_src.read_bytes()
    if spec_dst.exists() and spec_dst.read_bytes() != src_bytes:
        if not FORCE:
            print("REFUSED: baseline_spec.json already exists and differs from cozy_design_spec.json.")
            print("The baseline is frozen. Record an ADR before re-freezing, then run with --force.")
            return 1
    if not spec_dst.exists() or spec_dst.read_bytes() != src_bytes:
        spec_dst.write_bytes(src_bytes)

    profile = load(ROOT / "flight_test_db" / "flight_profile.json")
    gw = profile["geometry_weights"]
    cgs = profile["cg_stability"]
    cr = profile["cruise_range"]
    gs = profile["glide_stall"]
    tl = profile["takeoff_landing"]
    cl = profile["climb"]

    climb_rows = [r for r in cl["rows"]
                  if r.get("weight") in ("gross", "solo_mid", "gross_service_ceiling")
                  and r.get("altitude_ft") in (0, "0")]

    cruise_cases = {}
    for k, v in cr["cases"].items():
        cruise_cases[k] = {kk: v[kk] for kk in
                           ("V_kt", "alt_ft", "W_lb", "ff_gph",
                            "range_no_reserve_nm", "range_with_reserve_nm")}

    takeoff = {}
    for k, v in tl["model"].items():
        if k in ("gross@0ft_wind0", "gross@0ft_wind10", "solo@0ft_wind0", "solo@0ft_wind10"):
            takeoff[k] = {"distance_ft": v["distance_ft"], "distance_m": v["distance_m"]}

    baseline = {
        "schema": "new-aircraft-baseline/1",
        "baseline_id": "cozy-mk4-v1",
        "title_fa": "مبنای فریزشدهٔ COZY Mark IV (مدل v1)",
        "created": date.today().isoformat(),
        "frozen_commit": git_commit(),
        "status": "MODEL BASELINE — calibrated model + published data, NOT real flight-test data",
        "source_files": {k: {"path": v, "sha256": sha256(ROOT / v)} for k, v in SOURCE_FILES.items()},
        "anchors": {
            "geometry_weights": gw,
            "cg_stability": {k: cgs[k] for k in
                             ("cg_flight_range_fs_in", "cg_approved_fs_in", "cg_cases",
                              "neutral_point_adopted_in", "neutral_point_band_in",
                              "neutral_point_foiley_uncoupled_in",
                              "static_margin_pct_mac_at_cg", "note") if k in cgs},
            "vspeeds": profile["vspeeds"],
            "climb_sl": climb_rows,
            "cruise_range_cases": cruise_cases,
            "glide_best": gs["glide_calibrated_table"],
            "glide_published": gs["glide_published"],
            "stall": gs["stall"],
            "takeoff_model": takeoff,
            "handling_H1": profile["handling"].get("H1"),
            "residuals_pct": profile["residuals"],
            "open_gates": profile["open_gates"],
        },
        "notes_fa": [
            "این فایل یک عکس لحظه‌ای فریزشده از مدل v1 است؛ تغییرهای هواپیمای جدید نباید فایل‌های ریشه را عوض کنند.",
            "همهٔ اعداد لنگر از مدل کالیبره‌شده و دادهٔ منتشرشده آمده‌اند، نه تست پروازی فیزیکی.",
            "برای هر ادعای بهبود، Δ نسبت به همین لنگرها گزارش می‌شود.",
        ],
    }
    out = BASE / "baseline.json"
    out.write_text(json.dumps(baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", out.relative_to(ROOT).as_posix())
    print("wrote", spec_dst.relative_to(ROOT).as_posix())
    print("baseline_id:", baseline["baseline_id"], "| commit:", baseline["frozen_commit"],
          "| created:", baseline["created"])
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="re-freeze even if baseline_spec differs")
    args = ap.parse_args()
    FORCE = args.force
    sys.exit(build())
