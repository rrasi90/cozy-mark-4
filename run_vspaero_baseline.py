"""
COZY Mark IV — Full OpenVSP 3.51.2 + VSPAERO Engineering Suite

Executes:
  - Full-airframe ParasiteDrag buildup (Set 3: CleanAirframe, 7 components)
  - High-resolution thin-surface VLM (Set 4: LiftingVLM: Main Wing + Canard + Winglets)
  - Mesh convergence study (coarse / medium / fine)
  - All 5 flight conditions from flight_conditions.json + Canard-First Stall check (.lod)
  - Static & dynamic stability + Neutral Point across all 3 W&B CG cases (.stab)
  - Cruise longitudinal trim curve via Canard Elevator deflection (ControlSurfaceGroup_1)
  - Parametric design sensitivity study (Canard decalage, Wing washout, Winglet toe-in)

Usage (Windows OpenVSP Python):
  & "C:\\OpenVSP-3.51.2-win64\\.venv\\Scripts\\python.exe" run_vspaero_baseline.py --full-suite
  & "C:\\OpenVSP-3.51.2-win64\\.venv\\Scripts\\python.exe" run_vspaero_baseline.py --case cruise_75pct_8000ft
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = HERE / "Cozy_MKIV_Baseline.vsp3"
FC_FILE = HERE / "flight_conditions.json"
OUT_REPORT = HERE / "Cozy_MKIV_VSPAERO_Baseline.json"

CLEAN_SET_IDX = 3    # CleanAirframe (7 external components -> ParasiteDrag)
LIFTING_SET_IDX = 4  # LiftingVLM (Main Wing + Canard + Winglets -> VSPAERO ThinGeomSet)


def load_config():
    return json.loads(FC_FILE.read_text(encoding="utf-8"))


def sha256(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def clear_vsp_errors(vsp):
    mgr = vsp.ErrorMgrSingleton.getInstance()
    errs = []
    while mgr.GetNumTotalErrors():
        errs.append(mgr.PopLastError().GetErrorString())
    return errs


def configure_sets(vsp, cfg):
    """Ensure Set 3 (CleanAirframe) and Set 4 (LiftingVLM) are populated."""
    clean_names = set(cfg["vspaero_settings"]["clean_airframe_geoms"])
    lifting_names = {"Main Wing", "Canard \u2014 Roncz R1145MS", "Main-wing tip winglets"}
    vsp.SetSetName(CLEAN_SET_IDX, "CleanAirframe")
    vsp.SetSetName(LIFTING_SET_IDX, "LiftingVLM")
    for gid in vsp.FindGeoms():
        nm = vsp.GetGeomName(gid)
        vsp.SetSetFlag(gid, CLEAN_SET_IDX, nm in clean_names)
        vsp.SetSetFlag(gid, LIFTING_SET_IDX, nm in lifting_names)
    vsp.Update()


def scale_lifting_mesh(vsp, u_mult, w_mult):
    """Scale tessellation on lifting surfaces for mesh convergence studies."""
    for gid in vsp.FindGeoms():
        if not vsp.GetSetFlag(gid, LIFTING_SET_IDX):
            continue
        pid_w = vsp.FindParm(gid, "Tess_W", "Shape")
        if pid_w:
            cur = vsp.GetParmVal(pid_w)
            new_w = max(17, int(round(cur * w_mult)) | 1)
            vsp.SetParmVal(pid_w, new_w)
        for seg in range(1, 5):
            pid_u = vsp.FindParm(gid, "SectTess_U", f"XSec_{seg}")
            if pid_u:
                cur = vsp.GetParmVal(pid_u)
                vsp.SetParmVal(pid_u, max(4, int(round(cur * u_mult))))
    clear_vsp_errors(vsp)
    vsp.Update()


def run_parasite_drag(vsp, cfg, fc):
    """Compute full 7-component CleanAirframe parasite drag (CD0) at this flight condition."""
    ref = cfg["reference_geometry"]
    pd = "ParasiteDrag"
    vsp.SetAnalysisInputDefaults(pd)
    vsp.SetIntAnalysisInput(pd, "GeomSet", [CLEAN_SET_IDX])
    vsp.SetIntAnalysisInput(pd, "RefFlag", [0])
    vsp.SetDoubleAnalysisInput(pd, "Sref", [ref["S_ref_ft2"]])
    vsp.SetDoubleAnalysisInput(pd, "Vinf", [fc["v_fps"]])
    vsp.SetDoubleAnalysisInput(pd, "Altitude", [float(fc["altitude_ft"])])
    rid = vsp.ExecAnalysis(pd)
    tot_cd = float(vsp.GetDoubleResults(rid, "Total_CD_Total")[0])
    tot_f = float(vsp.GetDoubleResults(rid, "Total_f_Total")[0])
    labels = [str(x) for x in vsp.GetStringResults(rid, "Comp_Label")]
    cds = [float(x) for x in vsp.GetDoubleResults(rid, "Comp_CD")]
    clear_vsp_errors(vsp)
    return {
        "CD0_full_airframe": round(tot_cd, 6),
        "flat_plate_area_ft2": round(tot_f, 4),
        "components": {lbl: round(cd, 6) for lbl, cd in zip(labels, cds)},
    }


def parse_polar_file(path: Path, cd0_full: float):
    """Parse VSPAERO .polar and combine VLM CDi with full-airframe ParasiteDrag CD0."""
    lines = [ln for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    hdr_idx = next(i for i, ln in enumerate(lines) if "AoA" in ln and "CLtot" in ln)
    header = lines[hdr_idx].split()
    rows = []
    for ln in lines[hdr_idx + 1:]:
        vals = ln.split()
        if len(vals) < len(header):
            continue
        rec = dict(zip(header, vals))
        try:
            alpha = float(rec["AoA"])
            cl = float(rec["CLtot"])
            cdi = float(rec["CDi"])
            cdo_vlm = float(rec["CDo"])
            cmy = float(rec["CMytot"])
        except (KeyError, ValueError):
            continue
        cd_full = cd0_full + cdi
        ld_full = (cl / cd_full) if cd_full > 1e-9 else 0.0
        rows.append({
            "alpha_deg": round(alpha, 3),
            "CL": round(cl, 5),
            "CDi": round(cdi, 6),
            "CD0_vlm": round(cdo_vlm, 6),
            "CD0_full": round(cd0_full, 6),
            "CDtot_full": round(cd_full, 6),
            "CMy": round(cmy, 5),
            "L_over_D_full": round(ld_full, 2),
        })
    return rows


def parse_lod_file(path: Path):
    """Parse VSPAERO .lod to extract spanwise Cl(y) for Main Wing (sheet 1) & Canard (sheet 2)."""
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    blocks = text.split("*****************************************************************************************************************************************************************************************")
    by_alpha = {}
    for blk in blocks:
        if "AoA_" not in blk or "VortexSheet" not in blk:
            continue
        aoa = None
        lines = blk.splitlines()
        hdr_idx = None
        for idx, ln in enumerate(lines):
            if ln.strip().startswith("AoA_"):
                aoa = round(float(ln.split()[1]), 3)
            if ln.strip().startswith("Iter") and "VortexSheet" in ln:
                hdr_idx = idx
                break
        if aoa is None or hdr_idx is None:
            continue
        header = lines[hdr_idx].split()
        # Keep only the final wake iteration per VortexSheet
        rows = []
        for ln in lines[hdr_idx + 1:]:
            parts = ln.split()
            if len(parts) < 13:
                continue
            try:
                it = int(parts[0])
                vs = int(parts[1])
                y_avg = float(parts[4])
                chord = float(parts[8])
                cl = float(parts[11])
                rows.append((it, vs, y_avg, chord, cl))
            except ValueError:
                continue
        if not rows:
            continue
        max_it = max(r[0] for r in rows)
        wing_pts, canard_pts = [], []
        for it, vs, y_avg, chord, cl in rows:
            if it != max_it:
                continue
            if vs == 1:
                # Filter out VLM subsurface seam (aileron inner edge y~8.4..8.7) and winglet tip junction (c>12 ft)
                if chord > 12.0 or chord < 0.9 or abs(y_avg) > 13.92 or (8.30 <= abs(y_avg) <= 8.75):
                    continue
                wing_pts.append({"y_ft": round(y_avg, 3), "chord_ft": round(chord, 3), "cl": round(cl, 4)})
            elif vs == 2:
                if chord > 4.0 or chord < 0.5:
                    continue
                canard_pts.append({"y_ft": round(y_avg, 3), "chord_ft": round(chord, 3), "cl": round(cl, 4)})
        wing_pts.sort(key=lambda p: p["y_ft"])
        canard_pts.sort(key=lambda p: p["y_ft"])
        w_max = max((p["cl"] for p in wing_pts), default=0.0)
        c_max = max((p["cl"] for p in canard_pts), default=0.0)
        by_alpha[str(aoa)] = {
            "alpha_deg": aoa,
            "wing_cl_max": round(w_max, 4),
            "canard_cl_max": round(c_max, 4),
            "canard_leads_stall": c_max > w_max,
            "margin_cl": round(c_max - w_max, 4),
            "wing": wing_pts,
            "canard": canard_pts,
        }
    return by_alpha


def parse_stab_file(path: Path, xcg_ft: float, mac_ft: float):
    """Parse VSPAERO .stab stability derivatives and compute Neutral Point & Static Margin."""
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    # Look for the 'Total' derivative matrix lines: Coef | Base | Alpha | Beta | p | q | r | Mach | U | ...
    derivs = {}
    in_table = False
    cols = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("Coef") and "Alpha" in s and "Beta" in s:
            cols = s.split()
            in_table = True
            continue
        if in_table:
            if not s or s.startswith("#") or s.startswith("*"):
                if derivs:
                    break
                continue
            parts = s.split()
            if len(parts) >= 7 and parts[0] in ("CL", "CD", "CS", "CMl", "CMm", "CMn", "CFx", "CFy", "CFz"):
                row = {}
                for k, v in zip(cols[1:], parts[1:]):
                    try:
                        row[k] = float(v)
                    except ValueError:
                        pass
                derivs[parts[0]] = row

    cl_a = derivs.get("CL", {}).get("Alpha")
    cm_a = derivs.get("CMm", {}).get("Alpha")
    cn_b = derivs.get("CMn", {}).get("Beta")
    cl_b = derivs.get("CMl", {}).get("Beta")
    cm_q = derivs.get("CMm", {}).get("q")
    cl_p = derivs.get("CMl", {}).get("p")
    cn_r = derivs.get("CMn", {}).get("r")

    sm_frac = (-cm_a / cl_a) if (cl_a and abs(cl_a) > 1e-6 and cm_a is not None) else None
    x_np = (xcg_ft + sm_frac * mac_ft) if sm_frac is not None else None
    return {
        "CL_alpha_per_rad": round(cl_a, 4) if cl_a is not None else None,
        "CM_alpha_per_rad": round(cm_a, 4) if cm_a is not None else None,
        "CN_beta_per_rad": round(cn_b, 4) if cn_b is not None else None,
        "CL_beta_per_rad": round(cl_b, 4) if cl_b is not None else None,
        "CM_q_per_rad": round(cm_q, 4) if cm_q is not None else None,
        "CL_p_per_rad": round(cl_p, 4) if cl_p is not None else None,
        "CN_r_per_rad": round(cn_r, 4) if cn_r is not None else None,
        "static_margin_pct_mac": round(sm_frac * 100.0, 2) if sm_frac is not None else None,
        "neutral_point_x_ft": round(x_np, 4) if x_np is not None else None,
        "neutral_point_fs_in": round(x_np * 12.0, 2) if x_np is not None else None,
    }


def exec_vspaero(vsp, cfg, fc, wb, alpha_start, alpha_end, alpha_npts,
                 wake_iters=5, ncpu=4, stability=False, elev_deg=0.0):
    """Run VSPAEROComputeGeometry + VSPAEROSweep on Set 4 (ThinGeomSet)."""
    ref = cfg["reference_geometry"]

    # Apply elevator deflection if requested (ControlSurfaceGroup_1 = Canard Elevator, symmetric pitch)
    csg = vsp.FindContainer("VSPAEROSettings", 0)
    if csg:
        gains = [p for p in vsp.FindContainerParmIDs(csg) if vsp.GetParmName(p).endswith("_1_Gain")]
        if len(gains) >= 2:
            vsp.SetParmVal(gains[1], -1.0)
        pid = vsp.FindParm(csg, "DeflectionAngle", "ControlSurfaceGroup_1")
        if pid:
            vsp.SetParmVal(pid, elev_deg)
    vsp.Update()

    comp = "VSPAEROComputeGeometry"
    vsp.SetAnalysisInputDefaults(comp)
    vsp.SetIntAnalysisInput(comp, "GeomSet", [vsp.SET_NONE])
    vsp.SetIntAnalysisInput(comp, "ThinGeomSet", [LIFTING_SET_IDX])
    vsp.ExecAnalysis(comp)

    for ext in (".polar", ".lod", ".stab"):
        p = MODEL.with_suffix(ext)
        if p.is_file():
            p.unlink()

    sw = "VSPAEROSweep"
    vsp.SetAnalysisInputDefaults(sw)
    vsp.SetIntAnalysisInput(sw, "GeomSet", [vsp.SET_NONE])
    vsp.SetIntAnalysisInput(sw, "ThinGeomSet", [LIFTING_SET_IDX])
    vsp.SetIntAnalysisInput(sw, "RefFlag", [0])
    vsp.SetDoubleAnalysisInput(sw, "Sref", [ref["S_ref_ft2"]])
    vsp.SetDoubleAnalysisInput(sw, "bref", [ref["b_ref_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "cref", [ref["c_ref_mac_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "Xcg", [wb["cg_x_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "Ycg", [wb["cg_y_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "Zcg", [wb["cg_z_ft"]])
    vsp.SetDoubleAnalysisInput(sw, "MachStart", [fc["mach"]])
    vsp.SetDoubleAnalysisInput(sw, "MachEnd", [fc["mach"]])
    vsp.SetIntAnalysisInput(sw, "MachNpts", [1])
    vsp.SetDoubleAnalysisInput(sw, "AlphaStart", [alpha_start])
    vsp.SetDoubleAnalysisInput(sw, "AlphaEnd", [alpha_end])
    vsp.SetIntAnalysisInput(sw, "AlphaNpts", [alpha_npts])
    vsp.SetDoubleAnalysisInput(sw, "ReCref", [float(fc["reynolds_mac"])])
    vsp.SetDoubleAnalysisInput(sw, "Rho", [fc["atmosphere_isa"]["rho_slug_ft3"]])
    vsp.SetDoubleAnalysisInput(sw, "Vinf", [fc["v_fps"]])
    vsp.SetIntAnalysisInput(sw, "WakeNumIter", [wake_iters])
    vsp.SetIntAnalysisInput(sw, "NCPU", [ncpu])
    if stability:
        vsp.SetIntAnalysisInput(sw, "UnsteadyType", [vsp.STABILITY_DEFAULT])

    vsp.ExecAnalysis(sw)
    clear_vsp_errors(vsp)


def run_flight_case(vsp, cfg, fc, wb, wake_iters=5, ncpu=4, mesh_level=None):
    t0 = time.time()
    vsp.ClearVSPModel()
    vsp.ReadVSPFile(str(MODEL))
    configure_sets(vsp, cfg)
    if mesh_level:
        scale_lifting_mesh(vsp, mesh_level["u_mult"], mesh_level["w_mult"])
        wake_iters = mesh_level["wake_iters"]

    pd = run_parasite_drag(vsp, cfg, fc)
    a = fc["alpha_sweep_deg"]
    exec_vspaero(vsp, cfg, fc, wb, a["start"], a["end"], a["num_pts"],
                 wake_iters=wake_iters, ncpu=ncpu, stability=False)

    polar = parse_polar_file(MODEL.with_suffix(".polar"), pd["CD0_full_airframe"])
    lod = parse_lod_file(MODEL.with_suffix(".lod"))

    # Find peak L/D and stall check summary
    best_pt = max(polar, key=lambda r: r["L_over_D_full"]) if polar else None
    stall_checks = [
        {
            "alpha_deg": v["alpha_deg"],
            "canard_cl_max": v["canard_cl_max"],
            "wing_cl_max": v["wing_cl_max"],
            "canard_leads_stall": v["canard_leads_stall"],
        }
        for _, v in sorted(lod.items(), key=lambda kv: float(kv[0]))
    ]
    return {
        "case_id": fc["id"],
        "description": fc["description"],
        "mesh_level": mesh_level["name"] if mesh_level else "baseline",
        "wb_case": wb["id"],
        "cg_fs_in": wb["cg_fs_in"],
        "cg_x_ft": wb["cg_x_ft"],
        "mach": fc["mach"],
        "altitude_ft": fc["altitude_ft"],
        "cl_required_1g": fc["cl_required_level_1g"],
        "parasite_drag": pd,
        "polar": polar,
        "peak_L_over_D_full": best_pt["L_over_D_full"] if best_pt else None,
        "peak_L_over_D_alpha": best_pt["alpha_deg"] if best_pt else None,
        "stall_progression": stall_checks,
        "spanwise_lod": lod,
        "elapsed_s": round(time.time() - t0, 1),
    }


def run_stability_all_cg(vsp, cfg, fc, ncpu=4):
    """Run VSPAERO stability derivatives at cruise alpha=0 deg across all 3 W&B CG cases."""
    ref = cfg["reference_geometry"]
    results = []
    for wb in cfg["cg_envelope"]["cases"]:
        t0 = time.time()
        vsp.ClearVSPModel()
        vsp.ReadVSPFile(str(MODEL))
        configure_sets(vsp, cfg)
        exec_vspaero(vsp, cfg, fc, wb, 0.0, 0.0, 1, wake_iters=4, ncpu=ncpu, stability=True)
        stab = parse_stab_file(MODEL.with_suffix(".stab"), wb["cg_x_ft"], ref["c_ref_mac_ft"])
        results.append({
            "wb_case": wb["id"],
            "description": wb["description"],
            "weight_lb": wb["total_weight_lb"],
            "cg_fs_in": wb["cg_fs_in"],
            "cg_x_ft": wb["cg_x_ft"],
            "derivatives": stab,
            "elapsed_s": round(time.time() - t0, 1),
        })
        print(f"  [STAB] {wb['id']:18s} FS={wb['cg_fs_in']:6.2f} -> SM={stab['static_margin_pct_mac']}% MAC, NP=FS {stab['neutral_point_fs_in']} in, Cn_b={stab['CN_beta_per_rad']}", flush=True)
    return results


def run_elevator_trim(vsp, cfg, fc, wb, cd0_full, ncpu=4):
    """Sweep canard elevator deflection at cruise alpha=0 deg to solve Cm=0 trim point."""
    deflections = [-10.0, -5.0, 0.0, 5.0, 10.0, 15.0]
    pts = []
    for deg in deflections:
        vsp.ClearVSPModel()
        vsp.ReadVSPFile(str(MODEL))
        configure_sets(vsp, cfg)
        exec_vspaero(vsp, cfg, fc, wb, 0.0, 0.0, 1, wake_iters=4, ncpu=ncpu, elev_deg=deg)
        pol = parse_polar_file(MODEL.with_suffix(".polar"), cd0_full)
        if pol:
            r = pol[0]
            pts.append({
                "elevator_deg": deg,
                "CL": r["CL"],
                "CDi": r["CDi"],
                "CDtot_full": r["CDtot_full"],
                "CMy": r["CMy"],
                "L_over_D_full": r["L_over_D_full"],
            })
            print(f"  [TRIM] de={deg:+5.1f} deg -> CL={r['CL']:.4f} CMy={r['CMy']:+.5f} CDi={r['CDi']:.5f} L/D={r['L_over_D_full']:.2f}", flush=True)

    # Linear interpolation for CMy = 0
    trim_deg = None
    for i in range(len(pts) - 1):
        m0, m1 = pts[i]["CMy"], pts[i + 1]["CMy"]
        if (m0 <= 0 <= m1) or (m1 <= 0 <= m0):
            t = 0.0 if abs(m1 - m0) < 1e-9 else (0.0 - m0) / (m1 - m0)
            trim_deg = round(pts[i]["elevator_deg"] + t * (pts[i + 1]["elevator_deg"] - pts[i]["elevator_deg"]), 2)
            break
    cm_de = None
    if len(pts) >= 2:
        cm_de = round((pts[-1]["CMy"] - pts[0]["CMy"]) / (pts[-1]["elevator_deg"] - pts[0]["elevator_deg"]), 5)
    return {
        "alpha_deg": 0.0,
        "wb_case": wb["id"],
        "points": pts,
        "trim_elevator_deg": trim_deg,
        "CM_delta_e_per_deg": cm_de,
    }


def run_design_sensitivity(vsp, cfg, fc, wb, cd0_full, ncpu=4):
    """Phase 5: Parametric sensitivity study on Canard Incidence, Wing Washout, Winglet Toe-In."""
    experiments = [
        ("canard_incidence", "Canard \u2014 Roncz R1145MS", [("Twist", "XSec_0"), ("Twist", "XSec_1")], [1.0, 1.5, 2.0]),
        ("wing_tip_washout", "Main Wing", [("Twist", "XSec_3")], [-2.0, -2.5, -3.0]),
        ("winglet_toe_in", "Main-wing tip winglets", [("Twist", "XSec_0"), ("Twist", "XSec_1")], [1.0, 1.5, 2.0]),
    ]
    out = {}
    for key, geom_name, parms, values in experiments:
        rows = []
        for val in values:
            vsp.ClearVSPModel()
            vsp.ReadVSPFile(str(MODEL))
            configure_sets(vsp, cfg)
            gid = next(g for g in vsp.FindGeoms() if vsp.GetGeomName(g) == geom_name)
            for p_name, grp in parms:
                pid = vsp.FindParm(gid, p_name, grp)
                if pid:
                    vsp.SetParmVal(pid, val)
            vsp.Update()
            # Evaluate at cruise alpha = 0 deg and 2 deg
            exec_vspaero(vsp, cfg, fc, wb, 0.0, 2.0, 2, wake_iters=4, ncpu=ncpu)
            pol = parse_polar_file(MODEL.with_suffix(".polar"), cd0_full)
            p0 = pol[0] if len(pol) > 0 else {}
            p2 = pol[1] if len(pol) > 1 else {}
            rows.append({
                "value_deg": val,
                "alpha0_CL": p0.get("CL"),
                "alpha0_CDi": p0.get("CDi"),
                "alpha0_CMy": p0.get("CMy"),
                "alpha0_LD": p0.get("L_over_D_full"),
                "alpha2_CL": p2.get("CL"),
                "alpha2_LD": p2.get("L_over_D_full"),
            })
            print(f"  [SENS] {key}={val:+.1f} deg -> a0: CL={p0.get('CL')} CMy={p0.get('CMy')} L/D={p0.get('L_over_D_full')} | a2: L/D={p2.get('L_over_D_full')}", flush=True)
        out[key] = rows
    return out


def main():
    ap = argparse.ArgumentParser(description="COZY Mark IV VSPAERO Engineering Suite")
    ap.add_argument("--case", help="Single flight condition ID")
    ap.add_argument("--all", action="store_true", help="Run all flight conditions")
    ap.add_argument("--mesh-study", action="store_true", help="Run coarse/medium/fine mesh study")
    ap.add_argument("--stability-all-cg", action="store_true", help="Run stability derivatives at all 3 CG cases")
    ap.add_argument("--trim", action="store_true", help="Run cruise elevator trim sweep")
    ap.add_argument("--sensitivity", action="store_true", help="Run parametric design sensitivity study")
    ap.add_argument("--full-suite", action="store_true", help="Execute ALL phases (3, 4, 5) end-to-end")
    ap.add_argument("--wake-iters", type=int, default=5)
    ap.add_argument("--ncpu", type=int, default=4)
    args = ap.parse_args()

    cfg = load_config()
    fc_by_id = {c["id"]: c for c in cfg["flight_conditions"]}
    wb_by_id = {c["id"]: c for c in cfg["cg_envelope"]["cases"]}

    import openvsp as vsp

    report = {
        "schema": "cozy-vspaero-suite/2",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "openvsp_version": vsp.GetVSPVersion(),
        "model": MODEL.name,
        "model_sha256": sha256(MODEL),
        "reference_geometry": cfg["reference_geometry"],
        "mesh_convergence": [],
        "flight_runs": [],
        "stability_by_cg": [],
        "cruise_trim": None,
        "design_sensitivity": {},
    }

    cruise_fc = fc_by_id["cruise_75pct_8000ft"]
    cruise_wb = wb_by_id[cruise_fc["wb_case"]]

    # Phase 3: Mesh convergence study
    if args.mesh_study or args.full_suite:
        print("=== PHASE 3: Mesh Convergence Study (coarse / medium / fine) ===", flush=True)
        for lvl in cfg["vspaero_settings"]["mesh_convergence_levels"]:
            # Fast 3-point alpha sweep (-2, 2, 6 deg) for convergence comparison
            fc_sub = dict(cruise_fc)
            fc_sub["alpha_sweep_deg"] = {"start": -2.0, "end": 6.0, "num_pts": 3}
            res = run_flight_case(vsp, cfg, fc_sub, cruise_wb, ncpu=args.ncpu, mesh_level=lvl)
            p2 = next((r for r in res["polar"] if abs(r["alpha_deg"] - 2.0) < 0.1), {})
            print(f"  [MESH {lvl['name']:6s}] time={res['elapsed_s']}s | a=2: CL={p2.get('CL')} CDi={p2.get('CDi')} L/D={p2.get('L_over_D_full')}", flush=True)
            # Keep compact summary (omit full lod to keep JSON clean)
            res.pop("spanwise_lod", None)
            report["mesh_convergence"].append(res)

    # Phase 4a: Flight condition polars & Canard-First Stall check
    run_cases = []
    if args.full_suite or args.all:
        run_cases = cfg["flight_conditions"]
    elif args.case:
        run_cases = [fc_by_id[args.case]]

    cruise_cd0 = 0.019295
    if run_cases:
        print("=== PHASE 4a: Flight Condition Polars & Canard-First Stall Check ===", flush=True)
        for fc in run_cases:
            wb = wb_by_id[fc["wb_case"]]
            res = run_flight_case(vsp, cfg, fc, wb, wake_iters=args.wake_iters, ncpu=args.ncpu)
            if fc["id"] == "cruise_75pct_8000ft":
                cruise_cd0 = res["parasite_drag"]["CD0_full_airframe"]
            all_canard_first = all(s["canard_leads_stall"] for s in res["stall_progression"] if s["alpha_deg"] >= 4.0)
            print(
                f"  [POLAR] {fc['id']:22s} ({res['elapsed_s']}s) | CD0={res['parasite_drag']['CD0_full_airframe']:.5f} "
                f"| Peak L/D={res['peak_L_over_D_full']} @ a={res['peak_L_over_D_alpha']}° | Canard-1st={all_canard_first}",
                flush=True,
            )
            # Keep full spanwise_lod only for cruise and min_speed to keep JSON crisp
            if fc["id"] not in ("cruise_75pct_8000ft", "min_speed_56kt_sl"):
                res.pop("spanwise_lod", None)
            report["flight_runs"].append(res)

    # Phase 4b: Stability derivatives across all 3 CG cases
    if args.stability_all_cg or args.full_suite:
        print("=== PHASE 4b: Static & Dynamic Stability across all 3 CG Cases ===", flush=True)
        report["stability_by_cg"] = run_stability_all_cg(vsp, cfg, cruise_fc, ncpu=args.ncpu)

    # Phase 4c: Elevator trim sweep in cruise
    if args.trim or args.full_suite:
        print("=== PHASE 4c: Cruise Elevator Trim Curve ===", flush=True)
        report["cruise_trim"] = run_elevator_trim(vsp, cfg, cruise_fc, cruise_wb, cruise_cd0, ncpu=args.ncpu)

    # Phase 5a: Parametric design sensitivity study
    if args.sensitivity or args.full_suite:
        print("=== PHASE 5a: Parametric Design Sensitivity Study ===", flush=True)
        report["design_sensitivity"] = run_design_sensitivity(vsp, cfg, cruise_fc, cruise_wb, cruise_cd0, ncpu=args.ncpu)

    OUT_REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote full VSPAERO report: {OUT_REPORT} ({OUT_REPORT.stat().st_size / 1024:.1f} KiB)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
