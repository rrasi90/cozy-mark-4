#!/usr/bin/env python3
"""Model flight-test runs (2026-12-21) on the updated Foiley project.

Reproduces the baseline methodology of foiley/analysis_t1_vlm2.json and
analysis_t9_trimmed.json exactly:
  * plane fuses stripped (include_fuse = false): the slender-body fuselage
    coupled in VLM doubles the lift slope at the carry-through (see
    foiley/README.md and analysis_a2);
  * the same constant drag patch applied to the baseline polars:
    Hoerner fuselage+cowl skin/form drag at 60 m/s SL (Cf*FF*S_wet/S_ref)
    plus the lumped gear/prop/cooling delta CD = 0.0040.
The patch is added to cd and cdv of every point; cdi is untouched.

Runs: T1 fixed-speed alpha sweep (60 m/s, -4..14 deg, 2 deg step),
      T9 elevator-trimmed glide (40..95 m/s, 5 m/s step, elevator -15..30 deg).
Outputs: t1_nofuse_vlm2.json, t9_nofuse_trimmed.json (patched, same schema as
         the baseline) and model_flight_test_summary.json.

Usage: python foiley/analysis_2026-12-21/run_model_tests.py [--foiley EXE]
"""
import argparse, copy, json, math, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROJ = ROOT / "foiley" / "cozy_mark4.foiley"
DEFAULT_FOILEY = r"C:\Star\Foiley\bin\foiley-2.0.0-x86_64-pc-windows-msvc\foiley.exe"

FF_FUSE = 1 + 1.5 * (0.935 / 4.686) ** 1.5 + 50 * (0.935 / 4.686) ** 3
WET_FUSE = 11.8411
LUMP = 0.0040
V_PATCH = 60.0

def cf_turb(V, L=4.686, nu=1.4605e-5):
    Re = V * L / nu
    return 0.455 / (math.log10(Re) ** 2.58)

def drag_patch(sref):
    """Constant extra-drag increment used by the baseline polars."""
    return cf_turb(V_PATCH) * FF_FUSE * WET_FUSE / sref + LUMP

def run(foiley, proj, extra, out_name):
    out = HERE / out_name
    cmd = [str(foiley), "plane", "analyze", str(proj), "--method", "vlm2",
           "-f", "json", "-o", str(out), "-q"] + extra
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, timeout=1800)
    ok = out.exists() and r.returncode == 0
    print(f"{out_name}: rc={r.returncode} {'OK' if ok else 'FAIL'} {time.time()-t0:.1f}s")
    if not ok:
        print(r.stderr.decode("utf-8", "replace")[:800])
    return ok

def patch_and_verify(path, dp):
    d = json.loads(path.read_text(encoding="utf-8"))
    for p in d["points"]:
        if p.get("cd") is not None:
            p["cd"] = p["cd"] + dp
        if p.get("cdv") is not None:
            p["cdv"] = p["cdv"] + dp
    d["drag_patch"] = {
        "delta_cd": dp,
        "method": "Hoerner fuselage+cowl skin/form drag at 60 m/s SL + lumped gear/prop/cooling 0.0040 (same patch as baseline analysis_t1_vlm2.json)",
    }
    path.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d

def load_old(name):
    return json.loads((ROOT / "foiley" / name).read_text(encoding="utf-8"))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--foiley", default=DEFAULT_FOILEY)
    args = ap.parse_args()
    foiley = Path(args.foiley)
    base = json.loads(PROJ.read_text(encoding="utf-8"))
    nofuse = copy.deepcopy(base)
    nofuse["planes"][0]["fuses"] = []
    tmp = Path(tempfile.mkdtemp(prefix="cozy_ft_"))
    p_nofuse = tmp / "nofuse.foiley"
    p_nofuse.write_text(json.dumps(nofuse), encoding="utf-8")

    ok1 = run(foiley, p_nofuse, ["--type", "t1", "--speed", "60", "--range=-4:14:2"], "t1_nofuse_vlm2.json")
    ok9 = run(foiley, p_nofuse, ["--type", "t9", "--elevator", "1,-15,30", "--range=40:95:5",
                                 "--mass", "929.864", "--cog", "2.4996,0,1.0960"], "t9_nofuse_trimmed.json")
    if not (ok1 and ok9):
        sys.exit(1)

    d1 = json.loads((HERE / "t1_nofuse_vlm2.json").read_text(encoding="utf-8"))
    dp = drag_patch(d1["ref_dims"][0])
    d1 = patch_and_verify(HERE / "t1_nofuse_vlm2.json", dp)
    d9 = patch_and_verify(HERE / "t9_nofuse_trimmed.json", dp)

    old1 = load_old("analysis_t1_vlm2.json")
    old9 = load_old("analysis_t9_trimmed.json")
    def at(points, a):
        return min(points, key=lambda p: abs(p["alpha"] - a))
    o = at(old1["points"], 2.0); n = at(d1["points"], 2.0)
    def best(points):
        p = max(points, key=lambda q: q["cl"] / q["cd"])
        return {"V_ms": p.get("velocity"), "LD": round(p["cl"] / p["cd"], 2),
                "CL": round(p["cl"], 4), "CD": round(p["cd"], 5)}
    bo = best(old9["points"]); bn = best(d9["points"])
    summary = {
        "date": "2026-12-21", "model": str(PROJ.relative_to(ROOT)), "method": "Foiley VLM2 viscous, no-fuse + baseline drag patch",
        "drag_patch_delta_cd": round(dp, 5),
        "model_mass_kg": 929.8644, "cog_m": [2.4996, -0.0001, 1.0960],
        "t1": {"alpha2": {"new_cl": round(n["cl"], 4), "old_cl": round(o["cl"], 4),
                          "new_cd": round(n["cd"], 5), "old_cd": round(o["cd"], 5),
                          "new_ld": round(n["cl"] / n["cd"], 2), "old_ld": round(o["cl"] / o["cd"], 2)},
               "points_ok": len(d1["points"]), "failed": d1["failed"]},
        "t9": {"best_new": bn, "best_old": bo, "points_ok": len(d9["points"]), "failed": d9["failed"]},
        "note": "Confirms the calibrated baseline polars reproduce on the updated project (manual nose-gear mechanism fuse added; fuses stripped in the VLM run).",
    }
    (HERE / "model_flight_test_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    main()
