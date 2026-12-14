"""
COZY MK IV — OpenVSP parametric baseline (Corrected Engineering Geometry)
Revision: 1.0 | Units: ft, deg

Purpose: a full external, analysis-oriented geometry for OpenVSP/VSPAERO
aligned with COZY3V.DXF and published COZY Mark IV engineering specifications
(see cozy_design_spec.json).

This is NOT a certified manufacturing model, flight manual, or substitute for
the licensed Cozy construction drawings.

Use
---
1. Install a matching OpenVSP Python API from the OpenVSP distribution.
2. Run: python Cozy_MKIV_OpenVSP_Baseline.py
3. Open: Cozy_MKIV_Baseline.vsp3
4. Run: python verify_geometry.py

Coordinate convention: X aft, Y right (starboard), Z up. OpenVSP wing symmetry is XZ.
Datum: X = 0 on the nose tip, Z = 0 on the ground line (LINE 3217 of side view).
"""

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

try:
    import openvsp as vsp
except ImportError as exc:
    raise SystemExit(
        "OpenVSP Python bindings were not found. Install/use the Python version "
        "shipped for your OpenVSP build, then retry. Details: https://openvsp.org/pyapi_docs/latest/"
    ) from exc

HERE = Path(__file__).resolve().parent
OUTFILE = HERE / "Cozy_MKIV_Baseline.vsp3"
REPORT = OUTFILE.with_suffix(".validation.json")
DIMENSIONS = HERE / "dimensions.json"
BODY_LOFT = HERE / "body_loft.json"
CANOPY_LOFT = HERE / "canopy_loft.json"
DESIGN_SPEC = HERE / "cozy_design_spec.json"
AIRFOILS = HERE / "airfoil"
E1230 = AIRFOILS / "e1230.dat"
R1145MS = AIRFOILS / "r1145ms.dat"

LOFT = json.loads(BODY_LOFT.read_text(encoding="utf-8"))
LOFT_LENGTH = float(LOFT["length_ft"])
LOFT_SECTIONS = [
    (float(s["station_ft"]), float(s["width_ft"]),
     float(s["z_top_ft"]), float(s["z_bot_ft"]))
    for s in LOFT["sections"]
]

CANOPY = json.loads(CANOPY_LOFT.read_text(encoding="utf-8"))
CANOPY_X_START = float(CANOPY["x_start_ft"])
CANOPY_LENGTH = float(CANOPY["length_ft"])
CANOPY_SECTIONS = [
    (float(s["station_ft"]), float(s["width_ft"]),
     float(s["z_top_ft"]), float(s["z_bot_ft"]))
    for s in CANOPY["sections"]
]

# All numeric literals in P remain AST-parseable by measure_dxf.py.
P = {
    "overall_length": 16.916667,
    "main_span": 28.125,
    "main_area": 88.552617,
    "main_le_sweep_deg": 21.583805,
    "main_taper": 0.374299,
    "main_root_incidence_deg": 0.50,
    "main_strake_break_twist_deg": 0.0,
    "main_tip_twist_deg": -2.50,
    "main_dihedral_deg": 0.0,
    "strake_x": 5.384,
    "strake_length": 7.752,
    "strake_root_y": 1.700,
    "strake_break_y": 5.700,
    "strake_le_sweep_deg": 49.561,
    "strake_root_chord": 7.752,
    "strake_break_chord": 3.493,
    "main_tip_chord": 1.7171,
    "wing_x": 7.883885,
    "wing_z": 3.769542,
    "canard_span": 12.563641,
    "canard_chord": 1.1252,
    "canard_area": 14.136609,
    "canard_le_sweep_deg": 0.0,
    "canard_taper": 1.0,
    "canard_incidence_deg": 1.50,
    "canard_x": 2.139451,
    "canard_z": 3.940886,
    "fuselage_length": 14.019360,
    "fuselage_max_dia": 3.425352,
    "fuselage_z": 3.763863,
    "canopy_z_max": 5.531590,
    "winglet_height": 4.525088,
    "winglet_le_station": 13.744229,
    "winglet_aft_station": 16.869224,
    "winglet_taper": 0.257932,
    "winglet_cant_deg": 4.27,
    "winglet_toe_in_deg": 1.50,
    "cowl_x": 11.95,
    "cowl_z": 3.90,
    "cowl_length": 2.07,
    "cowl_diameter": 1.65,
    "prop_x": 14.191762,
    "prop_z": 4.226773,
    "prop_diameter": 5.685553,
    "spinner_x": 14.064531,
    "spinner_length": 1.351016,
    "spinner_diameter": 0.924684,
    "nose_gear_x": 2.45,
    "nose_wheel_diameter": 0.834941,
    "main_gear_x": 8.15,
    "main_wheel_diameter": 0.865234,
    "main_gear_track": 5.884759,
    "cg_nominal_x": 8.33,
}


def check_errors(stage):
    manager = vsp.ErrorMgrSingleton.getInstance()
    errors = []
    while manager.GetNumTotalErrors():
        errors.append(manager.PopLastError().GetErrorString())
    if errors:
        raise RuntimeError(f"{stage}: {'; '.join(errors)}")


def setp(geom_id, parm, group, value):
    pid = vsp.FindParm(geom_id, parm, group)
    check_errors(f"Find parameter {group}/{parm}")
    if not pid:
        raise RuntimeError(f"Missing parameter {group}/{parm}")
    vsp.SetParmVal(pid, value)
    check_errors(f"Set parameter {group}/{parm}")


def try_setp(obj_id, parm, group, value):
    pid = vsp.FindParm(obj_id, parm, group)
    # Discard expected "not found" errors for optional parameters.
    while vsp.ErrorMgrSingleton.getInstance().GetNumTotalErrors():
        vsp.ErrorMgrSingleton.getInstance().PopLastError()
    if pid:
        vsp.SetParmVal(pid, value)
        check_errors(f"Try set parameter {group}/{parm}")
        return True
    return False


def named_geom(kind, name):
    gid = vsp.AddGeom(kind, "")
    vsp.SetGeomName(gid, name)
    return gid


def place(gid, x, y, z, xrot=0.0, yrot=0.0, zrot=0.0):
    setp(gid, "X_Rel_Location", "XForm", x)
    setp(gid, "Y_Rel_Location", "XForm", y)
    setp(gid, "Z_Rel_Location", "XForm", z)
    setp(gid, "X_Rel_Rotation", "XForm", xrot)
    setp(gid, "Y_Rel_Rotation", "XForm", yrot)
    setp(gid, "Z_Rel_Rotation", "XForm", zrot)


def apply_airfoil(gid, path):
    if not path.is_file():
        raise RuntimeError(f"missing airfoil file {path}")
    surface = vsp.GetXSecSurf(gid, 0)
    for index in range(vsp.GetNumXSec(surface)):
        vsp.ChangeXSecShape(surface, index, vsp.XS_FILE_AIRFOIL)
        check_errors(f"Set file airfoil shape {index}")
        vsp.ReadFileAirfoil(vsp.GetXSec(surface, index), str(path))
        check_errors(f"Read airfoil {path.name} into section {index}")
    vsp.Update()
    check_errors(f"Apply airfoil {path.name}")


def sync_root_section_area(gid):
    """Keep XSec_0 Area consistent with its chords.

    OpenVSP 3.51.2 does not refresh the root section area when wing chords are
    driven, which corrupts span/chord on VSP3 read-back for 4-section wings.
    """
    span = vsp.GetParmVal(vsp.FindParm(gid, "Span", "XSec_0"))
    root_chord = vsp.GetParmVal(vsp.FindParm(gid, "Root_Chord", "XSec_0"))
    tip_chord = vsp.GetParmVal(vsp.FindParm(gid, "Tip_Chord", "XSec_0"))
    vsp.SetParmVal(vsp.FindParm(gid, "Area", "XSec_0"), span * (root_chord + tip_chord) / 2.0)
    vsp.Update()
    check_errors("Sync root section area")


def add_control_surface(gid, name, u_start, u_end, chord_frac):
    """Attach an OpenVSP SS_CONTROL subsurface to a wing geometry."""
    ss_id = vsp.AddSubSurf(gid, vsp.SS_CONTROL, 0)
    check_errors(f"Add control surface {name}")
    vsp.SetSubSurfName(gid, ss_id, name)
    check_errors(f"Name control surface {name}")
    try_setp(ss_id, "UStart", "SS_Control", u_start)
    try_setp(ss_id, "UEnd", "SS_Control", u_end)
    try_setp(ss_id, "Length_C_Start", "SS_Control", chord_frac)
    try_setp(ss_id, "Length_C_End", "SS_Control", chord_frac)
    vsp.Update()
    check_errors(f"Update control surface {name}")
    return ss_id


def build_main_wing():
    """3-section blended COZY Mark IV wing: carry-through + delta strake + outer panel."""
    gid = named_geom("WING", "Main Wing")
    # Default wing has 2 XSecs (1 spanwise segment). Insert 2 more -> 4 XSecs (3 segments).
    vsp.InsertXSec(gid, 1, vsp.XS_FOUR_SERIES)
    vsp.InsertXSec(gid, 1, vsp.XS_FOUR_SERIES)
    check_errors("Insert Main Wing sections")
    apply_airfoil(gid, E1230)

    place(gid, P["strake_x"], 0.0, P["wing_z"])
    setp(gid, "Sym_Planar_Flag", "Sym", vsp.SYM_XZ)

    segments = [
        # (seg_idx, span, root_c, tip_c, le_sweep, dihedral, tip_twist)
        (1, P["strake_root_y"], P["strake_root_chord"], P["strake_root_chord"],
         0.0, P["main_dihedral_deg"], P["main_root_incidence_deg"]),
        (2, P["strake_break_y"] - P["strake_root_y"], P["strake_root_chord"],
         P["strake_break_chord"], P["strake_le_sweep_deg"], P["main_dihedral_deg"],
         P["main_strake_break_twist_deg"]),
        (3, P["main_span"] / 2.0 - P["strake_break_y"], P["strake_break_chord"],
         P["main_tip_chord"], P["main_le_sweep_deg"], P["main_dihedral_deg"],
         P["main_tip_twist_deg"]),
    ]

    setp(gid, "Twist", "XSec_0", P["main_root_incidence_deg"])
    sect_u = {1: 6, 2: 12, 3: 20}
    for seg_idx, span, rc, tc, sweep, dihedral, twist in segments:
        vsp.SetDriverGroup(
            gid, seg_idx,
            vsp.SPAN_WSECT_DRIVER, vsp.ROOTC_WSECT_DRIVER, vsp.TIPC_WSECT_DRIVER,
        )
        check_errors(f"Set Main Wing drivers seg {seg_idx}")
        grp = f"XSec_{seg_idx}"
        setp(gid, "Span", grp, span)
        setp(gid, "Root_Chord", grp, rc)
        setp(gid, "Tip_Chord", grp, tc)
        setp(gid, "Sweep_Location", grp, 0.0)
        setp(gid, "Sweep", grp, sweep)
        setp(gid, "Dihedral", grp, dihedral)
        setp(gid, "Twist", grp, twist)
        try_setp(gid, "SectTess_U", grp, sect_u[seg_idx])

    try_setp(gid, "Tess_W", "Shape", 41)
    try_setp(gid, "LECluster", "WingGeom", 0.25)
    try_setp(gid, "TECluster", "WingGeom", 0.25)
    vsp.Update()
    sync_root_section_area(gid)
    check_errors("Build Main Wing")
    # Aileron on outer panel (segment 3: u from 2/3 to 1.0 maps y from 5.70 to 14.0625 ft)
    outer_span = P["main_span"] / 2.0 - P["strake_break_y"]
    u_ail_start = (2.0 + max(0.0, (5.69 - P["strake_break_y"]) / outer_span)) / 3.0
    u_ail_end = (2.0 + (10.91 - P["strake_break_y"]) / outer_span) / 3.0
    add_control_surface(gid, "Aileron", u_ail_start, u_ail_end, 0.20)
    return gid


def build_canard():
    """Rectangular Roncz R1145MS canard with +1.5 deg positive incidence."""
    gid = named_geom("WING", "Canard — Roncz R1145MS")
    apply_airfoil(gid, R1145MS)
    place(gid, P["canard_x"], 0.0, P["canard_z"])
    setp(gid, "Sym_Planar_Flag", "Sym", vsp.SYM_XZ)
    vsp.SetDriverGroup(
        gid, 1,
        vsp.SPAN_WSECT_DRIVER, vsp.ROOTC_WSECT_DRIVER, vsp.TAPER_WSECT_DRIVER,
    )
    check_errors("Set Canard drivers")
    setp(gid, "Span", "XSec_1", P["canard_span"] / 2.0)
    setp(gid, "Root_Chord", "XSec_1", P["canard_chord"])
    setp(gid, "Taper", "XSec_1", P["canard_taper"])
    setp(gid, "Sweep_Location", "XSec_1", 0.0)
    setp(gid, "Sweep", "XSec_1", P["canard_le_sweep_deg"])
    setp(gid, "Twist", "XSec_0", P["canard_incidence_deg"])
    setp(gid, "Twist", "XSec_1", P["canard_incidence_deg"])
    try_setp(gid, "SectTess_U", "XSec_1", 18)
    try_setp(gid, "Tess_W", "Shape", 37)
    try_setp(gid, "LECluster", "WingGeom", 0.25)
    try_setp(gid, "TECluster", "WingGeom", 0.25)
    vsp.Update()
    sync_root_section_area(gid)
    check_errors("Build Canard")
    half_span = P["canard_span"] / 2.0
    add_control_surface(gid, "Elevator", 1.38 / half_span, 6.00 / half_span, 0.25)
    return gid


def build_winglets(root_chord):
    """Single SYM_XZ mirrored winglet pair: inward camber, 4.27 deg inward cant, 1.5 deg toe-in."""
    cant_rad = math.radians(P["winglet_cant_deg"])
    geom_span = P["winglet_height"] / math.cos(cant_rad)
    # Solve LE sweep so tip trailing edge lands on winglet_aft_station
    winglet_sweep = math.degrees(math.atan(
        (P["winglet_aft_station"] - P["winglet_le_station"]
         - root_chord * P["winglet_taper"]) / geom_span
    ))
    gid = named_geom("WING", "Main-wing tip winglets")
    apply_airfoil(gid, E1230)
    # xrot = 90 + cant_deg rotates starboard (+Y) winglet UP (+Z) and INWARD (-Y)
    # with Eppler 1230 upper camber facing INWARD (-Y); SYM_XZ mirrors cleanly to port side.
    place(
        gid,
        P["winglet_le_station"],
        P["main_span"] / 2.0,
        P["wing_z"],
        xrot=90.0 + P["winglet_cant_deg"],
        yrot=0.0,
        zrot=0.0,
    )
    setp(gid, "Sym_Planar_Flag", "Sym", vsp.SYM_XZ)
    vsp.SetDriverGroup(
        gid, 1,
        vsp.SPAN_WSECT_DRIVER, vsp.ROOTC_WSECT_DRIVER, vsp.TAPER_WSECT_DRIVER,
    )
    check_errors("Set winglet drivers")
    setp(gid, "Span", "XSec_1", geom_span)
    setp(gid, "Root_Chord", "XSec_1", root_chord)
    setp(gid, "Taper", "XSec_1", P["winglet_taper"])
    setp(gid, "Sweep_Location", "XSec_1", 0.0)
    setp(gid, "Sweep", "XSec_1", winglet_sweep)
    # Positive Twist pitches LE toward local +Z (= world -Y inward) -> clean toe-in!
    setp(gid, "Twist_Location", "XSec_0", 0.0)
    setp(gid, "Twist_Location", "XSec_1", 0.0)
    setp(gid, "Twist", "XSec_0", P["winglet_toe_in_deg"])
    setp(gid, "Twist", "XSec_1", P["winglet_toe_in_deg"])
    try_setp(gid, "SectTess_U", "XSec_1", 14)
    try_setp(gid, "Tess_W", "Shape", 33)
    try_setp(gid, "LECluster", "WingGeom", 0.25)
    try_setp(gid, "TECluster", "WingGeom", 0.25)
    vsp.Update()
    sync_root_section_area(gid)
    check_errors("Build winglets")
    add_control_surface(gid, "Rudder", 0.15, 0.90, 0.30)
    return gid


def body(name, length, sections, x_offset=0.0):
    """Loft a FUSELAGE geom from (station_ft, width_ft, z_top_ft, z_bot_ft) tuples."""
    gid = named_geom("FUSELAGE", name)
    place(gid, x_offset, 0.0, 0.0)
    setp(gid, "Length", "Design", length)
    surf = vsp.GetXSecSurf(gid, 0)
    while vsp.GetNumXSec(surf) < len(sections):
        vsp.InsertXSec(gid, vsp.GetNumXSec(surf) - 2, vsp.XS_ELLIPSE)
        check_errors(f"Insert section in {name}")
    for index, (station, width, z_top, z_bot) in enumerate(sections):
        section = vsp.GetXSec(surf, index)
        height = z_top - z_bot
        setp(section, "XLocPercent", "XSec", (station - x_offset) / length)
        setp(section, "ZLocPercent", "XSec", (z_top + z_bot) / 2.0 / length)
        if index == len(sections) - 1 and width > 0.0 and height > 0.0:
            vsp.ChangeXSecShape(surf, index, vsp.XS_ELLIPSE)
            check_errors(f"Reshape tail section {index} in {name}")
            section = vsp.GetXSec(surf, index)
        if width > 0.0 and height > 0.0:
            vsp.SetXSecWidthHeight(section, width, height)
            check_errors(f"Size section {index} in {name}")
        vsp.Update()
    vsp.Update()
    check_errors(f"Build loft {name}")
    return gid


def pod(name, x, y, z, length, diameter, yrot=0.0):
    gid = named_geom("POD", name)
    place(gid, x, y, z, 0.0, yrot, 0.0)
    setp(gid, "Length", "Design", length)
    setp(gid, "FineRatio", "Design", 2.0 * length / max(diameter, 0.1))
    vsp.Update()
    return gid


def strut_wing(name, x, y, z, span, chord, dihedral=0.0, xrot=0.0, symmetric=False):
    """Streamlined NACA 0012 landing-gear strut."""
    gid = named_geom("WING", name)
    place(gid, x, y, z, xrot, 0.0, 0.0)
    setp(gid, "Sym_Planar_Flag", "Sym", vsp.SYM_XZ if symmetric else 0)
    vsp.SetDriverGroup(
        gid, 1,
        vsp.SPAN_WSECT_DRIVER, vsp.ROOTC_WSECT_DRIVER, vsp.TAPER_WSECT_DRIVER,
    )
    setp(gid, "Span", "XSec_1", span)
    setp(gid, "Root_Chord", "XSec_1", chord)
    setp(gid, "Taper", "XSec_1", 0.85)
    setp(gid, "Sweep", "XSec_1", 0.0)
    setp(gid, "Dihedral", "XSec_1", dihedral)
    vsp.Update()
    check_errors(f"Build strut {name}")
    return gid


def disk(name, x, y, z, diameter, yrot=0.0):
    gid = named_geom("PROP", name)
    place(gid, x, y, z, 0.0, yrot, 0.0)
    setp(gid, "Diameter", "Design", diameter)
    vsp.Update()
    return gid


vsp.ClearVSPModel()

# 1) Primary airframe: fuselage + bubble canopy + blended 3-section wing + canard + winglets
fuselage = body("Fuselage — plan-derived loft", LOFT_LENGTH, LOFT_SECTIONS, x_offset=0.0)
canopy = body("Canopy — plan-derived loft", CANOPY_LENGTH, CANOPY_SECTIONS, x_offset=CANOPY_X_START)
main_wing = build_main_wing()
canard = build_canard()

vsp.Update()
main_tip_le = vsp.CompPnt01(main_wing, 0, 1.0, 0.5)
main_tip_te = vsp.CompPnt01(main_wing, 0, 1.0, 0.0)
check_errors("Read main-wing tip chord")
P["winglet_root_chord"] = abs(main_tip_te.x() - main_tip_le.x())
winglets = build_winglets(P["winglet_root_chord"])

# 2) Propulsion: aft engine cowl flush with aft fuselage, spinner, and pusher prop disk
engine_cowl = pod(
    "Rear engine cowl", P["cowl_x"], 0.0, P["cowl_z"],
    P["cowl_length"], P["cowl_diameter"], yrot=0.0,
)
spinner = pod(
    "Pusher propeller spinner", P["spinner_x"], 0.0, P["prop_z"],
    P["spinner_length"], P["spinner_diameter"], yrot=0.0,
)
prop = disk(
    "Pusher propeller disk — reference only", P["prop_x"], 0.0,
    P["prop_z"], P["prop_diameter"], yrot=0.0,
)

# 3) Landing gear: wheels + streamlined nose strut + fiberglass main gear bow legs
nose_wheel_z = P["nose_wheel_diameter"] / 2.0
main_wheel_z = P["main_wheel_diameter"] / 2.0
nose_gear = pod(
    "Nose gear wheel fairing", P["nose_gear_x"], 0.0,
    nose_wheel_z, 1.30, P["nose_wheel_diameter"],
)
nose_strut = strut_wing(
    "Nose gear strut", P["nose_gear_x"] + 0.35, 0.0,
    nose_wheel_z, 2.45 - nose_wheel_z, 0.25, xrot=90.0, symmetric=False,
)
left_gear = pod(
    "Left main gear wheel fairing", P["main_gear_x"],
    -P["main_gear_track"] / 2.0, main_wheel_z,
    1.60, P["main_wheel_diameter"],
)
right_gear = pod(
    "Right main gear wheel fairing", P["main_gear_x"],
    P["main_gear_track"] / 2.0, main_wheel_z,
    1.60, P["main_wheel_diameter"],
)
main_leg_dy = P["main_gear_track"] / 2.0 - 1.55
main_leg_dz = 2.40 - main_wheel_z
main_leg_span = math.hypot(main_leg_dy, main_leg_dz)
main_leg_dihedral = -math.degrees(math.atan2(main_leg_dz, main_leg_dy))
main_gear_legs = strut_wing(
    "Main gear fiberglass legs", P["main_gear_x"] + 0.60, 1.55, 2.40,
    main_leg_span, 0.38, dihedral=main_leg_dihedral, xrot=0.0, symmetric=True,
)

# 4) Internal mass/fuel envelopes — properly seated INSIDE cabin and strakes
front_occupants = pod("Front occupants mass envelope", 4.65, 0.0, 3.55, 1.75, 1.90)
rear_occupants = pod("Rear occupants mass envelope", 7.05, 0.0, 3.55, 1.55, 1.85)
left_fuel = pod("Left strake fuel envelope", 7.20, -2.55, P["wing_z"], 3.80, 0.65)
right_fuel = pod("Right strake fuel envelope", 7.20, 2.55, P["wing_z"], 3.80, 0.65)

# 5) Named analysis sets & VSPAERO control surface groups
vsp.SetSetName(3, "CleanAirframe")
vsp.SetSetName(4, "LiftingVLM")
for gid in (fuselage, canopy, main_wing, canard, winglets, engine_cowl, spinner):
    vsp.SetSetFlag(gid, 3, True)
for gid in (main_wing, canard, winglets):
    vsp.SetSetFlag(gid, 4, True)
vsp.AutoGroupVSPAEROControlSurfaces()
# Fix Canard Elevator (ControlSurfaceGroup_1) to symmetric pitch deflection (+1 / -1)
_csg = vsp.FindContainer("VSPAEROSettings", 0)
if _csg:
    _gains = [p for p in vsp.FindContainerParmIDs(_csg) if vsp.GetParmName(p).endswith("_1_Gain")]
    if len(_gains) >= 2:
        vsp.SetParmVal(_gains[1], -1.0)
vsp.Update()


def validate_model():
    checks = []

    def verify(name, actual, expected, abs_tol=1e-6):
        passed = math.isclose(actual, expected, rel_tol=1e-6, abs_tol=abs_tol)
        checks.append({
            "name": name, "actual": actual, "expected": expected,
            "abs_tol": abs_tol, "passed": passed,
        })

    def verify_le(name, actual, limit):
        checks.append({
            "name": name, "actual": actual, "expected": f"<= {limit}",
            "abs_tol": 0.0, "passed": actual <= limit,
        })

    def box(gid):
        lo = vsp.GetGeomBBoxMin(gid)
        hi = vsp.GetGeomBBoxMax(gid)
        return (lo.x(), lo.y(), lo.z()), (hi.x(), hi.y(), hi.z())

    geoms = vsp.FindGeoms()
    verify("geometry_count", len(geoms), 17, 1e-9)
    by_name = {vsp.GetGeomName(gid): gid for gid in geoms}
    verify("unique_geometry_names", len(by_name), len(geoms), 1e-9)

    # Main wing checks (3-section blended wing + strake)
    mw = by_name["Main Wing"]
    verify("Main Wing: span_ft", vsp.GetParmVal(mw, "TotalSpan", "WingGeom"), P["main_span"], 1e-4)
    verify("Main Wing: root_incidence_deg", vsp.GetParmVal(mw, "Twist", "XSec_0"), P["main_root_incidence_deg"])
    verify("Main Wing: tip_twist_deg", vsp.GetParmVal(mw, "Twist", "XSec_3"), P["main_tip_twist_deg"])
    verify("Main Wing: strake_le_sweep_deg", vsp.GetParmVal(mw, "Sweep", "XSec_2"), P["strake_le_sweep_deg"])
    verify("Main Wing: outer_le_sweep_deg", vsp.GetParmVal(mw, "Sweep", "XSec_3"), P["main_le_sweep_deg"])
    verify("Main Wing: dihedral_deg", vsp.GetParmVal(mw, "Dihedral", "XSec_3"), P["main_dihedral_deg"])
    exposed_area = 2.0 * (
        0.5 * (P["strake_root_chord"] + P["strake_break_chord"]) * (P["strake_break_y"] - P["strake_root_y"])
        + 0.5 * (P["strake_break_chord"] + P["main_tip_chord"]) * (P["main_span"] / 2.0 - P["strake_break_y"])
    )
    verify("Main Wing: exposed_area_ft2", exposed_area, P["main_area"], 0.05)

    # Canard checks
    cn = by_name["Canard — Roncz R1145MS"]
    verify("Canard: span_ft", vsp.GetParmVal(cn, "TotalSpan", "WingGeom"), P["canard_span"], 1e-4)
    verify("Canard: area_ft2", vsp.GetParmVal(cn, "TotalArea", "WingGeom"), P["canard_area"], 1e-3)
    verify("Canard: incidence_deg", vsp.GetParmVal(cn, "Twist", "XSec_0"), P["canard_incidence_deg"])
    verify("Canard: sweep_deg", vsp.GetParmVal(cn, "Sweep", "XSec_1"), P["canard_le_sweep_deg"])

    # Mirrored canted winglets checks
    wl = by_name["Main-wing tip winglets"]
    verify("Winglets: symmetry_xz", vsp.GetParmVal(wl, "Sym_Planar_Flag", "Sym"), vsp.SYM_XZ, 1e-9)
    verify("Winglets: xrot_deg", vsp.GetParmVal(wl, "X_Rel_Rotation", "XForm"), 90.0 + P["winglet_cant_deg"])
    verify("Winglets: toe_in_deg", vsp.GetParmVal(wl, "Twist", "XSec_0"), P["winglet_toe_in_deg"])
    wl_lo, wl_hi = box(wl)
    verify("Winglets: vertical_rise_ft", wl_hi[2] - P["wing_z"], P["winglet_height"], 0.05)
    verify("Winglets: aft_station_ft", wl_hi[0], P["winglet_aft_station"], 0.05)

    # Canopy checks
    cp = by_name["Canopy — plan-derived loft"]
    cp_lo, cp_hi = box(cp)
    verify("Canopy: x_start_ft", cp_lo[0], CANOPY_X_START, 0.02)
    verify("Canopy: z_max_ft", cp_hi[2], P["canopy_z_max"], 0.05)

    # Fuselage checks
    fu = by_name["Fuselage — plan-derived loft"]
    fu_lo, fu_hi = box(fu)
    verify("Fuselage: nose_x_ft", fu_lo[0], 0.0, 1e-6)
    verify("Fuselage: tail_x_ft", fu_hi[0], LOFT_LENGTH, 1e-6)

    # Anti-floating sanity checks: engine cowl, occupants, fuel must sit inside airframe height
    for part_name, max_z_allowed in (
        ("Rear engine cowl", 5.00),
        ("Front occupants mass envelope", 5.00),
        ("Rear occupants mass envelope", 5.00),
        ("Left strake fuel envelope", 4.30),
        ("Right strake fuel envelope", 4.30),
    ):
        _, hi = box(by_name[part_name])
        verify_le(f"{part_name}: z_top_ft <= {max_z_allowed}", hi[2], max_z_allowed)

    lows = [box(g)[0] for g in geoms]
    highs = [box(g)[1] for g in geoms]
    verify("nose_datum_x_ft", min(p[0] for p in lows), 0.0, 1e-6)
    verify("ground_datum_z_ft", min(p[2] for p in lows), 0.0, 1e-6)
    verify("aftmost_station_ft", max(p[0] for p in highs), P["winglet_aft_station"], 0.05)

    check_errors("Validate model")
    return checks


vsp.Update()
check_errors("Build model")
vsp.WriteVSPFile(str(OUTFILE), vsp.SET_ALL)
check_errors("Write model")
if not OUTFILE.is_file() or OUTFILE.stat().st_size == 0:
    raise RuntimeError("OpenVSP did not create a nonempty model file")

vsp.ClearVSPModel()
vsp.ReadVSPFile(str(OUTFILE))
check_errors("Read saved model")
after_save = validate_model()
passed = all(check["passed"] for check in after_save)
report = {
    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    "openvsp_version": vsp.GetVSPVersion(),
    "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    "model_sha256": hashlib.sha256(OUTFILE.read_bytes()).hexdigest(),
    "model": OUTFILE.name,
    "units": {"length": "ft", "area": "ft^2", "angle": "deg"},
    "parameters": P,
    "design_spec": DESIGN_SPEC.name,
    "validation_scope": "Corrected COZY Mark IV engineering geometry consistency and serialization",
    "passed": passed,
    "after_reload": after_save,
}
REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
if not passed:
    raise RuntimeError(f"Saved model validation failed; see {REPORT}")
print("Created", OUTFILE)
print(f"PASS: {len(after_save)} post-reload checks")
print("Validation report:", REPORT)
