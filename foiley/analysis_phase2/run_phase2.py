#!/usr/bin/env python3
"""Phase 2 (Aero completion): D3 deflected polars, D6 roughness/transition
penalties, D8 panel convergence — all with real Foiley XFoil runs.
D4/D7/D1/D2 are in sibling scripts using existing T1/A2/A4 data.

Usage: python run_phase2.py   (from repo root)
Output: foiley/analysis_phase2/phase2_results.json + deflected_*.dat foils
"""
import json, subprocess, math, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
F = r"C:\Star\Foiley\bin\foiley-2.0.0-x86_64-pc-windows-msvc\foiley.exe"
OUT = Path(__file__).resolve().parent
E1230 = str(ROOT / "airfoil" / "e1230.dat")
R1145 = str(ROOT / "airfoil" / "r1145ms.dat")

def run(args, timeout=120):
    p = subprocess.run([F] + args, capture_output=True, text=True, timeout=timeout)
    return p.stdout + p.stderr

def parse_polar(text):
    rows = []
    for line in text.splitlines():
        m = re.match(r"\s*(-?\d+\.?\d*)\s+(-?\d+\.?\d+)\s+(-?\d+\.?\d+)\s+(-?\d+\.?\d+)\s+(-?\d+\.?\d+)\s+(-?\d+\.?\d+)\s+(-?\d+\.?\d+)\s+(-?\d+\.?\d+)", line)
        if m:
            v = [float(x) for x in m.groups()]
            rows.append({"alpha": v[0], "CL": v[1], "CD": v[2], "CDp": v[3], "Cm": v[4], "Xtr_top": v[5], "Xtr_bot": v[6]})
    return rows

results = {"D3_deflected": {}, "D6_transition": {}, "D8_convergence": {}}

# --- D3: deflected flap polars (elevator TE-down 15/30deg, aileron 15deg) ---
for name, base, flap in (("r1145_elev_down15", R1145, "0.75,0.30,15"),
                         ("r1145_elev_down30", R1145, "0.75,0.30,30"),
                         ("e1230_ail_down15", E1230, "0.80,0.15,15")):
    out_dat = OUT / f"{name}.dat"
    run(["foil", "design", base, "--flap", flap, "-o", str(out_dat)])
    Re = "1800000" if "r1145" in name else "4500000"
    txt = run(["foil", "polar", str(out_dat), "--re", Re, "--mach", "0.295", "--alpha", "-2:10:2"])
    pts = parse_polar(txt)
    results["D3_deflected"][name] = {"flap": flap, "Re": int(Re), "points": pts}
    print(f"D3 {name}: {len(pts)} pts, CL@2deg={[p['CL'] for p in pts if p['alpha']==2]}")

# --- D6: forced-transition (roughness/insect) penalties ---
for name, base, xtr, Re in (("e1230_clean", E1230, "1,1", "4500000"),
                            ("e1230_xtr05", E1230, "0.05,0.05", "4500000"),
                            ("e1230_xtr20", E1230, "0.20,0.20", "4500000"),
                            ("r1145_clean", R1145, "1,1", "1800000"),
                            ("r1145_xtr05", R1145, "0.05,0.05", "1800000"),
                            ("r1145_xtr20", R1145, "0.20,0.20", "1800000")):
    txt = run(["foil", "polar", base, "--re", Re, "--mach", "0.295", "--alpha", "-2:10:2", "--xtr", xtr])
    pts = parse_polar(txt)
    results["D6_transition"][name] = {"xtr": xtr, "Re": int(Re), "points": pts}
    clmax = max((p["CL"] for p in pts), default=None)
    cd2 = [p["CD"] for p in pts if p["alpha"] == 2]
    print(f"D6 {name}: CLmax={clmax} CD@2deg={cd2}")

# --- D8: panel convergence on E1230 at cruise ---
for npan in (100, 200, 300):
    txt = run(["foil", "polar", E1230, "--re", "4500000", "--mach", "0.295",
               "--alpha", "0:4:2", "--panels", str(npan)])
    pts = parse_polar(txt)
    results["D8_convergence"][f"panels{npan}"] = pts
    print(f"D8 panels={npan}: CL@2={[p['CL'] for p in pts if p['alpha']==2]} CD@2={[p['CD'] for p in pts if p['alpha']==2]}")

(OUT / "phase2_results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
print("written", OUT / "phase2_results.json")
