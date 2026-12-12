"""Offline verification for flight_conditions.json and run_vspaero_baseline.py."""

import ast
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FC_FILE = HERE / "flight_conditions.json"
BASELINE = HERE / "Cozy_MKIV_OpenVSP_Baseline.py"

failures = []


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'} {name}: {detail}")
    if not cond:
        failures.append(name)


def extract_baseline_geom_names():
    """Verify every CleanAirframe + excluded geom name exists in Cozy_MKIV_OpenVSP_Baseline.py."""
    src = BASELINE.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(BASELINE))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ("named_geom", "body", "pod", "strut_wing", "disk"):
                # named_geom(kind, name) -> arg 1; others(name, ...) -> arg 0
                idx = 1 if node.func.id == "named_geom" else 0
                if len(node.args) > idx and isinstance(node.args[idx], ast.Constant) and isinstance(node.args[idx].value, str):
                    names.add(node.args[idx].value)
    return names


def main():
    cfg = json.loads(FC_FILE.read_text(encoding="utf-8"))
    ref = cfg["reference_geometry"]
    check("S_ref_matches_exposed_wing", abs(ref["S_ref_ft2"] - 88.55) < 0.05, f"{ref['S_ref_ft2']} ft^2")
    check("b_ref_matches_span", abs(ref["b_ref_ft"] - 28.125) < 1e-4, f"{ref['b_ref_ft']} ft")
    check("MAC_reasonable", 3.5 <= ref["c_ref_mac_ft"] <= 5.0, f"{ref['c_ref_mac_ft']} ft")

    # Verify all W&B cases are within approved FS 97..102 in envelope and <= 2050 lb gross
    cg_env = cfg["cg_envelope"]
    for c in cg_env["cases"]:
        w_sum = sum(i["weight_lb"] for i in c["items"])
        mom = sum(i["weight_lb"] * i["arm_fs_in"] for i in c["items"])
        cg_calc = mom / w_sum
        check(
            f"WB_{c['id']}_weight_and_cg",
            abs(w_sum - c["total_weight_lb"]) < 0.1
            and abs(cg_calc - c["cg_fs_in"]) < 0.02
            and 97.0 <= cg_calc <= 102.0
            and w_sum <= 2050.0,
            f"W={w_sum:.1f} lb, CG=FS {cg_calc:.2f} in ({c['cg_x_ft']} ft)",
        )

    # Verify all flight conditions have consistent q, Mach, Re, and CL_req
    for fc in cfg["flight_conditions"]:
        atm = fc["atmosphere_isa"]
        q_calc = 0.5 * atm["rho_slug_ft3"] * (fc["v_fps"] ** 2)
        cl_calc = fc["weight_lb"] / (q_calc * ref["S_ref_ft2"])
        check(
            f"FC_{fc['id']}_aero_consistency",
            abs(q_calc - fc["q_psf"]) < 0.2
            and abs(cl_calc - fc["cl_required_level_1g"]) < 0.005
            and 0.05 < fc["mach"] < 0.40
            and fc["reynolds_mac"] > 1_000_000,
            f"q={q_calc:.1f} psf, CL_req={cl_calc:.3f}, M={fc['mach']}",
        )

    # Verify CleanAirframe + excluded names match the 17 geometries in Cozy_MKIV_OpenVSP_Baseline.py
    baseline_names = extract_baseline_geom_names()
    vs = cfg["vspaero_settings"]
    clean = set(vs["clean_airframe_geoms"])
    excl = set(vs["excluded_from_clean_set"])
    check("clean_and_excluded_disjoint", clean.isdisjoint(excl), f"{len(clean)} clean + {len(excl)} excluded")
    check(
        "all_17_geoms_accounted_for",
        (clean | excl) == baseline_names and len(baseline_names) == 17,
        f"matched {len(clean | excl)}/{len(baseline_names)} baseline geoms",
    )

    print(f"\nVSPAERO SETUP VERIFICATION: {'PASS' if not failures else 'FAIL ' + str(failures)}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
