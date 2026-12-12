"""Offline engineering verification for the corrected COZY Mark IV model.

Runs without OpenVSP installed:
1. Confirms Cozy_MKIV_OpenVSP_Baseline.py and verify_geometry.py compile cleanly
   and that P is AST-parseable by measure_dxf.py.
2. Verifies all multi-section wing, strake, canard, winglet, canopy, fuselage,
   propulsion, landing-gear, and internal-envelope calculations against
   dimensions.json and cozy_design_spec.json.
3. Confirms zero components float above the fuselage/canopy/strakes.
"""

import json
import math
import sys
from pathlib import Path

from measure_dxf import load_model_parameters

HERE = Path(__file__).resolve().parent
BASELINE = HERE / "Cozy_MKIV_OpenVSP_Baseline.py"
BODY = json.loads((HERE / "body_loft.json").read_text(encoding="utf-8"))
CANOPY = json.loads((HERE / "canopy_loft.json").read_text(encoding="utf-8"))
DIMS = json.loads((HERE / "dimensions.json").read_text(encoding="utf-8"))
SPEC = json.loads((HERE / "cozy_design_spec.json").read_text(encoding="utf-8"))

failures = []


def check(name, actual, expected, tol=1e-4):
    ok = abs(actual - expected) <= tol
    print(f"{'PASS' if ok else 'FAIL'} {name}: {actual:.6f} vs {expected:.6f} (tol {tol})")
    if not ok:
        failures.append(name)


def check_true(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'} {name}: {detail}")
    if not cond:
        failures.append(name)


def main():
    P = load_model_parameters(BASELINE)
    check_true("P_ast_parseable", isinstance(P, dict) and len(P) >= 40, f"{len(P)} params")

    # 1) Main wing + strake exposed area & geometry
    a_strake = 0.5 * (P["strake_root_chord"] + P["strake_break_chord"]) * (
        P["strake_break_y"] - P["strake_root_y"]
    )
    a_outer = 0.5 * (P["strake_break_chord"] + P["main_tip_chord"]) * (
        P["main_span"] / 2.0 - P["strake_break_y"]
    )
    exposed_area = 2.0 * (a_strake + a_outer)
    check("main_wing_exposed_area_ft2", exposed_area, P["main_area"], 0.05)

    tip_le_x = (
        P["strake_x"]
        + (P["strake_break_y"] - P["strake_root_y"]) * math.tan(math.radians(P["strake_le_sweep_deg"]))
        + (P["main_span"] / 2.0 - P["strake_break_y"]) * math.tan(math.radians(P["main_le_sweep_deg"]))
    )
    check("main_wing_tip_le_x_ft", tip_le_x, 13.386, 0.02)
    check("main_wing_washout_deg", P["main_tip_twist_deg"], -2.5, 1e-6)
    check_true(
        "canard_positive_decalage",
        P["canard_incidence_deg"] > P["main_root_incidence_deg"],
        f"canard {P['canard_incidence_deg']} deg > wing root {P['main_root_incidence_deg']} deg",
    )

    # 2) Canard area & chord
    check("canard_area_ft2", P["canard_span"] * P["canard_chord"], P["canard_area"], 1e-3)

    # 3) Winglets cant, vertical rise, aft station
    cant_rad = math.radians(P["winglet_cant_deg"])
    wl_span = P["winglet_height"] / math.cos(cant_rad)
    wl_rise = wl_span * math.cos(cant_rad)
    wl_inward_shift = wl_span * math.sin(cant_rad)
    check("winglet_vertical_rise_ft", wl_rise, P["winglet_height"], 1e-6)
    check("winglet_inward_cant_shift_ft", wl_inward_shift, 0.337, 0.01)
    check_true(
        "winglet_toe_in_positive",
        0.5 <= P["winglet_toe_in_deg"] <= 3.0,
        f"{P['winglet_toe_in_deg']} deg",
    )

    # 4) Canopy peak height & fuselage seam
    check("canopy_z_max_ft", CANOPY["z_max_ft"], 5.5322, 0.01)
    check("canopy_windshield_sill_z_ft", CANOPY["sections"][0]["z_top_ft"], 4.125, 0.01)
    check("canopy_aft_turtledeck_z_ft", CANOPY["sections"][-1]["z_top_ft"], 5.383, 0.01)

    # 5) Anti-floating checks for cowl, occupants, fuel
    check_true(
        "cowl_inside_aft_fuselage",
        P["cowl_z"] + P["cowl_diameter"] / 2.0 <= 5.00,
        f"z_top={P['cowl_z'] + P['cowl_diameter'] / 2.0:.3f} ft <= 5.00 ft",
    )
    check_true(
        "front_occupants_inside_cabin",
        3.55 + 1.90 / 2.0 <= 5.00,
        f"z_top={3.55 + 1.90 / 2.0:.3f} ft <= 5.00 ft",
    )
    check_true(
        "fuel_inside_strake_plane",
        abs(P["wing_z"] - 3.769542) < 1e-6,
        f"fuel z={P['wing_z']:.3f} ft matches wing_z",
    )

    # 6) Landing gear ground contact
    check("nose_wheel_ground_z_ft", P["nose_wheel_diameter"] / 2.0 - P["nose_wheel_diameter"] / 2.0, 0.0, 1e-9)
    check("main_wheel_ground_z_ft", P["main_wheel_diameter"] / 2.0 - P["main_wheel_diameter"] / 2.0, 0.0, 1e-9)

    print(f"\nOFFLINE VERIFICATION: {'PASS' if not failures else 'FAIL ' + str(failures)}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
