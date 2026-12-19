#!/usr/bin/env python3
"""Generate a high-accuracy, studio-rendered interactive 3D HTML viewer for the COZY Mark IV.

Authoritative project sources:
  - body_loft.json         : 38 fuselage loft stations (x=0..14.01936 ft)
  - canopy_loft.json       : 15 canopy loft stations (x=3.526..9.500 ft, z_max=5.532 ft)
  - airfoil/e1230.dat      : Modified Eppler 1230 (Lednicer format: 52 upper, 44 lower)
  - airfoil/r1145ms.dat    : Roncz R1145MS (Lednicer format: 63 upper, 113 lower)
  - cozy_design_spec.json  : Wing/canard/winglet/control/propulsion/gear/envelope specs
  - flight_conditions.json : Reference MAC, CG envelope, and 3 W&B cases

Project coordinate frame: X = aft from nose (ft), Y = starboard/right (ft), Z = up from ground (ft).
Three.js mapping: three.x = X, three.y = Z (up), three.z = Y (right).
"""
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "cozy_mark4_view.html"


# ---------------------------------------------------------------------------
# Airfoil & Math Helpers
# ---------------------------------------------------------------------------
def load_lednicer_airfoil(path: Path):
    """Parse a Lednicer .dat file (line 2 has 'N_upper N_lower', both LE->TE)."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    counts = [int(float(tok)) for tok in lines[1].split()[:2]]
    n_up, n_lo = counts[0], counts[1]
    coords = []
    for ln in lines[2:]:
        parts = ln.split()
        if len(parts) == 2:
            try:
                coords.append((float(parts[0]), float(parts[1])))
            except ValueError:
                pass
    upper = sorted(coords[:n_up], key=lambda p: p[0])
    lower = sorted(coords[n_up:n_up + n_lo], key=lambda p: p[0])
    return upper, lower


def interp_1d(seq, x):
    if x <= seq[0][0]:
        return seq[0][1]
    if x >= seq[-1][0]:
        return seq[-1][1]
    lo, hi = 0, len(seq) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if seq[mid][0] <= x:
            lo = mid
        else:
            hi = mid
    x0, y0 = seq[lo]
    x1, y1 = seq[hi]
    t = 0.0 if x1 == x0 else (x - x0) / (x1 - x0)
    return y0 + t * (y1 - y0)


def sample_airfoil_loop(upper, lower, n_per_side=32, x_start=0.0, x_end=1.0):
    """Cosine-clustered closed airfoil loop from TE (x_end) -> LE (x_start) -> TE (x_end).

    Ordering: upper surface from x_end down to x_start, then lower surface from x_start up to x_end.
    Returns list of (fx, fy) in normalized chord coordinates.
    """
    xs = []
    for i in range(n_per_side + 1):
        theta = math.pi * i / n_per_side
        u = 0.5 * (1.0 - math.cos(theta))  # 0 -> 1 clustered at both ends
        xs.append(x_start + u * (x_end - x_start))

    loop = []
    # Upper surface: LE -> TE
    for x in xs:
        loop.append((x, interp_1d(upper, x)))
    # Lower surface: TE -> LE (skip duplicate endpoints)
    for x in reversed(xs[1:-1]):
        loop.append((x, interp_1d(lower, x)))
    return loop


def naca0012_loop(n_per_side=18):
    """Symmetric NACA 0012 loop for streamlined landing gear struts."""
    def yt(x):
        return 0.60 * (0.2969 * math.sqrt(max(x, 0.0)) - 0.1260 * x
                       - 0.3516 * x * x + 0.2843 * x ** 3 - 0.1036 * x ** 4)
    xs = [0.5 * (1.0 - math.cos(math.pi * i / n_per_side)) for i in range(n_per_side + 1)]
    loop = [(x, yt(x)) for x in xs]
    loop += [(x, -yt(x)) for x in reversed(xs[1:-1])]
    return loop


def to_three(x, y, z):
    """Map project (X aft, Y right, Z up) to Three.js [x, y_up, z_right]."""
    return [round(x, 4), round(z, 4), round(y, 4)]


def wing_ring(x_le, y_pos, z_pos, chord, twist_deg, loop, twist_loc=0.25):
    """Generate a 3D airfoil ring in the X-Z plane at span station y_pos.

    Positive twist pitches LE up (+Z).
    """
    a = math.radians(twist_deg)
    ca, sa = math.cos(a), math.sin(a)
    px = twist_loc * chord
    ring = []
    for fx, fy in loop:
        dx = fx * chord - px
        dz = fy * chord
        # Positive nose-up twist: LE (dx<0) moves +Z => dz' = -dx*sin(a) + dz*cos(a)
        rx = dx * ca + dz * sa
        rz = -dx * sa + dz * ca
        ring.append((x_le + px + rx, y_pos, z_pos + rz))
    return ring


def make_loft_mesh(name, group, mat_key, rings, cap_start=True, cap_end=True,
                   flip_winding=False, pivot=None, axis=None, control=None):
    """Create a smooth lofted triangle mesh from equal-length rings.

    End caps use separate vertices so smooth normals never bleed across flat caps.
    """
    n_rings = len(rings)
    n_pts = len(rings[0])
    verts = []
    faces = []

    for r_idx, ring in enumerate(rings):
        base = len(verts)
        for x, y, z in ring:
            verts.append(to_three(x, y, z))
        if r_idx > 0:
            prev = base - n_pts
            for i in range(n_pts):
                j = (i + 1) % n_pts
                a, b, c, d = prev + i, prev + j, base + j, base + i
                if flip_winding:
                    faces.append([a, c, b])
                    faces.append([a, d, c])
                else:
                    faces.append([a, b, c])
                    faces.append([a, c, d])

    def add_cap(ring, invert):
        # Skip degenerate point rings
        cx = sum(p[0] for p in ring) / n_pts
        cy = sum(p[1] for p in ring) / n_pts
        cz = sum(p[2] for p in ring) / n_pts
        max_r = max(math.hypot(p[0] - cx, p[1] - cy, p[2] - cz) for p in ring)
        if max_r < 0.003:
            return
        center_idx = len(verts)
        verts.append(to_three(cx, cy, cz))
        ring_base = len(verts)
        for x, y, z in ring:
            verts.append(to_three(x, y, z))
        for i in range(n_pts):
            j = (i + 1) % n_pts
            if invert ^ flip_winding:
                faces.append([center_idx, ring_base + j, ring_base + i])
            else:
                faces.append([center_idx, ring_base + i, ring_base + j])

    if cap_start:
        add_cap(rings[0], True)
    if cap_end:
        add_cap(rings[-1], False)

    # Flatten for compact JSON
    flat_v = []
    for v in verts:
        flat_v.extend(v)
    flat_f = []
    for f in faces:
        flat_f.extend(f)

    rec = {
        "name": name,
        "group": group,
        "mat": mat_key,
        "v": flat_v,
        "i": flat_f,
    }
    if pivot is not None:
        rec["pivot"] = to_three(*pivot)
    if axis is not None:
        # axis is a direction vector in project (X, Y, Z) -> Three (x, z, y)
        ax, ay, az = axis
        norm = math.hypot(ax, ay, az) or 1.0
        rec["axis"] = [round(ax / norm, 5), round(az / norm, 5), round(ay / norm, 5)]
    if control is not None:
        rec["control"] = control
    return rec


def lerp(a, b, t):
    return a + (b - a) * t


def interp_wing_station(secs, y_target):
    """Linearly interpolate (le_x, chord, twist) at spanwise station y_target."""
    for i in range(len(secs) - 1):
        y0, le0, c0, tw0 = secs[i]
        y1, le1, c1, tw1 = secs[i + 1]
        if y0 - 1e-6 <= y_target <= y1 + 1e-6:
            t = 0.0 if abs(y1 - y0) < 1e-9 else (y_target - y0) / (y1 - y0)
            return lerp(le0, le1, t), lerp(c0, c1, t), lerp(tw0, tw1, t)
    _, le, c, tw = secs[-1]
    return le, c, tw


def build_pod_rings(x0, y0, z0, length, diameter, n_circ=28, fineness_nose=0.25, fineness_tail=0.35):
    """Smooth aerodynamic teardrop / pod body of revolution along +X."""
    r_max = diameter / 2.0
    # Cosine stations from 0 to 1
    n_u = 18
    rings = []
    for idx in range(n_u + 1):
        u = 0.5 * (1.0 - math.cos(math.pi * idx / n_u))
        if u < fineness_nose:
            s = u / fineness_nose
            r = r_max * math.sqrt(max(0.0, 1.0 - (1.0 - s) ** 2))
        elif u > 1.0 - fineness_tail:
            s = (1.0 - u) / fineness_tail
            r = r_max * (s ** 0.72)
        else:
            r = r_max
        r = max(r, 0.002)
        x = x0 + u * length
        ring = [(x, y0 + r * math.cos(2 * math.pi * k / n_circ),
                 z0 + r * math.sin(2 * math.pi * k / n_circ))
                for k in range(n_circ)]
        rings.append(ring)
    return rings


# ---------------------------------------------------------------------------
# Full Aircraft Builder
# ---------------------------------------------------------------------------
def build_aircraft_data():
    spec = json.loads((HERE / "cozy_design_spec.json").read_text(encoding="utf-8"))
    fc_data = json.loads((HERE / "flight_conditions.json").read_text(encoding="utf-8"))
    body_secs = json.loads((HERE / "body_loft.json").read_text(encoding="utf-8"))["sections"]
    canopy_secs = json.loads((HERE / "canopy_loft.json").read_text(encoding="utf-8"))["sections"]

    e1230_up, e1230_lo = load_lednicer_airfoil(HERE / "airfoil/e1230.dat")
    r1145_up, r1145_lo = load_lednicer_airfoil(HERE / "airfoil/r1145ms.dat")

    e1230_full = sample_airfoil_loop(e1230_up, e1230_lo, n_per_side=32)
    r1145_full = sample_airfoil_loop(r1145_up, r1145_lo, n_per_side=28)
    e1230_ctrl = sample_airfoil_loop(e1230_up, e1230_lo, n_per_side=12, x_start=0.80, x_end=1.0)
    r1145_ctrl = sample_airfoil_loop(r1145_up, r1145_lo, n_per_side=12, x_start=0.75, x_end=1.0)
    e1230_rud = sample_airfoil_loop(e1230_up, e1230_lo, n_per_side=12, x_start=0.70, x_end=1.0)
    strut_prof = naca0012_loop(14)

    meshes = []
    cg = spec["corrected_geometry"]

    # ------------------------------------------------------------------
    # 1. Fuselage (38 stations from body_loft.json, 48-seg smooth loft)
    # ------------------------------------------------------------------
    fu_rings = []
    n_fu = 48
    for s in body_secs:
        x = s["station_ft"]
        hw = max(s["half_width_ft"], 0.002)
        zt, zb = s["z_top_ft"], s["z_bot_ft"]
        cz = 0.5 * (zt + zb)
        hh = max(0.5 * (zt - zb), 0.002)
        ring = []
        for k in range(n_fu):
            t = 2.0 * math.pi * k / n_fu
            # Subtle super-ellipse flattening on lower belly (characteristic COZY flat bottom)
            ct, st = math.cos(t), math.sin(t)
            if st < 0:
                y = hw * math.copysign(abs(ct) ** 0.88, ct)
                z = cz + hh * math.copysign(abs(st) ** 0.88, st)
            else:
                y = hw * ct
                z = cz + hh * st
            ring.append((x, y, z))
        fu_rings.append(ring)
    meshes.append(make_loft_mesh(
        "بدنه اصلی (Fuselage Loft)", "airframe", "composite_white",
        fu_rings, cap_start=False, cap_end=True,
    ))

    # Livery accent stripe along fuselage sides (navy blue COZY speed stripe)
    for side_fa, sgn in (("راست", 1), ("چپ", -1)):
        stripe_rings = []
        for s in body_secs[4:-1]:
            x = s["station_ft"]
            hw = s["half_width_ft"]
            if hw < 0.25:
                continue
            zt, zb = s["z_top_ft"], s["z_bot_ft"]
            cz = 0.5 * (zt + zb)
            hh = 0.5 * (zt - zb)
            # Thin ribbon spanning angles -6 deg to +6 deg on the side
            ring = []
            for deg in (-6.0, 0.0, 6.0, 0.0):
                t = math.radians(deg)
                off = 0.008 if deg != 0.0 else 0.011
                y = sgn * (hw * math.cos(t) + off)
                z = cz + hh * math.sin(t) + 0.08
                ring.append((x, y, z))
            stripe_rings.append(ring)
        if len(stripe_rings) >= 2:
            meshes.append(make_loft_mesh(
                f"نوار رنگ بدنه ({side_fa})", "livery", "livery_navy",
                stripe_rings, cap_start=True, cap_end=True, flip_winding=(sgn < 0),
            ))

    # ------------------------------------------------------------------
    # 2. Smooth Bubble Canopy (canopy_loft.json) + Frame + Interior
    # ------------------------------------------------------------------
    # Subdivide canopy_loft stations for ultra-smooth glass reflection
    sub_can = []
    for i in range(len(canopy_secs) - 1):
        a, b = canopy_secs[i], canopy_secs[i + 1]
        steps = 3 if i < 4 else 2
        for k in range(steps):
            t = k / steps
            sub_can.append({
                "x": lerp(a["station_ft"], b["station_ft"], t),
                "w": lerp(a["width_ft"], b["width_ft"], t),
                "zt": lerp(a["z_top_ft"], b["z_top_ft"], t),
                "zb": lerp(a["z_bot_ft"], b["z_bot_ft"], t),
            })
    last_c = canopy_secs[-1]
    sub_can.append({"x": last_c["station_ft"], "w": last_c["width_ft"],
                    "zt": last_c["z_top_ft"], "zb": last_c["z_bot_ft"]})

    can_rings = []
    n_can = 32
    for s in sub_can:
        hw = max(s["w"] / 2.0, 0.002)
        zb, zt = s["zb"], s["zt"]
        h = max(zt - zb, 0.002)
        ring = []
        # Full smooth closed arch: top dome (0..pi) + tucked lower sill
        for k in range(n_can):
            u = k / n_can
            if u <= 0.75:
                ang = math.pi * (u / 0.75)  # 0 (right sill) -> pi (left sill)
                y = hw * math.cos(ang)
                z = zb + h * math.sin(ang)
            else:
                v = (u - 0.75) / 0.25  # 0 (left sill) -> 1 (right sill)
                y = lerp(-hw, hw, v)
                z = zb - 0.06 * math.sin(math.pi * v)
            ring.append((s["x"], y, z))
        can_rings.append(ring)

    meshes.append(make_loft_mesh(
        "کانوپی شیشه‌ای (Canopy Loft)", "canopy", "canopy_glass",
        can_rings, cap_start=False, cap_end=True,
    ))

    # Dark canopy frame sill rail (left & right)
    for side_fa, sgn in (("راست", 1), ("چپ", -1)):
        rail_rings = []
        for s in sub_can[1:]:
            hw = s["w"] / 2.0
            zb = s["zb"]
            r = 0.045
            ring = [(s["x"], sgn * (hw + r * math.cos(2 * math.pi * k / 10)),
                     zb + r * math.sin(2 * math.pi * k / 10)) for k in range(10)]
            rail_rings.append(ring)
        meshes.append(make_loft_mesh(
            f"فریم کانوپی ({side_fa})", "canopy", "dark_carbon",
            rail_rings, cap_start=True, cap_end=True,
        ))

    # Cockpit interior: instrument panel (FS 40 in = 3.333 ft -> actually canopy starts at 3.53 ft, panel sits at x=4.05 ft)
    # and 4 sculpted seats visible through the tinted canopy
    panel_rings = [
        [(4.10, -1.05, 3.35), (4.10, 1.05, 3.35), (4.10, 0.95, 4.18), (4.10, -0.95, 4.18)],
        [(4.26, -1.05, 3.35), (4.26, 1.05, 3.35), (4.26, 0.95, 4.18), (4.26, -0.95, 4.18)],
    ]
    meshes.append(make_loft_mesh(
        "داشبورد کابین (Instrument Panel)", "canopy", "interior_dark",
        panel_rings, cap_start=True, cap_end=True,
    ))
    for row_name, sx, sy_off in (("جلو", 5.25, 0.62), ("عقب", 7.45, 0.56)):
        for sgn in (1, -1):
            yc = sgn * sy_off
            seat_rings = [
                [(sx - 0.55, yc - 0.36, 2.75), (sx - 0.55, yc + 0.36, 2.75),
                 (sx - 0.55, yc + 0.36, 2.95), (sx - 0.55, yc - 0.36, 2.95)],
                [(sx + 0.15, yc - 0.36, 2.75), (sx + 0.15, yc + 0.36, 2.75),
                 (sx + 0.15, yc + 0.36, 2.95), (sx + 0.15, yc - 0.36, 2.95)],
                [(sx + 0.52, yc - 0.34, 3.88), (sx + 0.52, yc + 0.34, 3.88),
                 (sx + 0.32, yc + 0.34, 3.98), (sx + 0.32, yc - 0.34, 3.98)],
            ]
            meshes.append(make_loft_mesh(
                f"صندلی کابین ({row_name})", "canopy", "seat_leather",
                seat_rings, cap_start=True, cap_end=True,
            ))

    # ------------------------------------------------------------------
    # 3. Main Wing (3-section blended Eppler 1230) + Articulated Ailerons
    # ------------------------------------------------------------------
    wing = cg["main_wing"]
    wing_z = wing["z_ft"]
    w_secs = [(s["y_ft"], s["le_x_ft"], s["chord_ft"], s["twist_deg"]) for s in wing["sections"]]

    # Dense spanwise stations for crisp strake transition & smooth washout
    y_stations = [
        0.0, 1.7,
        2.5, 3.5, 4.6, 5.7,
        7.5, 9.5, 11.5, 13.0, 14.0625,
    ]
    for side_fa, sgn in (("راست", 1), ("چپ", -1)):
        rings = []
        for y in y_stations:
            le, ch, tw = interp_wing_station(w_secs, y)
            rings.append(wing_ring(le, sgn * y, wing_z, ch, tw, e1230_full))
        w_mesh = make_loft_mesh(
            f"بال اصلی ({side_fa} — E1230)", "wings", "composite_white",
            rings, cap_start=True, cap_end=True, flip_winding=(sgn < 0),
        )
        w_mesh["aeroSurface"] = "wing"
        meshes.append(w_mesh)

        # Articulated Aileron (y = 5.69..10.91 ft, 20% chord)
        ail = wing["aileron"]
        y0, y1 = ail["y_start_ft"], ail["y_end_ft"]
        le0, c0, tw0 = interp_wing_station(w_secs, y0)
        le1, c1, tw1 = interp_wing_station(w_secs, y1)
        # Slightly offset (0.008 ft) so control surface seam is crisply visible
        ail_rings = [
            wing_ring(le0 + 0.005, sgn * y0, wing_z, c0, tw0, e1230_ctrl),
            wing_ring(le1 + 0.005, sgn * y1, wing_z, c1, tw1, e1230_ctrl),
        ]
        # Hinge line at 80% chord
        hx0, hx1 = le0 + 0.80 * c0, le1 + 0.80 * c1
        pivot = (0.5 * (hx0 + hx1), sgn * 0.5 * (y0 + y1), wing_z)
        axis = (hx1 - hx0, sgn * (y1 - y0), 0.0)
        meshes.append(make_loft_mesh(
            f"الرون بال ({side_fa})", "controls", "control_accent",
            ail_rings, cap_start=True, cap_end=True, flip_winding=(sgn < 0),
            pivot=pivot, axis=axis, control={"type": "aileron", "sign": sgn},
        ))

    # ------------------------------------------------------------------
    # 4. Canard (Roncz R1145MS, +1.5 deg) + Articulated Elevators
    # ------------------------------------------------------------------
    can = cg["canard"]
    can_half = can["span_ft"] / 2.0
    for side_fa, sgn in (("راست", 1), ("چپ", -1)):
        rings = [
            wing_ring(can["x_ft"], sgn * can_half * (k / 12.0), can["z_ft"], can["chord_ft"], can["incidence_deg"], r1145_full)
            for k in range(13)
        ]
        c_mesh = make_loft_mesh(
            f"کانارد ({side_fa} — R1145MS)", "wings", "composite_white",
            rings, cap_start=True, cap_end=True, flip_winding=(sgn < 0),
        )
        c_mesh["aeroSurface"] = "canard"
        meshes.append(c_mesh)

        # Articulated Elevator (y = 1.38..6.00 ft, 25% chord)
        el = can["elevator"]
        ey0, ey1 = el["y_start_ft"], el["y_end_ft"]
        el_rings = [
            wing_ring(can["x_ft"] + 0.004, sgn * ey0, can["z_ft"], can["chord_ft"], can["incidence_deg"], r1145_ctrl),
            wing_ring(can["x_ft"] + 0.004, sgn * ey1, can["z_ft"], can["chord_ft"], can["incidence_deg"], r1145_ctrl),
        ]
        hx = can["x_ft"] + 0.75 * can["chord_ft"]
        pivot = (hx, sgn * 0.5 * (ey0 + ey1), can["z_ft"])
        axis = (0.0, 1.0, 0.0)
        meshes.append(make_loft_mesh(
            f"الویتور کانارد ({side_fa})", "controls", "control_accent",
            el_rings, cap_start=True, cap_end=True, flip_winding=(sgn < 0),
            pivot=pivot, axis=axis, control={"type": "elevator", "sign": 1},
        ))

    # ------------------------------------------------------------------
    # 5. Winglets (Exact OpenVSP cant 4.27 deg inward, sweep to 16.869 ft,
    #    1.5 deg toe-in, Eppler 1230 upper camber facing INWARD) + Rudders
    # ------------------------------------------------------------------
    wg = cg["winglets"]
    cant_rad = math.radians(wg["inward_cant_deg"])
    geom_span = wg["height_ft"] / math.cos(cant_rad)
    w_rc = wg["root_chord_ft"]
    w_tc = w_rc * wg["taper"]
    le_dx_total = (wg["aft_station_ft"] - wg["root_x_ft"] - w_tc)
    toe_rad = math.radians(wg["toe_in_deg"])

    def winglet_ring(u, sgn, loop):
        """Build a winglet cross-section at span fraction u in [0, 1].

        Inward unit normal for starboard (sgn=+1) is -Y; for port (sgn=-1) is +Y.
        Upper camber (+fy) points INWARD (-sgn * Y).
        Positive toe-in rotates LE inward (-sgn * Y) about LE (twist_loc=0).
        """
        s_len = u * geom_span
        ch = lerp(w_rc, w_tc, u)
        le_x = wg["root_x_ft"] + u * le_dx_total
        base_y = sgn * (wg["root_y_ft"] - s_len * math.sin(cant_rad))
        base_z = wg["root_z_ft"] + s_len * math.cos(cant_rad)

        ct, st = math.cos(toe_rad), math.sin(toe_rad)
        cc, sc = math.cos(cant_rad), math.sin(cant_rad)
        ring = []
        for fx, fy in loop:
            # Local coords: lx along chord (+X), ln along inward normal
            lx = fx * ch
            ln = fy * ch
            # Toe-in about LE: TE (lx > 0) moves slightly outward (-ln)
            rx = lx * ct + ln * st
            rn = -lx * st + ln * ct
            # Map inward normal rn into world (Y, Z) perpendicular to canted span
            wy = base_y - sgn * rn * cc
            wz = base_z - rn * sc
            ring.append((le_x + rx, wy, wz))
        return ring

    for side_fa, sgn in (("راست", 1), ("چپ", -1)):
        wg_rings = [winglet_ring(u, sgn, e1230_full) for u in (0.0, 0.25, 0.55, 0.85, 1.0)]
        meshes.append(make_loft_mesh(
            f"وینگلت ({side_fa} — E1230)", "wings", "composite_white",
            wg_rings, cap_start=True, cap_end=True, flip_winding=(sgn > 0),
        ))

        # Articulated Rudder (u = 0.15..0.90, 30% chord)
        rud = wg["rudder"]
        u0, u1 = rud["u_start"], rud["u_end"]
        rud_rings = [
            winglet_ring(u0, sgn, e1230_rud),
            winglet_ring(u1, sgn, e1230_rud),
        ]
        # Hinge points at 70% chord on u0 and u1
        def rud_hinge(u):
            s_len = u * geom_span
            ch = lerp(w_rc, w_tc, u)
            hx = wg["root_x_ft"] + u * le_dx_total + 0.70 * ch
            hy = sgn * (wg["root_y_ft"] - s_len * math.sin(cant_rad))
            hz = wg["root_z_ft"] + s_len * math.cos(cant_rad)
            return (hx, hy, hz)
        h0, h1 = rud_hinge(u0), rud_hinge(u1)
        pivot = (0.5 * (h0[0] + h1[0]), 0.5 * (h0[1] + h1[1]), 0.5 * (h0[2] + h1[2]))
        axis = (h1[0] - h0[0], h1[1] - h0[1], h1[2] - h0[2])
        meshes.append(make_loft_mesh(
            f"سکان وینگلت ({side_fa})", "controls", "control_accent",
            rud_rings, cap_start=True, cap_end=True, flip_winding=(sgn > 0),
            pivot=pivot, axis=axis, control={"type": "rudder", "sign": sgn},
        ))

    # ------------------------------------------------------------------
    # 6. Propulsion: Engine Cowl, Spinner & 3-Blade Twisted Pusher Prop
    # ------------------------------------------------------------------
    pr = cg["propulsion"]
    cowl_rings = build_pod_rings(
        pr["cowl_x_ft"], 0.0, pr["cowl_z_ft"],
        pr["cowl_length_ft"], pr["cowl_diameter_ft"],
        n_circ=36, fineness_nose=0.22, fineness_tail=0.28,
    )
    meshes.append(make_loft_mesh(
        "کاول موتور عقب (Engine Cowl)", "propulsion", "composite_silver",
        cowl_rings, cap_start=True, cap_end=True,
    ))

    spin_rings = build_pod_rings(
        pr["spinner_x_ft"], 0.0, pr["spinner_z_ft"],
        pr["spinner_length_ft"], pr["spinner_diameter_ft"],
        n_circ=32, fineness_nose=0.10, fineness_tail=0.82,
    )
    meshes.append(make_loft_mesh(
        "اسپینر ملخ (Spinner)", "propulsion", "polished_metal",
        spin_rings, cap_start=True, cap_end=True,
    ))

    # 3-Blade Twisted Pusher Propeller (hub at prop_x, 0, prop_z; diam = 5.6856 ft)
    prop_r = pr["prop_diameter_ft"] / 2.0
    prop_x = pr["prop_x_ft"]
    prop_z = pr["prop_z_ft"]
    blade_prof = naca0012_loop(10)
    # Build all 3 blades as individual meshes tagged with control="prop" so they spin together
    for b_idx in range(3):
        az = 2.0 * math.pi * b_idx / 3.0
        ca, sa = math.cos(az), math.sin(az)
        b_rings = []
        for frac in (0.14, 0.25, 0.45, 0.68, 0.88, 1.0):
            r = frac * prop_r
            # Realistic pusher blade chord & pitch distribution
            chord = 0.40 * math.sin(math.pi * (0.18 + 0.78 * frac)) + 0.08
            pitch_deg = lerp(42.0, 16.0, frac)
            cp, sp = math.cos(math.radians(pitch_deg)), math.sin(math.radians(pitch_deg))
            ring = []
            for fx, fy in blade_prof:
                # Local blade coords: u_c along chord, u_t thickness
                uc = (fx - 0.35) * chord
                ut = fy * chord * 1.15
                # Rotate by pitch angle in (tangential, axial-X) plane
                dx = uc * sp + ut * cp
                dt = uc * cp - ut * sp
                # Radial vector = (0, ca, sa), tangential vector = (0, -sa, ca)
                wy = r * ca - dt * sa
                wz = prop_z + r * sa + dt * ca
                ring.append((prop_x + dx, wy, wz))
            b_rings.append(ring)
        meshes.append(make_loft_mesh(
            f"تیغه ملخ پوشر #{b_idx + 1}", "propulsion", "prop_carbon",
            b_rings, cap_start=True, cap_end=True,
            pivot=(prop_x, 0.0, prop_z), axis=(1.0, 0.0, 0.0),
            control={"type": "prop", "sign": 1},
        ))

    # Optional subtle prop sweep disk (reference only)
    disk_v = [to_three(prop_x, 0.0, prop_z)]
    disk_i = []
    n_d = 48
    for k in range(n_d):
        t = 2.0 * math.pi * k / n_d
        disk_v.append(to_three(prop_x, prop_r * math.cos(t), prop_z + prop_r * math.sin(t)))
    for k in range(n_d):
        disk_i.extend([0, 1 + k, 1 + ((k + 1) % n_d)])
    meshes.append({
        "name": "دیسک مرجع ملخ (Prop Disk)",
        "group": "propulsion",
        "mat": "prop_disk",
        "v": [c for pt in disk_v for c in pt],
        "i": disk_i,
        "hiddenByDefault": True,
    })

    # ------------------------------------------------------------------
    # 7. Landing Gear: Aerodynamic Wheel Pants + Tires + NACA 0012 Struts
    # ------------------------------------------------------------------
    lg = cg["landing_gear"]

    def add_wheel_and_pant(label, x_center, y_center, wheel_diam, pant_len):
        r_w = wheel_diam / 2.0
        # Wheel fairing (pant) shifted slightly up so bottom of tire peeks cleanly
        pant_rings = build_pod_rings(
            x_center - 0.38 * pant_len, y_center, r_w + 0.06,
            pant_len, wheel_diam * 0.72, n_circ=24, fineness_nose=0.28, fineness_tail=0.45,
        )
        meshes.append(make_loft_mesh(
            f"فیرینگ چرخ {label}", "gear", "composite_white",
            pant_rings, cap_start=True, cap_end=True,
        ))
        # Rubber tire touching Z = 0
        tire_w = wheel_diam * 0.34
        tire_rings = []
        for s_off, r_scale in ((-0.5, 0.72), (-0.35, 1.0), (0.35, 1.0), (0.5, 0.72)):
            yy = y_center + s_off * tire_w
            rr = r_w * r_scale
            ring = [(x_center + rr * math.cos(2 * math.pi * k / 24), yy,
                     r_w + rr * math.sin(2 * math.pi * k / 24)) for k in range(24)]
            tire_rings.append(ring)
        meshes.append(make_loft_mesh(
            f"تایر {label}", "gear", "tire_rubber",
            tire_rings, cap_start=True, cap_end=True,
        ))

    # چرخ دماغه با Pivot عمودی (قابل چرخش حول محور Z از مرکز استرت) — تایر واقعی 10x3.50-4
    nose_mesh_start = len(meshes)
    add_wheel_and_pant("دماغه", lg["nose_x_ft"], 0.0, lg["nose_wheel_diameter_ft"], 1.30)
    for mi in range(nose_mesh_start, len(meshes)):
        meshes[mi]["pivot"] = to_three(lg["nose_x_ft"] + 0.20, 0.0, lg["nose_wheel_diameter_ft"] / 2.0 + 0.55)
        meshes[mi]["axis"] = [0.0, 1.0, 0.0]  # محور عمودی استرت (Three Y)
        meshes[mi]["control"] = {"type": "nosewheel", "sign": 1}

    # Streamlined nose strut (NACA 0012)
    nose_z0 = lg["nose_wheel_diameter_ft"] / 2.0
    nose_z1 = lg["nose_strut_top_z_ft"]
    nose_strut_rings = [
        [(lg["nose_x_ft"] + 0.12 + fx * 0.25, fy * 0.25, nose_z0) for fx, fy in strut_prof],
        [(lg["nose_x_ft"] + 0.22 + fx * 0.28, fy * 0.28, nose_z1) for fx, fy in strut_prof],
    ]
    meshes.append(make_loft_mesh(
        "پایه ارابه فرود دماغه", "gear", "dark_carbon",
        nose_strut_rings, cap_start=True, cap_end=True,
    ))

    # Main gear wheels + swept fiberglass bow legs
    main_z0 = lg["main_wheel_diameter_ft"] / 2.0
    for side_fa, sgn in (("راست", 1), ("چپ", -1)):
        y_wheel = sgn * lg["main_track_ft"] / 2.0
        add_wheel_and_pant(f"اصلی ({side_fa})", lg["main_x_ft"], y_wheel,
                           lg["main_wheel_diameter_ft"], 1.60)
        y_root = sgn * lg["main_strut_root_y_ft"]
        z_root = lg["main_strut_root_z_ft"]
        leg_rings = []
        for u in (0.0, 0.25, 0.55, 0.85, 1.0):
            # Subtle arched fiberglass bow curve
            yy = lerp(y_root, y_wheel, u)
            zz = lerp(z_root, main_z0 + 0.08, u) + 0.12 * math.sin(math.pi * u)
            ch = lerp(0.42, 0.32, u)
            xx = lg["main_x_ft"] + lerp(0.18, 0.0, u)
            leg_rings.append([(xx + (fx - 0.3) * ch, yy, zz + fy * ch * 0.85) for fx, fy in strut_prof])
        meshes.append(make_loft_mesh(
            f"پایه فایبرگلاس ارابه اصلی ({side_fa})", "gear", "composite_silver",
            leg_rings, cap_start=True, cap_end=True, flip_winding=(sgn < 0),
        ))

    # ------------------------------------------------------------------
    # 8. Internal Engineering Envelopes (Fuel Strakes & Occupants)
    # ------------------------------------------------------------------
    env = cg["internal_envelopes"]
    for side_fa, sgn in (("راست", 1), ("چپ", -1)):
        f = env["fuel_strake"]
        f_rings = build_pod_rings(
            f["x_ft"], sgn * f["y_ft"], f["z_ft"],
            f["length_ft"], f["diameter_ft"], n_circ=20,
        )
        meshes.append(make_loft_mesh(
            f"مخزن سوخت استرک ({side_fa})", "internal", "fuel_envelope",
            f_rings, cap_start=True, cap_end=True,
        ))
    for key, label in (("front_occupants", "پاکت سرنشینان جلو"), ("rear_occupants", "پاکت سرنشینان عقب")):
        o = env[key]
        o_rings = build_pod_rings(
            o["x_ft"], o["y_ft"], o["z_ft"],
            o["length_ft"], o["diameter_ft"], n_circ=20,
        )
        meshes.append(make_loft_mesh(
            label, "internal", "occupant_envelope",
            o_rings, cap_start=True, cap_end=True,
        ))

    # ------------------------------------------------------------------
    # 9. Metadata for HUD, CG / MAC & Dimensions
    # ------------------------------------------------------------------
    meta = {
        "spec": spec["published_specs"],
        "geom": {
            "wing_area": cg["main_wing"]["exposed_area_ft2"],
            "wing_airfoil": cg["main_wing"]["airfoil"],
            "canard_area": cg["canard"]["area_ft2"],
            "canard_span": cg["canard"]["span_ft"],
            "canard_airfoil": cg["canard"]["airfoil"],
            "winglet_height": cg["winglets"]["height_ft"],
            "winglet_cant": cg["winglets"]["inward_cant_deg"],
            "winglet_toe": cg["winglets"]["toe_in_deg"],
            "winglet_aft_x": cg["winglets"]["aft_station_ft"],
            "prop_diam": cg["propulsion"]["prop_diameter_ft"],
        },
        "ref": fc_data["reference_geometry"],
        "cg_envelope": {
            "fwd_x": fc_data["cg_envelope"]["approved_forward_x_ft"],
            "aft_x": fc_data["cg_envelope"]["approved_aft_x_ft"],
            "fwd_fs": fc_data["cg_envelope"]["approved_forward_fs_in"],
            "aft_fs": fc_data["cg_envelope"]["approved_aft_fs_in"],
            "cases": [
                {
                    "id": c["id"],
                    "desc": c["description"],
                    "weight_lb": c["total_weight_lb"],
                    "fs_in": c["cg_fs_in"],
                    "x": c["cg_x_ft"],
                    "z": c["cg_z_ft"],
                }
                for c in fc_data["cg_envelope"]["cases"]
            ],
        },
    }
    # ------------------------------------------------------------------
    # 10. Real VSPAERO Results (if Cozy_MKIV_VSPAERO_Baseline.json exists)
    # ------------------------------------------------------------------
    vspaero_meta = None
    vsp_json = HERE / "Cozy_MKIV_VSPAERO_Baseline.json"
    if vsp_json.is_file():
        vrep = json.loads(vsp_json.read_text(encoding="utf-8"))
        by_id = {r["case_id"]: r for r in vrep.get("flight_runs", [])}
        cr = by_id.get("cruise_75pct_8000ft", {})
        ms = by_id.get("min_speed_56kt_sl", {})

        def pack_lod(run_obj, alpha_key):
            blk = run_obj.get("spanwise_lod", {}).get(alpha_key)
            if not blk:
                return None
            return {
                "alpha": blk["alpha_deg"],
                "wing_max": blk["wing_cl_max"],
                "canard_max": blk["canard_cl_max"],
                "wing": [[p["y_ft"], p["cl"]] for p in blk["wing"]],
                "canard": [[p["y_ft"], p["cl"]] for p in blk["canard"]],
            }

        stab_map = {}
        for s in vrep.get("stability_by_cg", []):
            d = s.get("derivatives") or {}
            stab_map[s["wb_case"]] = {
                "sm_pct": d.get("static_margin_pct_mac"),
                "np_x": d.get("neutral_point_x_ft"),
                "np_fs": d.get("neutral_point_fs_in"),
                "cl_a": d.get("CL_alpha_per_rad"),
                "cm_a": d.get("CM_alpha_per_rad"),
                "cn_b": d.get("CN_beta_per_rad"),
                "cl_b": d.get("CL_beta_per_rad"),
                "cm_q": d.get("CM_q_per_rad"),
                "cl_p": d.get("CL_p_per_rad"),
                "cn_r": d.get("CN_r_per_rad"),
            }

        vspaero_meta = {
            "openvsp_version": vrep.get("openvsp_version"),
            "cruise_cd0": (cr.get("parasite_drag") or {}).get("CD0_full_airframe"),
            "cruise_f_ft2": (cr.get("parasite_drag") or {}).get("flat_plate_area_ft2"),
            "cruise_peak_ld": cr.get("peak_L_over_D_full"),
            "cruise_peak_ld_alpha": cr.get("peak_L_over_D_alpha"),
            "cruise_polar": [
                {
                    "a": r["alpha_deg"],
                    "cl": r["CL"],
                    "cd": r["CDtot_full"],
                    "ld": r["L_over_D_full"],
                    "cm": r["CMy"],
                }
                for r in cr.get("polar", [])
            ],
            "spanwise": {
                "cruise_a2": pack_lod(cr, "2.0"),
                "stall_a10": pack_lod(ms, "10.0"),
            },
            "stability_by_cg": stab_map,
            "cruise_trim": vrep.get("cruise_trim"),
            "mesh_convergence": [
                {
                    "lvl": m["mesh_level"],
                    "cl": next((r["CL"] for r in m["polar"] if abs(r["alpha_deg"] - 2.0) < 0.1), None),
                    "cdi": next((r["CDi"] for r in m["polar"] if abs(r["alpha_deg"] - 2.0) < 0.1), None),
                    "ld": next((r["L_over_D_full"] for r in m["polar"] if abs(r["alpha_deg"] - 2.0) < 0.1), None),
                }
                for m in vrep.get("mesh_convergence", [])
            ],
        }
    meta["vspaero"] = vspaero_meta

    # ------------------------------------------------------------------
    # 11. جزئیات تکمیلی از فایل‌های جدید (اینرسی مونت‌کارلو، ملخ BEMT، باد عرضی، کالیبراسیون)
    # ------------------------------------------------------------------
    extra = {}
    rem_path = HERE / "phase_completion" / "remaining_phases_summary.json"
    if rem_path.is_file():
        try:
            rem = json.loads(rem_path.read_text(encoding="utf-8"))
            c2 = rem.get("C2_inertia_monte_carlo", {})
            c3 = rem.get("C3_airspeed_calibration", {})
            p1 = rem.get("P1_propeller_BEMT_QMIL", {})
            extra["inertia"] = c2.get("inertia", {})
            extra["mass_kg_p5_p95"] = c2.get("mass_kg_p5_p95", [])
            extra["cg3"] = {
                "err_pct": c3.get("indicated_error_pct"),
                "ratio_true": c3.get("ratio_true"),
                "note": c3.get("band_kt", ""),
            }
            extra["prop"] = {
                "eta_climb": (p1.get("checks") or {}).get("eta_climb_95kt_SL"),
                "eta_cruise": (p1.get("checks") or {}).get("eta_cruise_191kt_eq"),
                "method": p1.get("method", ""),
            }
            extra["crosswind"] = rem.get("H5_crosswind", {})
        except Exception:
            pass
    # نتایج فازهای قبلی (P3/P4 با نقشه BSFC)
    p34_path = HERE / "flight_test_db" / "p3_p4_summary.json"
    if p34_path.is_file():
        try:
            extra["perf_legacy"] = json.loads(p34_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    # کالیبراسیون فیت مشترک CAFE (2026-12-20): CD0/k/eta و فاصله‌های پس از رفع
    fixed_path = HERE / "phase_completion" / "fixed_summary.json"
    if fixed_path.is_file():
        try:
            fx = json.loads(fixed_path.read_text(encoding="utf-8"))
            extra["calibration_fix"] = {
                "fix_id": fx.get("fix_id", ""),
                "parameters": fx.get("parameters", {}),
                "gaps_after_fix_pct": fx.get("gaps_after_fix_pct", {}),
                "climb_gross_SL": (fx.get("climb_fixed") or [{}])[0],
                "range75": (fx.get("range_fixed") or {}).get("cruise75_191kt_8000ft", {}),
                "glide_LD": (fx.get("glide") or {}).get("best_glide_cal", {}),
                "stall_rows": (fx.get("stall") or {}).get("rows", []),
            }
        except Exception:
            pass
    meta["extra"] = extra
    return {"meshes": meshes, "meta": meta}


def main():
    template_path = HERE / "viewer_template.html"
    data = build_aircraft_data()
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    html = template_path.read_text(encoding="utf-8").replace("__AIRCRAFT_DATA__", payload)
    OUT.write_text(html, encoding="utf-8")
    total_verts = sum(len(m["v"]) // 3 for m in data["meshes"])
    total_tris = sum(len(m["i"]) // 3 for m in data["meshes"])
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1024:.1f} KiB | {len(data['meshes'])} meshes | {total_verts:,} verts | {total_tris:,} tris)")


if __name__ == "__main__":
    main()
