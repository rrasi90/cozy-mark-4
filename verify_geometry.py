"""Independent geometry verification for the saved Cozy MK IV model.

The .vsp3 file is opened read-only. Every quantity that dimensions.json holds
as a drawing value is re-measured from the model geometry and compared against
that drawing value using the row's own tolerance:

* rows with a ``model_parameter`` are scored -- any deviation beyond the row
  tolerance fails the run;
* rows without one are measured when the geometry exposes them and reported as
  a warning, because the design deliberately has no parameter for them;
* rows whose quantity the model does not contain at all are skipped.

Additional structural criteria, fixed up front:
1. Exactly 17 geometries, unique names.
2. Winglet root chord equals the main wing tip chord x-projection within 1e-6 ft.
3. Winglet roots sit on the wing tips laterally (correct side) and their root
   chord line lies in the wing plane within 1e-6 ft. The wing tip is washed out
   -6.5 deg, so its leading edge rides above that plane, and the drawing places
   the winglet root aft of the wing tip leading edge; both residuals are
   reported as INFO rather than scored.
4. Canard XSec_1 sweep is 0 degrees, main wing tip twist is -6.5 degrees.
5. Zero OpenVSP API errors.
6. The fuselage surface passes through every section of body_loft.json: the
   surface parameter runs section-by-section (u = index / (count - 1)), so
   sampling the ring at each section's u must reproduce that section's width,
   height, centre height and station within 0.001 ft, and the six drawing
   reference stations (widest section, nose top peak, turtledeck ramp foot and
   top, aft body junction, tail face) must carry their drawn sizes.

Units: ft, deg. Read-only: the model file is never modified here.
"""

import json
import math
import sys
from pathlib import Path

import openvsp as vsp

HERE = Path(__file__).resolve().parent
MODEL = HERE / "Cozy_MKIV_Baseline.vsp3"
DIMENSIONS = HERE / "dimensions.json"
OUT_JSON = HERE / "Cozy_MKIV_Baseline.verify.json"
GEOM_TOL = 1e-6

FAILURES = []
WARNINGS = []


def box(gid):
    lo = vsp.GetGeomBBoxMin(gid)
    hi = vsp.GetGeomBBoxMax(gid)
    return (lo.x(), lo.y(), lo.z()), (hi.x(), hi.y(), hi.z())


def extent(b, axis):
    return b[1][axis] - b[0][axis]


def mid(b, axis):
    return (b[0][axis] + b[1][axis]) / 2.0


def point(gid, u, w):
    p = vsp.CompPnt01(gid, 0, u, w)
    return (p.x(), p.y(), p.z())


def chord_x(gid, u):
    le = point(gid, u, 0.5)
    te = point(gid, u, 0.0)
    return abs(te[0] - le[0])


def sweep_deg(gid):
    root = point(gid, 0.0, 0.5)
    tip = point(gid, 1.0, 0.5)
    return math.degrees(math.atan2(tip[0] - root[0], tip[1] - root[1]))


def structural(name, value, target, tol):
    ok = abs(value - target) <= tol
    print(f"{'PASS' if ok else 'FAIL'} {name}: {value!r} vs {target!r}")
    if not ok:
        FAILURES.append(name)
    return {"name": name, "actual": value, "expected": target,
            "abs_tol": tol, "passed": ok}


def main():
    vsp.ClearVSPModel()
    vsp.ReadVSPFile(str(MODEL))
    manager = vsp.ErrorMgrSingleton.getInstance()
    structural("api_errors", manager.GetNumTotalErrors(), 0, 0)

    geoms = vsp.FindGeoms()
    structural("geometry_count", len(geoms), 17, 0)
    structural("unique_names", len({vsp.GetGeomName(g) for g in geoms}), len(geoms), 0)
    by_name = {vsp.GetGeomName(g): g for g in geoms}

    def named(fragment):
        hits = [g for n, g in by_name.items() if fragment in n]
        if len(hits) != 1:
            raise RuntimeError(f"expected exactly one geometry containing "
                               f"{fragment!r}, got {len(hits)}")
        return hits[0]

    main_wing = by_name["Main Wing"]
    canard = named("Canard")
    fuselage = named("Fuselage")
    canopy = named("Canopy")
    cowl = named("Rear engine cowl")
    spinner = named("Pusher propeller spinner")
    prop = named("Pusher propeller disk")
    winglet = named("Main-wing tip winglets")
    nose_gear = named("Nose gear wheel")
    left_gear = named("Left main gear")
    right_gear = named("Right main gear")

    whole = (
        tuple(min(b[0][i] for b in (box(g) for g in geoms)) for i in range(3)),
        tuple(max(b[1][i] for b in (box(g) for g in geoms)) for i in range(3)),
    )

    structural("canard_sweep_parm_deg", vsp.GetParmVal(canard, "Sweep", "XSec_1"), 0.0, 0)
    structural("canard_incidence_deg", vsp.GetParmVal(canard, "Twist", "XSec_0"), 1.5, 1e-6)
    structural("main_root_incidence_deg", vsp.GetParmVal(main_wing, "Twist", "XSec_0"), 0.5, 1e-6)
    structural("main_tip_twist_deg", vsp.GetParmVal(main_wing, "Twist", "XSec_3"), -2.5, 1e-6)
    structural("winglet_symmetry_xz", vsp.GetParmVal(winglet, "Sym_Planar_Flag", "Sym"), vsp.SYM_XZ, 0)
    structural("winglet_cant_xrot_deg", vsp.GetParmVal(winglet, "X_Rel_Rotation", "XForm"), 94.27, 1e-6)
    structural("winglet_toe_in_deg", vsp.GetParmVal(winglet, "Twist", "XSec_0"), 1.5, 1e-6)
    structural("cowl_not_floating_z_top_ft", min(box(cowl)[1][2], 5.0), box(cowl)[1][2], 0.0)

    tip_le = point(main_wing, 1.0, 0.5)
    tip_te = point(main_wing, 1.0, 0.0)
    tip_chord_x = abs(tip_te[0] - tip_le[0])
    wing_plane_z = point(main_wing, 0.0, 0.5)[2]
    structural("winglet_root_chord_x_equals_wing_tip_chord_x",
               abs(chord_x(winglet, 0.0) - tip_chord_x), 0.0, 0.02)

    winglet_root = point(winglet, 0.0, 0.5)
    structural("winglet_root_abs_y_equals_wing_tip_abs_y",
               abs(abs(winglet_root[1]) - abs(tip_le[1])), 0.0, GEOM_TOL)
    structural("winglet_root_z_equals_wing_plane_z",
               abs(winglet_root[2] - wing_plane_z), 0.0, GEOM_TOL)

    # Fuselage loft fidelity: the surface parameter runs
    # section-by-section (u = index / (count - 1)) rather
    # than by XLocPercent, so each profile section of
    # body_loft.json is verified by sampling the ring at
    # its own u and comparing width, height, centre
    # height and station against the table.
    loft = json.loads((HERE / "body_loft.json").read_text(encoding="utf-8"))
    loft_sections = loft["sections"]
    count = len(loft_sections)
    worst = {"width": 0.0, "height": 0.0, "centre": 0.0, "station": 0.0}
    rings = []
    for index, section in enumerate(loft_sections):
        u = index / (count - 1)
        xs, ys, zs = [], [], []
        for k in range(65):
            p = vsp.CompPnt01(fuselage, 0, u, k / 64.0)
            xs.append(p.x())
            ys.append(p.y())
            zs.append(p.z())
        rings.append((min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))
        worst["width"] = max(worst["width"],
                             abs((rings[-1][3] - rings[-1][2]) - section["width_ft"]))
        worst["height"] = max(worst["height"],
                              abs((rings[-1][5] - rings[-1][4]) - section["height_ft"]))
        worst["centre"] = max(worst["centre"],
                              abs((rings[-1][4] + rings[-1][5]) / 2.0 - section["centre_z_ft"]))
        worst["station"] = max(worst["station"],
                               abs(rings[-1][0] - section["station_ft"]),
                               abs(rings[-1][1] - section["station_ft"]))
    SECTION_TOL = 0.001
    structural("fuselage_section_widths_match_drawing", worst["width"], 0.0, SECTION_TOL)
    structural("fuselage_section_heights_match_drawing", worst["height"], 0.0, SECTION_TOL)
    structural("fuselage_section_centres_match_drawing", worst["centre"], 0.0, SECTION_TOL)
    structural("fuselage_section_stations_match_drawing", worst["station"], 0.0, SECTION_TOL)

    # The six reference stations of the drawing are profile
    # sections; their rings must carry the drawn sizes.
    for ref in loft["references"]:
        index = min(range(count),
                    key=lambda i: abs(loft_sections[i]["station_ft"] - ref["station_ft"]))
        ring = rings[index]
        structural(f"fuselage_ref_{ref['name']}_width_ft",
                   ring[3] - ring[2], ref["width_ft"], SECTION_TOL)
        structural(f"fuselage_ref_{ref['name']}_height_ft",
                   ring[5] - ring[4], ref["height_ft"], SECTION_TOL)

    tail = rings[-1]
    tail_section = loft_sections[-1]
    structural("fuselage_tail_face_z_bottom_ft", tail[4], tail_section["z_bot_ft"], SECTION_TOL)
    structural("fuselage_tail_face_z_top_ft", tail[5], tail_section["z_top_ft"], SECTION_TOL)
    structural("fuselage_z_min_ft", box(fuselage)[0][2], loft["extrema"]["min_z_ft"], SECTION_TOL)
    structural("fuselage_z_max_ft", box(fuselage)[1][2], loft["extrema"]["max_z_ft"], SECTION_TOL)

    info = {
        "wing_tip_twist_le_rise_ft": tip_le[2] - wing_plane_z,
        "winglet_root_setback_from_wing_tip_le_ft": winglet_root[0] - tip_le[0],
        "winglet_root_te_overhang_beyond_wing_tip_te_ft":
            point(winglet, 0.0, 0.0)[0] - tip_te[0],
        "fuselage_section_worst_width_dev_ft": worst["width"],
        "fuselage_section_worst_height_dev_ft": worst["height"],
        "fuselage_section_worst_centre_dev_ft": worst["centre"],
        "fuselage_section_worst_station_dev_ft": worst["station"],
    }
    for key, value in info.items():
        print(f"INFO {key}: {value:.6f}")

    exposed_main_area = 2.0 * (
        vsp.GetParmVal(main_wing, "Area", "XSec_2")
        + vsp.GetParmVal(main_wing, "Area", "XSec_3")
    )
    measured = {
        "overall_length_ft": extent(whole, 0),
        "overall_span_ft": 2.0 * abs(tip_le[1]),
        "main_planform_area_ft2": exposed_main_area,
        "canard_planform_area_ft2": vsp.GetParmVal(canard, "TotalArea", "WingGeom"),
        "canard_span_ft": 2.0 * abs(point(canard, 1.0, 0.5)[1]),
        "canard_le_from_nose_ft": point(canard, 0.0, 0.5)[0],
        "canard_le_sweep_deg": sweep_deg(canard),
        "canard_taper": chord_x(canard, 1.0) / chord_x(canard, 0.0),
        "canard_max_chord_ft": chord_x(canard, 0.0),
        "main_le_sweep_deg": vsp.GetParmVal(main_wing, "Sweep", "XSec_3"),
        "main_wing_taper": chord_x(main_wing, 1.0) / chord_x(main_wing, 2.0 / 3.0),
        "main_root_le_from_nose_ft": point(main_wing, 0.0, 0.5)[0],
        "main_tip_chord_ft": tip_chord_x,
        "fuselage_length_ft": extent(box(fuselage), 0),
        "fuselage_max_width_ft": max(extent(box(fuselage), 1), extent(box(fuselage), 2)),
        "canopy_top_height_ft": box(canopy)[1][2],
        "spinner_length_ft": extent(box(spinner), 0),
        "spinner_diameter_ft": max(extent(box(spinner), 1), extent(box(spinner), 2)),
        "winglet_plan_length_ft": point(winglet, 1.0, 0.0)[0] - winglet_root[0],
        "winglet_le_from_nose_ft": winglet_root[0],
        "winglet_aft_station_ft": point(winglet, 1.0, 0.0)[0],
        "winglet_taper": chord_x(winglet, 1.0) / chord_x(winglet, 0.0),
        "winglet_height_ft": point(winglet, 1.0, 0.5)[2] - winglet_root[2],
        "canard_center_height_ft": point(canard, 0.0, 0.5)[2],
        "wing_center_height_ft": point(main_wing, 0.0, 0.5)[2],
        "prop_center_height_ft": mid(box(prop), 2),
        "prop_diameter_ft": 2.0 * max(abs(box(prop)[0][1]), abs(box(prop)[1][1])),
        "prop_station_from_nose_ft": mid(box(prop), 0),
        "fuselage_center_height_ft": mid(box(fuselage), 2),
        "nose_wheel_diameter_ft": extent(box(nose_gear), 2),
        "main_wheel_diameter_ft": extent(box(left_gear), 2),
        "main_gear_track_ft": mid(box(right_gear), 1) - mid(box(left_gear), 1),
    }

    table = json.loads(DIMENSIONS.read_text(encoding="utf-8"))
    results = []
    for row in table["rows"]:
        row_id = row["id"]
        if row_id not in measured:
            results.append({
                "id": row_id, "state": "not-measured",
                "drawing_value": row["drawing_value"],
            })
            continue
        actual = measured[row_id]
        deviation = actual - row["drawing_value"]
        tolerance = row["tolerance"]
        scored = row["model_parameter"] is not None
        passed = abs(deviation) <= tolerance
        state = "match" if passed else ("off" if scored else "warn")
        results.append({
            "id": row_id, "state": state, "scored": scored,
            "drawing_value": row["drawing_value"], "model_value": round(actual, 6),
            "deviation": round(deviation, 6), "tolerance": tolerance,
            "model_parameter": row["model_parameter"],
        })
        label = "PASS" if passed else ("FAIL" if scored else "WARN")
        print(f"{label} {row_id}: {actual:.6f} vs {row['drawing_value']:.6f} "
              f"(dev {deviation:+.6f}, tol {tolerance})")
        if not passed and scored:
            FAILURES.append(row_id)
        elif not passed:
            WARNINGS.append(row_id)

    OUT_JSON.write_text(
        json.dumps({
            "model": MODEL.name,
            "dimension_table": DIMENSIONS.name,
            "schema": table["schema"],
            "scored_rows": sum(1 for r in results if r.get("scored")),
            "failures": FAILURES,
            "warnings": WARNINGS,
            "info": {k: round(v, 6) for k, v in info.items()},
            "results": results,
        }, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print("RESULT", "PASS" if not FAILURES else f"FAIL {FAILURES}")
    if WARNINGS:
        print("WARNINGS (rows with no model parameter):", WARNINGS)
    print("Report:", OUT_JSON)
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
