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


def zero_lift_angle_deg(upper, lower, n=400):
    """Thin-airfoil zero-lift angle (deg) from the airfoil camber line."""
    thetas, zc = [], []
    for i in range(n):
        th = math.pi * (i + 0.5) / n
        thetas.append(th)
        x = 0.5 * (1.0 - math.cos(th))
        zc.append(0.5 * (interp_1d(upper, x) + interp_1d(lower, x)))
    dzdx = []
    for i in range(n):
        im = max(0, i - 1)
        ip = min(n - 1, i + 1)
        dzdx.append(2.0 / math.sin(thetas[i]) * (zc[ip] - zc[im]) / (thetas[ip] - thetas[im]))
    a_l0 = -sum(dzdx[i] * (math.cos(thetas[i]) - 1.0) for i in range(n)) / n
    return math.degrees(a_l0)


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
# Detailed Interior / Internal Systems
# ---------------------------------------------------------------------------
def _interp_sec(secs, x, key):
    if not secs or x < secs[0]["station_ft"] or x > secs[-1]["station_ft"]:
        return None
    for a, b in zip(secs, secs[1:]):
        if a["station_ft"] <= x <= b["station_ft"]:
            t = 0.0 if b["station_ft"] == a["station_ft"] else (x - a["station_ft"]) / (b["station_ft"] - a["station_ft"])
            return a[key] + t * (b[key] - a[key])
    return secs[-1][key]


def _outer_half_width(body_secs, canopy_secs, x, z):
    """Max |y| of the fuselage + canopy outer surface at station x, height z."""
    lim = 0.0
    hw = _interp_sec(body_secs, x, "half_width_ft")
    if hw is not None and hw > 1e-5:
        zt = _interp_sec(body_secs, x, "z_top_ft")
        zb = _interp_sec(body_secs, x, "z_bot_ft")
        cz, hh = 0.5 * (zt + zb), 0.5 * (zt - zb)
        if hh > 1e-5 and zb <= z <= zt:
            az = abs(z - cz) / hh
            if z >= cz:
                f = math.sqrt(max(0.0, 1.0 - az * az))
            else:
                f = max(0.0, 1.0 - az ** (2.0 / 0.88)) ** (0.88 / 2.0)
            lim = max(lim, hw * f)
    cw = _interp_sec(canopy_secs, x, "width_ft")
    if cw is not None and cw > 1e-4:
        czt = _interp_sec(canopy_secs, x, "z_top_ft")
        czb = _interp_sec(canopy_secs, x, "z_bot_ft")
        hcw = 0.5 * cw
        if czb - 0.07 <= z <= czt:
            if z <= czb:
                lim = max(lim, hcw)
            else:
                az = (z - czb) / max(czt - czb, 1e-5)
                lim = max(lim, hcw * math.sqrt(max(0.0, 1.0 - az * az)))
    return lim


def _fit_y(body_secs, canopy_secs, x, z, y, margin=0.02):
    lim = max(_outer_half_width(body_secs, canopy_secs, x, z) - margin, 0.02)
    return math.copysign(min(abs(y), lim), y if y != 0 else 1.0)


def _add_box(meshes, name, group, mat, x0, x1, y0, y1, z0, z1):
    rings = [
        [(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)],
        [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
    ]
    meshes.append(make_loft_mesh(name, group, mat, rings, cap_start=True, cap_end=True))


def _add_fitted_box(meshes, name, group, mat, x0, x1, y0, y1, z0, z1,
                    body_secs, canopy_secs, margin=0.02):
    rings = []
    for x in (x0, x1):
        yi0, yi1 = _fit_y(body_secs, canopy_secs, x, z0, y0, margin), _fit_y(body_secs, canopy_secs, x, z0, y1, margin)
        yt0, yt1 = _fit_y(body_secs, canopy_secs, x, z1, y0, margin), _fit_y(body_secs, canopy_secs, x, z1, y1, margin)
        rings.append([(x, yi0, z0), (x, yi1, z0), (x, yt1, z1), (x, yt0, z1)])
    meshes.append(make_loft_mesh(name, group, mat, rings, cap_start=True, cap_end=True))


def _add_rod(meshes, name, group, mat, p0, p1, radius, n=8):
    ax, ay, az = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    L = math.sqrt(ax * ax + ay * ay + az * az)
    if L < 1e-5:
        return
    a = (ax / L, ay / L, az / L)
    ref = (0.0, 0.0, 1.0) if abs(a[2]) < 0.9 else (1.0, 0.0, 0.0)
    ux = a[1] * ref[2] - a[2] * ref[1]
    uy = a[2] * ref[0] - a[0] * ref[2]
    uz = a[0] * ref[1] - a[1] * ref[0]
    ul = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    u = (ux / ul, uy / ul, uz / ul)
    v = (a[1] * u[2] - a[2] * u[1], a[2] * u[0] - a[0] * u[2], a[0] * u[1] - a[1] * u[0])
    rings = []
    for t in (0.0, 0.5, 1.0):
        c = (p0[0] + ax * t, p0[1] + ay * t, p0[2] + az * t)
        ring = []
        for k in range(n):
            th = 2.0 * math.pi * k / n
            cs, sn = math.cos(th), math.sin(th)
            ring.append((c[0] + radius * (cs * u[0] + sn * v[0]),
                         c[1] + radius * (cs * u[1] + sn * v[1]),
                         c[2] + radius * (cs * u[2] + sn * v[2])))
        rings.append(ring)
    meshes.append(make_loft_mesh(name, group, mat, rings, cap_start=True, cap_end=True))


def _add_profile_plate(meshes, name, group, mat, x0, x1, y_scale, z0, z1, profile,
                       y_center=0.0, body_secs=None, canopy_secs=None):
    """Extruded plate; if body/canopy sections are given, edges are trimmed to the skin."""
    right, left = [], []
    for v, f in profile:
        z = z0 + v * (z1 - z0)
        dy = y_scale * f
        if body_secs is not None:
            lim = max(min(_outer_half_width(body_secs, canopy_secs or [], x0, z),
                          _outer_half_width(body_secs, canopy_secs or [], x1, z)) - 0.05, 0.02)
            dy = min(dy, lim - abs(y_center))
        right.append((y_center + dy, z))
    left = [(2.0 * y_center - y, z) for y, z in reversed(right)]
    ring0 = [(x0, y, z) for y, z in right + left]
    ring1 = [(x1, y, z) for y, z in right + left]
    meshes.append(make_loft_mesh(name, group, mat, [ring0, ring1], cap_start=True, cap_end=True))


def _add_ellipse_plate(meshes, name, group, mat, body_secs, x_center, thick, scale, z_override=None):
    # interpolate body section at station
    hw = body_secs[-1]["half_width_ft"]
    zb, zt = body_secs[-1]["z_bot_ft"], body_secs[-1]["z_top_ft"]
    for a, b in zip(body_secs, body_secs[1:]):
        if a["station_ft"] <= x_center <= b["station_ft"]:
            t = (x_center - a["station_ft"]) / (b["station_ft"] - a["station_ft"])
            hw = a["half_width_ft"] + t * (b["half_width_ft"] - a["half_width_ft"])
            zb = a["z_bot_ft"] + t * (b["z_bot_ft"] - a["z_bot_ft"])
            zt = a["z_top_ft"] + t * (b["z_top_ft"] - a["z_top_ft"])
            break
    if z_override:
        zb, zt = z_override
    zc = 0.5 * (zb + zt)
    hh = 0.5 * (zt - zb)
    n = 24
    prof = []
    for k in range(n):
        th = 2.0 * math.pi * k / n
        prof.append((hw * scale * math.cos(th), zc + hh * scale * math.sin(th)))
    x0, x1 = x_center - thick / 2.0, x_center + thick / 2.0
    ring0 = [(x0, y, z) for y, z in prof]
    ring1 = [(x1, y, z) for y, z in prof]
    meshes.append(make_loft_mesh(name, group, mat, [ring0, ring1], cap_start=True, cap_end=True))


def add_interior_parts(meshes, spec, cg, body_secs, canopy_secs, w_secs, wing_z, e1230_up, e1230_lo):
    it = spec["interior"]["geometry"]
    fl = it["floor"]

    # ---------------- cabin floor (follows lower fuselage width) ----------------
    floor_rings = []
    xs = [fl["x0"], 4.2, 4.8, 5.4, 6.0, 6.6, 7.2, 7.8, 8.4, 8.9, fl["x1"]]
    z0, z1 = fl["z0"], fl["z1"]
    for x in xs:
        hw = min(_outer_half_width(body_secs, [], x, z1) - fl["side_inset"], fl["max_half_width"])
        hw = max(hw, 0.9)
        floor_rings.append([(x, -hw, z0), (x, hw, z0), (x, hw, z1), (x, -hw, z1)])
    meshes.append(make_loft_mesh("کف کابین (Cabin Floor)", "interior", "interior_dark",
                                 floor_rings, cap_start=True, cap_end=True))

    # ---------------- seats (semi-reclined cushions + headrests) ----------------
    for row_key, row_fa in (("front", "جلو"), ("rear", "عقب")):
        s = it["seats"][row_key]
        hw = s["half_width"]
        for sgn in (1, -1):
            yc = sgn * s["y_offset"]
            label = f"{row_fa} ({'راست' if sgn > 0 else 'چپ'})"
            # seat pan (slightly crowned cushion)
            x0, x1, z0, z1 = s["pan_x0"], s["pan_x1"], s["pan_z0"], s["pan_z1"]
            pan_rings = []
            for xf, dz in ((x0, -0.015), (0.5 * (x0 + x1), 0.035), (x1, 0.0)):
                pan_rings.append([(xf, yc - hw, z0), (xf, yc + hw, z0),
                                  (xf, yc + hw, z1 + dz), (xf, yc - hw, z1 + dz)])
            meshes.append(make_loft_mesh(f"صندلی {label} — کف", "interior", "seat_leather",
                                         pan_rings, cap_start=True, cap_end=True))
            # reclined backrest, 3 rings (bolster bulge at mid height)
            xb, zb = s["back_x_bottom"], s["back_z_bottom"]
            xt, zt = s["back_x_top"], s["back_z_top"]
            t = s["back_thickness"]
            back_rings = []
            for frac, bulge in ((0.0, 0.0), (0.5, 0.035), (1.0, 0.0)):
                xc = xb + (xt - xb) * frac + bulge
                zc = zb + (zt - zb) * frac
                thick = t * (1.0 + 0.5 * bulge / 0.035 * 0.4)
                back_rings.append([(xc - thick / 2, yc - hw, zc), (xc + thick / 2, yc - hw, zc),
                                   (xc + thick / 2, yc + hw, zc), (xc - thick / 2, yc + hw, zc)])
            meshes.append(make_loft_mesh(f"صندلی {label} — پشتی", "interior", "seat_leather",
                                         back_rings, cap_start=True, cap_end=True))
            hrw = s["headrest_half_width"]
            _add_box(meshes, f"صندلی {label} — زیرسری", "interior", "seat_leather",
                     s["headrest_x0"], s["headrest_x1"], yc - hrw, yc + hrw,
                     s["headrest_z0"], s["headrest_z1"])

        # structural seatback bulkhead (hidden until X-ray)
        _add_profile_plate(
            meshes, f"بالکهد پشتی صندلی {row_fa}", "internal", "interior_dark",
            s["bulkhead_x0"], s["bulkhead_x1"], s["bulkhead_half_width"],
            s["bulkhead_z0"], s["bulkhead_z1"], s["bulkhead_profile"],
            body_secs=body_secs, canopy_secs=canopy_secs,
        )

    # center panel between front seats (carries fuel selector)
    scp = it["seatback_center_panel"]
    _add_fitted_box(meshes, "پنل مرکزی پشتی جلو", "interior", "interior_dark",
                    scp["x0"], scp["x1"], -scp["half_width"], scp["half_width"], scp["z0"], scp["z1"],
                    body_secs, canopy_secs)

    # ---------------- armrest consoles + storage pockets + side sticks ----------------
    ar = it["armrests"]
    st = ar["stick"]
    for sgn in (1, -1):
        y0, y1 = sorted((sgn * ar["y_inner"], sgn * ar["y_outer"]))
        side_fa = "راست" if sgn > 0 else "چپ"
        # armrest console: taper the top/sides to the cabin wall
        rings = []
        for x, ztop in ((ar["x0"], ar["z_front"]), (ar["x1"], ar["z_aft"])):
            z0 = ar["z0"]
            yi0, yi1 = _fit_y(body_secs, canopy_secs, x, z0, y0), _fit_y(body_secs, canopy_secs, x, z0, y1)
            yt0, yt1 = _fit_y(body_secs, canopy_secs, x, ztop, y0), _fit_y(body_secs, canopy_secs, x, ztop, y1)
            rings.append([(x, yi0, z0), (x, yi1, z0), (x, yt1, ztop), (x, yt0, ztop)])
        meshes.append(make_loft_mesh(f"کنسول دسته ({side_fa})", "interior", "interior_dark",
                                     rings, cap_start=True, cap_end=True))
        # storage pocket lid/outline on top
        zp = ar["z_front"] + (ar["pocket_x0"] - ar["x0"]) / (ar["x1"] - ar["x0"]) * (ar["z_aft"] - ar["z_front"])
        _add_fitted_box(meshes, f"جیب کنسول ({side_fa})", "interior", "seat_leather",
                        ar["pocket_x0"], ar["pocket_x1"], y0 + 0.04, y1 - 0.04, zp + 0.005, zp + 0.025,
                        body_secs, canopy_secs)
        # wrist-action side stick
        ys = _fit_y(body_secs, canopy_secs, st["x_top"], st["z_top"] + 0.20, sgn * st["y"], margin=0.09)
        ys = math.copysign(max(abs(ys), 1.05), sgn)
        _add_rod(meshes, f"استیک کناری ({side_fa}) — پایه", "interior", "polished_metal",
                 (st["x"], sgn * ar["y_inner"] + sgn * 0.10, st["z0"]),
                 (st["x_top"], ys, st["z_top"]), 0.032)
        _add_box(meshes, f"استیک کناری ({side_fa}) — گریپ", "interior", "dark_carbon",
                 st["x_top"] - 0.055, st["x_top"] + 0.055, ys - 0.045, ys + 0.045,
                 st["z_top"] - 0.02, st["z_top"] + 0.20)
        _add_box(meshes, f"استیک کناری ({side_fa}) — دکمه تریم/PTT", "interior", "control_accent",
                 st["x_top"] - 0.03, st["x_top"] + 0.01, ys - 0.03, ys + 0.03,
                 st["z_top"] + 0.20, st["z_top"] + 0.235)
        # rudder pedals: two plates per seat side
        pd = it["pedals"]
        yc = sgn * pd["y_center"]
        for dy in (-pd["pair_dy"], pd["pair_dy"]):
            yp = yc + dy
            _add_box(meshes, f"پدال رودر ({side_fa})", "interior", "polished_metal",
                     pd["x"], pd["x"] + 0.055, yp - pd["plate_half_w"], yp + pd["plate_half_w"],
                     pd["z0"], pd["z1"])
        _add_rod(meshes, f"میل پدال ({side_fa})", "interior", "engine_metal",
                 (pd["x"] + 0.06, yc - 0.30, pd["z0"] - 0.06),
                 (pd["x"] + 0.28, yc - 0.30, pd["z0"] + 0.10), 0.022, n=6)

    # ---------------- center console + levers ----------------
    cc = it["center_console"]
    hw = cc["half_width"]
    cc_rings = [
        [(cc["x0"], -hw, cc["z0"]), (cc["x0"], hw, cc["z0"]),
         (cc["x0"], hw, cc["z_front"]), (cc["x0"], -hw, cc["z_front"])],
        [(5.02, -hw, cc["z0"]), (5.02, hw, cc["z0"]),
         (5.02, hw, cc["z_aft"]), (5.02, -hw, cc["z_aft"])],
        [(cc["x1"], -hw, cc["z0"]), (cc["x1"], hw, cc["z0"]),
         (cc["x1"], hw, cc["z_aft"]), (cc["x1"], -hw, cc["z_aft"])],
    ]
    meshes.append(make_loft_mesh("کنسول مرکزی", "interior", "interior_dark",
                                 cc_rings, cap_start=True, cap_end=True))
    for lv in cc["levers"]:
        xl, yl = lv["x"], lv["y"]
        _add_rod(meshes, f"اهرم {lv['name']}", "interior", "polished_metal",
                 (xl, yl, cc["z_aft"] - 0.02), (xl + 0.07, yl, cc["z_aft"] + 0.24), 0.022, n=6)
        _add_box(meshes, f"دسته {lv['name']}", "interior", lv["mat"],
                 xl + 0.04, xl + 0.11, yl - 0.035, yl + 0.035,
                 cc["z_aft"] + 0.23, cc["z_aft"] + 0.29)

    # ---------------- instrument panel, EFIS screens, center stack, switches ----------------
    pn = it["panel"]
    _add_fitted_box(meshes, "داشبورد کابین (Instrument Panel)", "interior", "interior_dark",
                    pn["x_front"], pn["x_back"], -pn["half_width"], pn["half_width"],
                    pn["z_bottom"], pn["z_top"], body_secs, canopy_secs)
    gs = pn["glare_shield"]
    _add_fitted_box(meshes, "سایه‌بان داشبورد (Glare Shield)", "interior", "dark_carbon",
                    gs["x0"], gs["x1"], -gs["half_width"], gs["half_width"], gs["z0"], gs["z1"],
                    body_secs, canopy_secs)
    for idx, sc in enumerate(pn["screens"]):
        yc = sc["y"]
        # keep screens on the panel face where the tapered panel is wide enough
        _add_box(meshes, "قاب نمایشگر EFIS", "interior", "dark_carbon",
                 pn["x_front"] - 0.026, pn["x_front"] - 0.004,
                 yc - sc["half_width"] - 0.03, yc + sc["half_width"] + 0.03,
                 sc["z0"] - 0.03, sc["z1"] + 0.03)
        _add_box(meshes, "نمایشگر EFIS", "interior", "display_glow",
                 pn["x_front"] - 0.036, pn["x_front"] - 0.024,
                 yc - sc["half_width"], yc + sc["half_width"], sc["z0"], sc["z1"])
    # center avionics stack + landing-brake switch; nose gear is retracted by hand crank
    _add_box(meshes, "استک اویونیک مرکزی", "interior", "dark_carbon",
             pn["x_front"] - 0.022, pn["x_front"] - 0.002, -0.15, 0.15, 3.60, 3.96)
    for zz, mat, lbl in ((3.84, "display_glow", "رادیو"), (3.68, "polished_metal", "ترانسپاندر")):
        _add_box(meshes, f"پنل {lbl}", "interior", mat,
                 pn["x_front"] - 0.030, pn["x_front"] - 0.020, -0.10, 0.10, zz, zz + 0.09)
    # manual nose-gear retract: hand crank on centre IP, ratchet + NG-61 torque tube to nose gear
    nc = pn["nose_gear_crank"]
    cxp = pn["x_front"]
    crank_start = len(meshes)
    _add_rod(meshes, "بلبرینگ دستهٔ ارابه دماغه", "interior", "engine_metal",
             (cxp + 0.01, nc["y"], nc["z"]), (cxp + 0.06, nc["y"], nc["z"]), 0.045, n=10)
    _add_rod(meshes, "میل دستهٔ دستی ارابه دماغه", "interior", "polished_metal",
             (cxp - 0.08, nc["y"], nc["z"]), (nc["ratchet_x1"], nc["y"], nc["z"]), 0.022, n=8)
    _add_rod(meshes, "بازوی دستهٔ ارابه دماغه (Hand crank)", "interior", "control_accent",
             (cxp - 0.08, nc["y"], nc["z"]),
             (cxp - 0.08, nc["handle_y"], nc["handle_z"]), 0.020, n=6)
    _add_rod(meshes, "گریپ دستهٔ ارابه دماغه", "interior", "dark_carbon",
             (cxp - 0.08, nc["handle_y"], nc["handle_z"]),
             (nc["knob_x"], nc["handle_y"], nc["handle_z"]), 0.030, n=8)
    _add_rod(meshes, "رچت دستهٔ ارابه دماغه (Ratchet)", "interior", "engine_metal",
             (nc["ratchet_x0"], nc["y"], nc["z"]),
             (nc["ratchet_x1"], nc["y"], nc["z"]), nc["ratchet_radius"], n=14)
    _add_rod(meshes, "میل گشتاور NG-61 ارابه دماغه", "interior", "polished_metal",
             (nc["ratchet_x1"], nc["y"], nc["z"]),
             tuple(nc["torque_tube_end"]), 0.028, n=8)
    _add_box(meshes, "کوپلینگ/اورسنتر ارابه دماغه", "interior", "engine_metal",
             nc["torque_tube_end"][0] - 0.05, nc["torque_tube_end"][0] + 0.05,
             -0.05, 0.05, nc["torque_tube_end"][2] - 0.05, nc["torque_tube_end"][2] + 0.05)
    # crank arm + grip + ratchet drum rotate with the panel shaft (type 'crank')
    crank_hub = to_three(cxp - 0.08, nc["y"], nc["z"])
    for mi in range(crank_start, len(meshes)):
        if "بازوی دستهٔ" in meshes[mi]["name"] or "گریپ دستهٔ" in meshes[mi]["name"] \
                or "رچت دستهٔ" in meshes[mi]["name"]:
            meshes[mi]["pivot"] = crank_hub
            meshes[mi]["axis"] = [1.0, 0.0, 0.0]   # crank shaft = project X
            meshes[mi]["control"] = {"type": "crank", "sign": 1}
    _add_rod(meshes, "سوئیچ ترمز فرود", "interior", "control_accent",
             (cxp - 0.01, nc["landing_brake_switch_y"], nc["landing_brake_switch_z"]),
             (cxp - 0.07, nc["landing_brake_switch_y"], nc["landing_brake_switch_z"] + 0.04), 0.016, n=6)
    # structural IP bulkhead (X-ray)
    _add_profile_plate(
        meshes, "بالکهد داشبورد (IP_BH)", "internal", "interior_dark",
        pn["bulkhead_x0"], pn["bulkhead_x1"], pn["bulkhead_half_width"],
        pn["bulkhead_z0"], pn["bulkhead_z1"], pn["bulkhead_profile"],
        body_secs=body_secs, canopy_secs=canopy_secs,
    )

    # ---------------- fuel selector on front seatback centre ----------------
    fs = it["fuel_selector"]
    _add_box(meshes, "بدنه سلکتور سوخت", "interior", "engine_metal",
             fs["x"], fs["x"] + 0.07, -0.075, 0.075, fs["z"] - 0.075, fs["z"] + 0.075)
    _add_rod(meshes, "اهرم سلکتور سوخت", "interior", "control_accent",
             (fs["x"] + 0.06, 0.0, fs["z"]), (fs["x"] + 0.13, 0.16, fs["z"] + 0.14), 0.018, n=6)

    # ---------------- baggage area (rear-seat leg area, FS 90 arm) ----------------
    bg = it["baggage"]
    _add_box(meshes, "کف محفظه بار", "interior", "interior_dark",
             bg["x0"], bg["x1"], -bg["half_width"], bg["half_width"], bg["z0"], bg["z1"])
    _add_box(meshes, "لبه محفظه بار", "interior", "interior_dark",
             bg["x0"], bg["x0"] + 0.06, -bg["half_width"], bg["half_width"], bg["z1"], bg["lip_z1"])

    # ---------------- bulkheads F22 / F28 / landing gear (X-ray) ----------------
    _add_ellipse_plate(meshes, "بالکهد F22", "internal", "interior_dark",
                       body_secs, 22.04 / 12.0 - 0.02, 0.045, 0.90)
    _add_ellipse_plate(meshes, "بالکهد F28", "internal", "interior_dark",
                       body_secs, 28.0 / 12.0 - 0.02, 0.045, 0.90)
    _add_ellipse_plate(meshes, "بالکهد ارابه فرود اصلی", "internal", "interior_dark",
                       body_secs, cg["landing_gear"]["main_x_ft"], 0.05, 0.84, z_override=(2.42, 4.82))

    # ---------------- firewall + vent lines + fuse/ground buses ----------------
    fw = it["firewall"]
    _add_profile_plate(
        meshes, "فایروال (Firewall)", "internal", "firewall_heat",
        fw["x"] - fw["thickness"] / 2, fw["x"] + fw["thickness"] / 2,
        fw["half_width_max"], fw["z_bottom"], fw["z_top"], fw["profile"],
        body_secs=body_secs, canopy_secs=canopy_secs,
    )
    vt = it["fuel_tanks"]["vents"]
    for sgn in (1, -1):
        vy_end = _fit_y(body_secs, [], vt["firewall_x"], vt["z"], sgn * vt["y"], margin=0.03)
        _add_rod(meshes, "خط ونت سوخت", "internal", "polished_metal",
                 (vt["firewall_x"], sgn * 0.28, vt["z"]), (vt["firewall_x"], vy_end, vt["z"]),
                 0.024, n=6)
    for sgn in (1, -1):
        _add_box(meshes, "باس فیوز/زمین روی فایروال", "internal", "engine_metal",
                 fw["x"] - 0.10, fw["x"] - 0.045, sgn * 0.72 - 0.14, sgn * 0.72 + 0.14, 4.16, 4.36)
        for k in range(4):
            _add_box(meshes, "فیوز ATO", "internal", "control_accent",
                     fw["x"] - 0.115, fw["x"] - 0.10, sgn * 0.72 - 0.11 + k * 0.06,
                     sgn * 0.72 - 0.07 + k * 0.06, 4.20, 4.32)

    # ---------------- fuel tanks (wet strake cells) + caps/sumps/drains ----------------
    tk = it["fuel_tanks"]
    tank_loop = sample_airfoil_loop(e1230_up, e1230_lo, n_per_side=18,
                                    x_start=tk["chord_start_frac"], x_end=tk["chord_end_frac"])
    ys_tanks = [tk["y_start"], 2.6, 3.4, 4.2, tk["y_end"]]
    for sgn in (1, -1):
        side_fa = "راست" if sgn > 0 else "چپ"
        t_rings = []
        for y in ys_tanks:
            le, ch, tw = interp_wing_station(w_secs, y)
            ring = []
            for fx, fy in tank_loop:
                ring.append((le + fx * ch, sgn * y, wing_z + fy * ch * tk["thickness_scale"]))
            t_rings.append(ring)
        meshes.append(make_loft_mesh(
            f"مخزن سوخت استرک ({side_fa})", "internal", "fuel_envelope",
            t_rings, cap_start=True, cap_end=True, flip_winding=(sgn < 0),
        ))
        # filler cap
        cap = tk["cap"]
        le_c, ch_c, _ = interp_wing_station(w_secs, cap["y"])
        x_cap = le_c + cap["chord_frac"] * ch_c
        z_cap = wing_z + 0.30
        _add_rod(meshes, f"درب سوخت ({side_fa})", "internal", "polished_metal",
                 (x_cap, sgn * cap["y"], z_cap), (x_cap, sgn * cap["y"], z_cap + 0.12),
                 cap["radius"], n=10)
        # two sump blisters at fuselage junction
        for xs in tk["sumps"]["x"]:
            srings = build_pod_rings(xs - 0.5 * tk["sumps"]["length"], sgn * tk["sumps"]["y"],
                                     tk["sumps"]["z"], tk["sumps"]["length"],
                                     tk["sumps"]["diameter"], n_circ=12,
                                     fineness_nose=0.4, fineness_tail=0.4)
            meshes.append(make_loft_mesh(
                f"سامپ سوخت ({side_fa})", "internal", "fuel_envelope",
                srings, cap_start=True, cap_end=True,
            ))
        # drain valve near strake leading edge
        le_d, _, _ = interp_wing_station(w_secs, tk["drains"]["y"])
        xd = le_d + 0.12
        _add_rod(meshes, f"درین سوخت ({side_fa})", "internal", "polished_metal",
                 (xd, sgn * tk["drains"]["y"], 3.40), (xd, sgn * tk["drains"]["y"], 3.58),
                 tk["drains"]["radius"], n=8)

    # ---------------- fuel pumps / lines (firewall forward of cabin) ----------------
    for sgn in (1, -1):
        _add_rod(meshes, "پمپ سوخت الکتریکی", "internal", "engine_metal",
                 (9.55, sgn * 0.22, 3.05), (9.85, sgn * 0.22, 3.05), 0.075, n=10)
        _add_rod(meshes, "خط سوخت به موتور", "internal", "polished_metal",
                 (5.95, sgn * 0.05, 3.25), (9.55, sgn * 0.18, 3.05), 0.020, n=6)
        _add_rod(meshes, "خط سوخت از پمپ به فایروال", "internal", "polished_metal",
                 (9.85, sgn * 0.22, 3.05), (10.45, sgn * 0.22, 3.35), 0.020, n=6)

    # ---------------- engine bay: O-360 block, mount, exhaust, baffles, accessories ----------------
    en = it["engine"]
    ecx, ecz = en["x"], en["z"]
    cl, cw, chh = en["crankcase_dims"]
    _add_box(meshes, "بلوک موتور O-360", "internal", "engine_metal",
             ecx - cl / 2, ecx + cl / 2, -cw / 2, cw / 2, ecz - chh / 2, ecz + chh / 2)
    for dx in en["cyl_x_offsets"]:
        for dy in en["cyl_y_offsets"]:
            cx0, cy0, cz0 = ecx + dx, dy, ecz
            lx, ly, lz = en["cyl_dims"]
            _add_box(meshes, "سیلندر موتور", "internal", "engine_metal",
                     cx0 - lx / 2, cx0 + lx / 2, cy0 - ly / 2, cy0 + ly / 2, cz0 - lz / 2, cz0 + lz / 2)
            # rocker cover outboard
            ys = 1 if dy > 0 else -1
            _add_box(meshes, "درپوش سوپاپ", "internal", "polished_metal",
                     cx0 - lx / 2 + 0.04, cx0 + lx / 2 - 0.04,
                     min(ys * (abs(dy) + ly / 2), ys * (abs(dy) + ly / 2 + 0.05)),
                     max(ys * (abs(dy) + ly / 2), ys * (abs(dy) + ly / 2 + 0.05)),
                     cz0 - lz / 2 + 0.06, cz0 + lz / 2 - 0.06)
    # engine mount tubes
    for sy in (1, -1):
        for sz in en["mount_z"]:
            _add_rod(meshes, "لوله مانت موتور", "internal", "polished_metal",
                     (en["mount_x"] + 0.02, sy * en["mount_dy"], sz),
                     (ecx - 0.36, sy * 0.36, ecz + (sz - 3.88) * 0.8), 0.035, n=8)
    # exhaust pipes + collector
    for sgn in (1, -1):
        _add_rod(meshes, "اگزوز موتور", "internal", "engine_metal",
                 (ecx - 0.25, sgn * 0.55, ecz - 0.22), (ecx + 0.10, sgn * 0.45, en["exhaust_z"] + 0.08),
                 0.055, n=8)
        _add_rod(meshes, "اگزوز موتور", "internal", "engine_metal",
                 (ecx + 0.10, sgn * 0.45, en["exhaust_z"] + 0.08),
                 (en["exhaust_x_end"], sgn * 0.25, en["exhaust_z"]), 0.055, n=8)
    _add_box(meshes, "جمع‌کننده اگزوز", "internal", "engine_metal",
             en["exhaust_x_end"], en["exhaust_x_end"] + 0.24, -0.30, 0.30,
             en["exhaust_z"] - 0.10, en["exhaust_z"] + 0.12)
    # cooling baffles
    _add_box(meshes, "بافل خنک‌کننده (بالا)", "internal", "dark_carbon",
             ecx - 0.42, ecx + 0.42, -0.80, 0.80, ecz + 0.215, ecz + 0.235)
    _add_box(meshes, "بافل خنک‌کننده (عقب)", "internal", "dark_carbon",
             ecx + 0.40, ecx + 0.42, -0.80, 0.80, ecz - 0.40, ecz + 0.22)
    # starter + alternators
    for sgn in (1, -1):
        _add_rod(meshes, "استارتر/آلترناتور", "internal", "polished_metal",
                 (ecx - 0.62, sgn * 0.40, ecz - 0.46), (ecx - 0.38, sgn * 0.40, ecz - 0.46),
                 0.135, n=12)
    # oil cooler + plenum
    _add_box(meshes, "خنک‌کن روغن", "internal", "engine_metal",
             11.70, 11.98, -0.58, -0.26, 3.42, 3.78)
    # prop extension shaft to spinner/prop hub
    _add_rod(meshes, "شفت رابط ملخ", "internal", "polished_metal",
             (ecx + cl / 2, 0.0, ecz), (en["shaft_end_x"], 0.0, en["shaft_end_z"]),
             0.10, n=12)

    # ---------------- batteries / fuse buses under front seats ----------------
    bt = it["batteries"]
    lx, ly, lz = bt["dims"]
    for sgn in (1, -1):
        yc = sgn * bt["y"]
        _add_box(meshes, "باتری زیر صندلی جلو", "internal", "engine_metal",
                 bt["x"] - lx / 2, bt["x"] + lx / 2, yc - ly / 2, yc + ly / 2,
                 bt["z"] - lz / 2, bt["z"] + lz / 2)
        _add_box(meshes, "ترمینال باتری", "internal", "control_accent",
                 bt["x"] - 0.04, bt["x"] + 0.04, yc - 0.06, yc + 0.06,
                 bt["z"] + lz / 2, bt["z"] + lz / 2 + 0.04)
        _add_box(meshes, "باس فیوز ATO زیر صندلی", "internal", "dark_carbon",
                 bt["x"] + 0.42, bt["x"] + 0.72, sgn * bt["fuse_bus_y"] - 0.08,
                 sgn * bt["fuse_bus_y"] + 0.08, bt["fuse_bus_z"], bt["fuse_bus_z"] + 0.12)

    # ---------------- landing brake (belly) + actuator ----------------
    lb = it["landing_brake"]
    lb_x1 = lb["hinge_x"] + lb["length"]
    lb_rings = []
    for lx in (lb["hinge_x"], lb_x1):
        zb = _interp_sec(body_secs, lx, "z_bot_ft")
        z0 = (zb - 0.02) if zb is not None else lb["z"]
        hw = lb["half_width"]
        lb_rings.append([(lx, -hw, z0), (lx, hw, z0), (lx, hw, z0 + 0.04), (lx, -hw, z0 + 0.04)])
    meshes.append(make_loft_mesh("صفحه ترمز فرود شکمی", "internal", "dark_carbon",
                                 lb_rings, cap_start=True, cap_end=True))
    _add_box(meshes, "اکچویتور ترمز فرود", "internal", "engine_metal",
             lb["actuator_x0"], lb["actuator_x1"], -0.08, 0.08,
             lb["actuator_z"] - 0.06, lb["actuator_z"] + 0.06)

    # ---------------- nose ballast + pitch-trim actuator ----------------
    nb = it["nose_ballast"]
    bx, by, bz = nb["dims"]
    _add_box(meshes, "بالاست بینی", "internal", "engine_metal",
             nb["x"] - bx / 2, nb["x"] + bx / 2, -by / 2, by / 2,
             nb["z"] - bz / 2, nb["z"] + bz / 2)
    ta = it["trim_actuator"]
    _add_box(meshes, "اکچویتور تریم پیچ", "internal", "engine_metal",
             ta["x"], ta["x"] + 0.16, ta["y"] - 0.06, ta["y"] + 0.06,
             ta["z"] - 0.06, ta["z"] + 0.06)
    _add_rod(meshes, "میله الواتور", "internal", "polished_metal",
             (ta["x"] + 0.02, -1.12, ta["z"]), (ta["x"] + 0.02, 1.12, ta["z"]), 0.022, n=6)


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

    # ------------------------------------------------------------------
    # 2b. Detailed cabin interior + internal systems (from spec.interior)
    # ------------------------------------------------------------------
    wing = cg["main_wing"]
    wing_z = wing["z_ft"]
    w_secs = [(s["y_ft"], s["le_x_ft"], s["chord_ft"], s["twist_deg"]) for s in wing["sections"]]
    add_interior_parts(meshes, spec, cg, body_secs, canopy_secs, w_secs, wing_z, e1230_up, e1230_lo)

    # ------------------------------------------------------------------
    # 3. Main Wing (3-section blended Eppler 1230) + Articulated Ailerons
    # ------------------------------------------------------------------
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
            # sign=+1 on BOTH sides: the hinge axis is already mirrored, so this
            # gives right TE up / left TE down for a positive slider (true differential).
            pivot=pivot, axis=axis, control={"type": "aileron", "sign": 1},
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
    # + کینماتیک جمع‌شدن دستی حول لولای بالای استرت (محور عرضی؛ forward/up)
    ret = lg["nose_retract"]
    nose_retract_meta = {
        "pivot": to_three(ret["hinge_x_ft"], ret["hinge_y_ft"], ret["hinge_z_ft"]),
        "axis": [0.0, 0.0, 1.0],   # project +Y (lateral) -> Three Z
        "maxDeg": ret["max_angle_deg"],
        "sign": -1.0,              # منفی حول +Z سه‌بعدی = چرخش به جلو/بالا
    }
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
    for mi in range(nose_mesh_start, len(meshes)):
        meshes[mi]["retract"] = dict(nose_retract_meta)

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
    # 8. Engineering Occupant Envelopes (separate toggle, hidden by default)
    # ------------------------------------------------------------------
    env = cg["internal_envelopes"]
    for key, label in (("front_occupants", "پاکت سرنشینان جلو"), ("rear_occupants", "پاکت سرنشینان عقب")):
        o = env[key]
        o_rings = build_pod_rings(
            o["x_ft"], o["y_ft"], o["z_ft"],
            o["length_ft"], o["diameter_ft"], n_circ=20,
        )
        meshes.append(make_loft_mesh(
            label, "envelopes", "occupant_envelope",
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
        "flow": {
            "ref": {
                "S_ft2": fc_data["reference_geometry"]["S_ref_ft2"],
                "mac_ft": fc_data["reference_geometry"]["c_ref_mac_ft"],
                "b_ft": fc_data["reference_geometry"]["b_ref_ft"],
                "x_mac_le_ft": fc_data["reference_geometry"]["x_mac_le_ft"],
            },
            "alpha0_deg": {
                "e1230": round(zero_lift_angle_deg(e1230_up, e1230_lo), 2),
                "r1145ms": round(zero_lift_angle_deg(r1145_up, r1145_lo), 2),
            },
            "wing": {
                "z_ft": cg["main_wing"]["z_ft"],
                "sections": [[s["y_ft"], s["le_x_ft"], s["chord_ft"], s["twist_deg"]]
                             for s in cg["main_wing"]["sections"]],
                "aileron": dict(cg["main_wing"]["aileron"], hinge_frac=0.80),
            },
            "canard": {
                "x_ft": cg["canard"]["x_ft"],
                "z_ft": cg["canard"]["z_ft"],
                "half_span_ft": cg["canard"]["span_ft"] / 2.0,
                "chord_ft": cg["canard"]["chord_ft"],
                "incidence_deg": cg["canard"]["incidence_deg"],
                "elevator": dict(cg["canard"]["elevator"], hinge_frac=0.75),
            },
            "winglets": {
                "root_x_ft": cg["winglets"]["root_x_ft"],
                "root_y_ft": cg["winglets"]["root_y_ft"],
                "root_z_ft": cg["winglets"]["root_z_ft"],
                "height_ft": cg["winglets"]["height_ft"],
                "root_chord_ft": cg["winglets"]["root_chord_ft"],
                "taper": cg["winglets"]["taper"],
                "aft_station_ft": cg["winglets"]["aft_station_ft"],
                "inward_cant_deg": cg["winglets"]["inward_cant_deg"],
                "toe_in_deg": cg["winglets"]["toe_in_deg"],
                "rudder": dict(cg["winglets"]["rudder"], hinge_frac=0.70),
            },
            "body": [[s["station_ft"], s["half_width_ft"], s["z_top_ft"], s["z_bot_ft"]]
                     for s in body_secs],
            "canopy": [[s["station_ft"], s["width_ft"], s["z_top_ft"], s["z_bot_ft"]]
                       for s in canopy_secs],
            "prop": {
                "x_ft": cg["propulsion"]["prop_x_ft"],
                "z_ft": cg["propulsion"]["prop_z_ft"],
                "diameter_ft": cg["propulsion"]["prop_diameter_ft"],
                "hub_diameter_ft": cg["propulsion"]["spinner_diameter_ft"],
            },
            "gear": {
                "nose_x_ft": cg["landing_gear"]["nose_x_ft"],
                "nose_wheel_diameter_ft": cg["landing_gear"]["nose_wheel_diameter_ft"],
                "main_x_ft": cg["landing_gear"]["main_x_ft"],
                "main_track_ft": cg["landing_gear"]["main_track_ft"],
                "main_wheel_diameter_ft": cg["landing_gear"]["main_wheel_diameter_ft"],
            },
        },
        "interior": spec["interior"]["spec_rows"],
        "interiorNote": spec["interior"]["note"],
        "gearControl": {
            "turnsFull": spec["interior"]["geometry"]["panel"]["nose_gear_crank"]["crank_turns_full"],
            "maxRetractDeg": cg["landing_gear"]["nose_retract"]["max_angle_deg"],
            "hinge": list(nose_retract_meta["pivot"]),
        },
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
    # Inline the potential-flow (VLM) core so the viewer stays fully offline.
    flow_core_path = HERE / "flow_core.js"
    flow_core = flow_core_path.read_text(encoding="utf-8")
    marker = "// __FLOW_CORE_INJECT__"
    if marker not in html:
        raise RuntimeError("flow core injection marker not found in viewer_template.html")
    html = html.replace(marker, flow_core)
    OUT.write_text(html, encoding="utf-8")
    total_verts = sum(len(m["v"]) // 3 for m in data["meshes"])
    total_tris = sum(len(m["i"]) // 3 for m in data["meshes"])
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1024:.1f} KiB | {len(data['meshes'])} meshes | {total_verts:,} verts | {total_tris:,} tris)")


if __name__ == "__main__":
    main()
