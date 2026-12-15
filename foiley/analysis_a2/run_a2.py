#!/usr/bin/env python3
"""A2: quantify the model's NP / trim-elevator bias vs flight-test data.

Runs (Foiley CLI, viscous using the project's embedded foil polars):
  * CG sweep FS 97.5 / 98.41 / 99.8 / 101 / 102.1 in: T1 alpha sweep + T9 trim
  * Canard incidence ry = 3.0 / 4.5 deg at FS 98.41: T1 + T9
  * Fuselage-coupled (include_fuse default on, inviscid): T1 at FS 98.41
Outputs analysis_a2/a2_*.json.  Usage:
  python run_a2.py --foiley /path/to/foiley
"""
import argparse, copy, json, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJ = HERE.parent / "cozy_mark4.foiley"
CZS = 1.1000


def run(foiley, proj, extra, out_name):
    cmd = [str(foiley), "plane", "analyze", str(proj), "--method", "vlm2",
           "-f", "json", "-o", str(HERE / out_name), "-q"] + extra
    r = subprocess.run(cmd, capture_output=True, timeout=1200)
    ok = (HERE / out_name).exists()
    print(f"{out_name}: rc={r.returncode} {'OK' if ok else 'FAIL ' + r.stderr.decode('utf-8','replace')[:200]}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--foiley", required=True)
    args = ap.parse_args()
    foiley = Path(args.foiley)
    base = json.loads(PROJ.read_text(encoding="utf-8"))

    tmp = Path(tempfile.mkdtemp(prefix="cozy_a2_"))
    nofuse = copy.deepcopy(base); nofuse["planes"][0]["fuses"] = []
    p_nofuse = tmp / "nofuse.foiley"; p_nofuse.write_text(json.dumps(nofuse), encoding="utf-8")
    p_full = tmp / "full.foiley"; p_full.write_text(json.dumps(base), encoding="utf-8")

    for fs in (97.5, 98.41, 99.8, 101.0, 102.1):
        x = fs * 0.0254
        cog = f"{x:.4f},0,{CZS}"
        tag = f"cg{fs}".replace(".", "p")
        run(foiley, p_nofuse, ["--type", "t1", "--speed", "60", "--range=-4:6:2", "--cog", cog],
            f"a2_{tag}_t1.json")
        run(foiley, p_nofuse, ["--type", "t9", "--elevator", "1,-15,30", "--range=55:85:15",
                               "--mass", "929.864", "--cog", cog],
            f"a2_{tag}_t9.json")

    for ry in (3.0, 4.5):
        v = copy.deepcopy(nofuse)
        v["planes"][0]["wings"][1]["ry"] = ry
        p = tmp / f"inc{ry}.foiley"; p.write_text(json.dumps(v), encoding="utf-8")
        cog = f"{98.41*0.0254:.4f},0,{CZS}"
        tag = f"inc{ry}".replace(".", "p")
        run(foiley, p, ["--type", "t1", "--speed", "60", "--range=-4:6:2", "--cog", cog],
            f"a2_{tag}_t1.json")
        run(foiley, p, ["--type", "t9", "--elevator", "1,-15,30", "--range=55:85:15",
                        "--mass", "929.864", "--cog", cog],
            f"a2_{tag}_t9.json")

    run(foiley, p_full, ["--type", "t1", "--inviscid", "--speed", "60", "--range=-4:6:2",
                         "--cog", f"{98.41*0.0254:.4f},0,{CZS}"],
        "a2_fusecoupled_t1.json")
    print("done; temp dir:", tmp)


if __name__ == "__main__":
    main()
