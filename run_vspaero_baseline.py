"""
COZY Mark IV — VSPAERO Baseline Runner (OpenVSP 3.51.2)

Reads flight_conditions.json and Cozy_MKIV_Baseline.vsp3, builds a clean-airframe
set (excluding internal mass/fuel envelopes, landing gear placeholders, and the
reference prop disk), and runs VSPAEROComputeGeometry + VSPAEROSweep.

Usage (Windows OpenVSP Python)
------------------------------
  python run_vspaero_baseline.py --case cruise_75pct_8000ft
  python run_vspaero_baseline.py --case cruise_75pct_8000ft --stability
  python run_vspaero_baseline.py --case cruise_75pct_8000ft --mesh-study
  python run_vspaero_baseline.py --all
  python run_vspaero_baseline.py --dry-run --case cruise_75pct_8000ft
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = HERE / "Cozy_MKIV_Baseline.vsp3"
FC_FILE = HERE / "flight_conditions.json"
OUT_REPORT = HERE / "Cozy_MKIV_VSPAERO_Baseline.json"


def load_config():
    return json.loads(FC_FILE.read_text(encoding="utf-8"))


def check_vsp_errors(vsp, stage):
    mgr = vsp.ErrorMgrSingleton.getInstance()
    errs = []
    while mgr.GetNumTotalErrors():
        errs.append(mgr.PopLastError().GetErrorString())
    if errs:
        raise RuntimeError(f"{stage}: {'; '.join(errs)}")


def configure_clean_airframe_set(vsp, cfg):
    """Assign only external aerodynamic surfaces to the CleanAirframe set."""
    vs = cfg["vspaero_settings"]
    set_idx = int(vs["clean_airframe_set_index"])
    set_name = vs["clean_airframe_set_name"]
    include = set(vs["clean_airframe_geoms"])

    vsp.SetSetName(set_idx, set_name)
    geoms = vsp.FindGeoms()
    included_names = []
    excluded_names = []
    for gid in geoms:
        name = vsp.GetGeomName(gid)
        flag = name in include
        vsp.SetSetFlag(gid, set_idx, flag)
        (included_names if flag else excluded_names).append(name)

    missing = sorted(include - set(included_names))
    if missing:
        raise RuntimeError(f"CleanAirframe set missing geometries in {MODEL.name}: {missing}")
    vsp.Update()
    check_vsp_errors(vsp, "Configure CleanAirframe set")
    return set_idx, included_names, excluded_names


def scale_tessellation(vsp, u_mult, w_mult):
    """Scale U/W tessellation on CleanAirframe geometries for mesh convergence study."""
    for gid in vsp.FindGeoms():
        for parm, grp, mult in (
            ("Tess_U", "Shape", u_mult),
            ("Tess_W", "Shape", w_mult),
            ("Tess_W", "WingGeom", w_mult),
        ):
            pid = vsp.FindParm(gid, parm, grp)
            if pid:
                cur = vsp.GetParmVal(pid)
                vsp.SetParmVal(pid, max(8.0, round(cur * mult)))
        for seg in (1, 2, 3):
            pid = vsp.FindParm(gid, "SectTess_U", f"XSec_{seg}")
            if pid:
                cur = vsp.GetParmVal(pid)
                vsp.SetParmVal(pid, max(4.0, round(cur * u_mult)))
    vsp.Update()
    check_vsp_errors(vsp, "Scale tessellation")


def extract_polar(vsp, res_id):
    """Extract alpha polar vectors from VSPAERO_Polar result."""
    polar_ids = vsp.GetStringResults(res_id, "ResultsVec")
    if not polar_ids:
        polar_ids = [res_id]
    rows = []
    for pid in polar_ids:
        alphas = vsp.GetDoubleResults(pid, "Alpha")
        if not alphas:
            continue
        cls = vsp.GetDoubleResults(pid, "CL")
        cdis = vsp.GetDoubleResults(pid, "CDi")
        cd0s = vsp.GetDoubleResults(pid, "CDo")
        cdts = vsp.GetDoubleResults(pid, "CDtot")
        cmys = vsp.GetDoubleResults(pid, "CMy")
        lds = vsp.GetDoubleResults(pid, "L/D")
        for i, a in enumerate(alphas):
            rows.append({
                "alpha_deg": round(a, 4),
                "CL": round(cls[i], 5) if i < len(cls) else None,
                "CDi": round(cdis[i], 5) if i < len(cdis) else None,
                "CD0": round(cd0s[i], 5) if i < len(cd0s) else None,
                "CDtot": round(cdts[i], 5) if i < len(cdts) else None,
                "CMy": round(cmys[i], 5) if i < len(cmys) else None,
                "L_over_D": round(lds[i], 3) if i < len(lds) else None,
            })
    return rows


def run_single_case(vsp, cfg, fc, wb, method_str, wake_iters, ncpu, stability, mesh_level=None):
    vsp.ClearVSPModel()
    vsp.ReadVSPFile(str(MODEL))
    check_vsp_errors(vsp, "ReadVSPFile")

    set_idx, inc_names, exc_names = configure_clean_airframe_set(vsp, cfg)
    if mesh_level is not None:
        scale_tessellation(vsp, mesh_level["u_mult"], mesh_level["w_mult"])

    method_enum = vsp.VORTEX_LATTICE if method_str == "vlm" else vsp.PANEL

    # 1) Compute DegenGeom / CompGeom mesh
    comp = "VSPAEROComputeGeometry"
    vsp.SetAnalysisInputDefaults(comp)
    vsp.SetIntAnalysisInput(comp, "AnalysisMethod", [method_enum])
    vsp.SetIntAnalysisInput(comp, "GeomSet", [set_idx])
    vsp.ExecAnalysis(comp)
    check_vsp_errors(vsp, comp)

    # 2) Run VSPAEROSweep
    ref = cfg["reference_geometry"]
    sw = "VSPAEROSweep"
    vsp.SetAnalysisInputDefaults(sw)
    vsp.SetIntAnalysisInput(sw, "AnalysisMethod", [method_enum])
    vsp.SetIntAnalysisInput(sw, "GeomSet", [set_idx])
    vsp.SetIntAnalysisInput(sw, "RefFlag", [1])
    vsp.SetDoubleAnalysisInput(sw, "Sref", [ref["S_ref_ft2"]])
    vsp.SetDoubleAnalysisInput(sw, "bref", [ref["b_ref_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "cref", [ref["c_ref_mac_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "Xcg", [wb["cg_x_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "Ycg", [wb["cg_y_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "Zcg", [wb["cg_z_ft"]])

    vsp.SetDoubleAnalysisInput(sw, "MachStart", [fc["mach"]])
    vsp.SetDoubleAnalysisInput(sw, "MachEnd", [fc["mach"]])
    vsp.SetIntAnalysisInput(sw, "MachNpts", [1])

    asw = fc["alpha_sweep_deg"]
    vsp.SetDoubleAnalysisInput(sw, "AlphaStart", [asw["start"]])
    vsp.SetDoubleAnalysisInput(sw, "AlphaEnd", [asw["end"]])
    vsp.SetIntAnalysisInput(sw, "AlphaNpts", [asw["num_pts"]])

    vsp.SetDoubleAnalysisInput(sw, "BetaStart", [0.0])
    vsp.SetDoubleAnalysisInput(sw, "BetaEnd", [0.0])
    vsp.SetIntAnalysisInput(sw, "BetaNpts", [1])

    vsp.SetDoubleAnalysisInput(sw, "ReCref", [float(fc["reynolds_mac"])])
    vsp.SetDoubleAnalysisInput(sw, "Rho", [fc["atmosphere_isa"]["rho_slug_ft3"]])
    vsp.SetDoubleAnalysisInput(sw, "Vinf", [fc["v_fps"]])
    vsp.SetIntAnalysisInput(sw, "WakeNumIter", [wake_iters])
    vsp.SetIntAnalysisInput(sw, "NCPU", [ncpu])
    if stability:
        vsp.SetIntAnalysisInput(sw, "StabilityType", [1])

    res_id = vsp.ExecAnalysis(sw)
    check_vsp_errors(vsp, sw)

    polar = extract_polar(vsp, res_id)
    return {
        "case_id": fc["id"],
        "wb_case": wb["id"],
        "cg_fs_in": wb["cg_fs_in"],
        "cg_x_ft": wb["cg_x_ft"],
        "cg_z_ft": wb["cg_z_ft"],
        "method": method_str,
        "mesh_level": mesh_level["name"] if mesh_level else "medium",
        "wake_iters": wake_iters,
        "stability_enabled": stability,
        "clean_airframe_geoms": inc_names,
        "excluded_geoms": exc_names,
        "cl_required_level_1g": fc["cl_required_level_1g"],
        "linear_vlm_stall_caveat": fc["linear_vlm_stall_caveat"],
        "polar": polar,
    }


def main():
    parser = argparse.ArgumentParser(description="Run COZY Mark IV VSPAERO baseline sweeps.")
    parser.add_argument("--case", default="cruise_75pct_8000ft", help="Flight condition ID from flight_conditions.json")
    parser.add_argument("--wb", default=None, help="Override W&B case ID (forward_cg_2front, cruise_nominal, aft_cg_gross)")
    parser.add_argument("--all", action="store_true", help="Run all flight conditions in flight_conditions.json")
    parser.add_argument("--method", choices=("vlm", "panel"), default="vlm", help="VSPAERO method (default: vlm)")
    parser.add_argument("--wake-iters", type=int, default=5, help="Wake iterations (default: 5)")
    parser.add_argument("--ncpu", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="CPU threads for VSPAERO")
    parser.add_argument("--stability", action="store_true", help="Enable steady stability derivatives")
    parser.add_argument("--mesh-study", action="store_true", help="Run coarse/medium/fine mesh convergence study")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved VSPAERO configuration without importing openvsp")
    args = parser.parse_args()

    cfg = load_config()
    fc_map = {c["id"]: c for c in cfg["flight_conditions"]}
    wb_map = {c["id"]: c for c in cfg["cg_envelope"]["cases"]}

    selected = cfg["flight_conditions"] if args.all else [fc_map[args.case]]

    if args.dry_run:
        ref = cfg["reference_geometry"]
        print(f"DRY RUN — Model: {MODEL.name} | Method: {args.method.upper()} | Stability: {args.stability}")
        print(f"  Ref: Sref={ref['S_ref_ft2']:.3f} ft^2, bref={ref['b_ref_ft']:.3f} ft, cref(MAC)={ref['c_ref_mac_ft']:.4f} ft")
        print(f"  CleanAirframe set ({len(cfg['vspaero_settings']['clean_airframe_geoms'])} geoms): {', '.join(cfg['vspaero_settings']['clean_airframe_geoms'])}")
        for fc in selected:
            wb = wb_map[args.wb or fc["wb_case"]]
            asw = fc["alpha_sweep_deg"]
            print(
                f"  CASE {fc['id']:20s} | W={wb['total_weight_lb']:.0f} lb | CG=FS {wb['cg_fs_in']:.2f} in ({wb['cg_x_ft']:.4f} ft) | "
                f"M={fc['mach']:.4f} | Re={fc['reynolds_mac']/1e6:.2f}M | Alpha={asw['start']}..{asw['end']} deg ({asw['num_pts']} pts) | CL_req={fc['cl_required_level_1g']:.3f}"
            )
        return 0

    try:
        import openvsp as vsp
    except ImportError as exc:
        raise SystemExit(
            "OpenVSP Python bindings not found. Run this script with your Windows OpenVSP 3.51.2 Python, "
            "or pass --dry-run to inspect the configuration."
        ) from exc

    if not MODEL.is_file():
        raise SystemExit(f"Missing {MODEL}. Run Cozy_MKIV_OpenVSP_Baseline.py first.")

    runs = []
    for fc in selected:
        wb = wb_map[args.wb or fc["wb_case"]]
        if args.mesh_study:
            for lvl in cfg["vspaero_settings"]["mesh_convergence_levels"]:
                print(f"Running {fc['id']} [{lvl['name']}] ...")
                runs.append(run_single_case(
                    vsp, cfg, fc, wb, args.method, lvl["wake_iters"], args.ncpu, args.stability, mesh_level=lvl
                ))
        else:
            print(f"Running {fc['id']} (CG=FS {wb['cg_fs_in']} in, M={fc['mach']}) ...")
            runs.append(run_single_case(
                vsp, cfg, fc, wb, args.method, args.wake_iters, args.ncpu, args.stability
            ))

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "openvsp_version": vsp.GetVSPVersion(),
        "model": MODEL.name,
        "model_sha256": hashlib.sha256(MODEL.read_bytes()).hexdigest(),
        "flight_conditions_file": FC_FILE.name,
        "reference_geometry": cfg["reference_geometry"],
        "limitations": cfg["vspaero_settings"]["limitations"],
        "runs": runs,
    }
    OUT_REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print("Wrote VSPAERO baseline report:", OUT_REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
