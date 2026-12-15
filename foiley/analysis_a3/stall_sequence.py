#!/usr/bin/env python3
"""A3: stall sequence from existing Foiley T1 strips (baseline + A2 CG sweep).

Per alpha: max strip CL of canard (wing 1) vs main wing (wing 0), count of
strips with cl > thresholds.  VLM strip CL is inviscid+viscous-corrected, not
a true separation model -- read as a *sequence indicator*, not a stall proof.
"""
import json, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
D = Path(__file__).resolve().parent
BASE = D.parent / "analysis_t1_vlm2.json"
srcs = {"baseline FS98.41": BASE,
        "FS97.5": D.parent / "analysis_a2" / "a2_cg97p5_t1.json",
        "FS102.1": D.parent / "analysis_a2" / "a2_cg102p1_t1.json"}

for label, path in srcs.items():
    t1 = json.loads(path.read_text(encoding="utf-8"))
    print(f"\n== {label} ==")
    print("alpha | canard maxCL (n>1.25) | wing maxCL (n>1.25) | wing-root CL")
    for p in t1["points"]:
        can = [s for s in p["strips"] if s["wing"] == 1]
        wing = [s for s in p["strips"] if s["wing"] == 0]
        cmax = max(s["cl"] for s in can); wmax = max(s["cl"] for s in wing)
        cn = sum(1 for s in can if s["cl"] > 1.25); wn = sum(1 for s in wing if s["cl"] > 1.25)
        root = max((s["cl"] for s in wing if abs(s["span_pos"]) < 0.6), default=float("nan"))
        print(f"{p['alpha']:5.0f} | {cmax:5.2f} ({cn:2d}) | {wmax:5.2f} ({wn:3d}) | {root:.2f}")
