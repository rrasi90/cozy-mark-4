#!/usr/bin/env python3
"""A1: component-Reynolds foil polars vs the embedded auto-generated families.

Checks strip Re coverage/out-of-polar counts in the baseline T1, then generates
dedicated viscous polars: E1230 at Re 0.7/2/5/9.5e6 (winglet..wing root),
R1145MS at Re 0.7/1.4/2.8e6 (canard), plus E1230 at Mach 0.5 (v2 cruise target).
Outputs a1_*.json next to this script.  Usage:
  python run_a1.py --foiley /path/to/foiley
"""
import argparse, json, subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJ = HERE.parent / "cozy_mark4.foiley"


def gen(foiley, foil, re_, mach, alpha, out):
    cmd = [str(foiley), "foil", "polar", foil, "--project", str(PROJ),
           "--re", str(re_), "--mach", str(mach), "--alpha", alpha,
           "-f", "json", "-o", str(HERE / out), "-q"]
    r = subprocess.run(cmd, capture_output=True, timeout=900)
    print(out, "rc", r.returncode, ("" if r.returncode == 0 else r.stderr.decode("utf-8", "replace")[:200]))


def at(points, alpha):
    return min(points, key=lambda p: abs(p["alpha"] - alpha))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--foiley", required=True)
    foiley = Path(ap.parse_args().foiley)

    proj = json.loads(PROJ.read_text(encoding="utf-8"))
    print("== embedded auto polar families ==")
    for fp in proj["foil_polars"]:
        if fp["points"]:
            al = [p["alpha"] for p in fp["points"]]
            print(f"  {fp['foil']}: Re={fp.get('re')} Mach={fp.get('mach')} alpha {min(al):.0f}..{max(al):.0f} n={len(al)}")

    t1 = json.loads((HERE.parent / "analysis_t1_vlm2.json").read_text(encoding="utf-8"))
    print("== T1 strip envelope flags ==")
    for a in (0, 2, 6, 10):
        pt = [q for q in t1["points"] if q["alpha"] == a][0]
        oop = sum(1 for s in pt["strips"] if s.get("out_of_polar"))
        print(f"  alpha {a}: out_of_polar {oop}/{len(pt['strips'])}")

    for re_ in (7e5, 2e6, 5e6, 9.5e6):
        gen(foiley, "E1230", re_, 0.0, "-6:16:1", f"a1_e1230_re{re_/1e6:g}.json")
    gen(foiley, "E1230", 3e6, 0.5, "-2:8:1", "a1_e1230_re3_mach05.json")
    for re_ in (7e5, 1.4e6, 2.8e6):
        gen(foiley, "R1145MS", re_, 0.0, "-6:16:1", f"a1_r1145_re{re_/1e6:g}.json")

    print("\n== dedicated polars: key alphas ==")
    for f in sorted(HERE.glob("a1_*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        pts = [p for p in d["points"] if p.get("recovered") is False or True]
        line = f"{f.name}: "
        for a in (0, 2, 4):
            p = at(pts, a)
            line += f"a{a}: CL={p['cl']:.3f} CD={p['cd']:.4f} Cm={p['cm']:.3f}  "
        print(line)


if __name__ == "__main__":
    main()
