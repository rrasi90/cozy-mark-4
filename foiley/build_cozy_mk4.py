#!/usr/bin/env python3
"""Build the COZY Mark IV (4-place canard pusher) as a *volumetric* Foiley project.

Source geometry: this repository (DXF-digitised loft + corrected design spec,
see cozy_design_spec.json there), cross-checked against cozyaircraft.com /
cozybuilders.org (Catto 68 in 3-blade pusher prop, 500x5 main wheels with
wheelpants and airfoil-section gear struts, mechanically retractable nose gear
(standard plans: manual hand crank on the instrument panel + ratchet; electric
lift is an aftermarket option) modelled extended, Frieze ailerons,
outboard-only winglet rudders, elevator travel
+30/-15 deg, mandatory lower winglets).  Units ft -> m; Foiley plane axes
match the source datum: +X aft from the nose tip, +Y starboard, +Z up.

Everything is a closed solid in the .foiley project:
  * Wings/canard/winglets (upper + lower) - thick Foiley wings on the real
    Eppler 1230 / Roncz R1145MS ordinates, hinged control-surface foils.
  * Fuselage+cowl+spinner - triangulated superellipse loft resampled from
    the 38-station plan body loft with the bubble-canopy top merged in,
    continued aft through the engine cowl into the pusher spinner cone.
  * Propeller - triangulated 3-blade Catto-type 68 in pusher prop
    (twist from 74 in pitch), blades clear of the spinner.
  * Landing gear - airfoil-section main struts, wheelpants + 500x5 tyres,
    nose strut + wheel/pant, all triangulated solids; the retractable nose
    gear is manual in the standard plans: a hand crank on the centre
    instrument panel, ratchet drum, NG-61 torque tube, coupling/over-center
    block and nose spur/worm gears modelled as triangulated solids (separate
    fuse, 1.0 kg carved from the 6.0 kg nose-gear closure; gross mass/CG
    unchanged).  Electric nose lift (Wilhelmson/Orr) is an aftermarket option.
  * Masses - structure in wing/fuse masses + engine, fuel (52 US gal split
    left/right at the POH W&B arm FS 103 in), 4 occupants, baggage, and a
    detailed interior/internal-systems breakdown from cozy_design_spec.json
    (instrument panel/EFIS, batteries, nose ballast, seats, seatback/F22/F28/
    firewall/landing-gear bulkheads, fuel-tank shells, engine mount/exhaust/
    baffles/starter-alternators, landing brake).  Those parts are carved from
    the former 28 kg instrument closure, the 110 kg aft-systems closure and
    the 122 kg fuselage structure closure (no gross-mass change).  Gross
    2050 lb, empty 1050 lb, CG trimmed to FS 98.41 in (2.4996 m) by moving the
    residual aft-systems closure (iterated against `foiley plane info`).

Usage:  python build_cozy_mk4.py [--src path/to/cozy-repo] [--foiley path/to/foiley]
Output: cozy_mark4.foiley next to this script.
"""
import argparse, json, math, re, subprocess
from pathlib import Path

FT = 0.3048
LB = 0.45359237
GROSS_KG = 2050.0 * LB
TARGET_CG_X = 98.41 / 12.0 * FT


# ---------------------------------------------------------------- airfoils
def read_dat(path: Path):
    """Lednicer/Selig .dat -> Selig order (TE along upper to LE, back along
    lower), as Foiley's Foil stores it."""
    nums = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[2:]:
        parts = line.split()
        if len(parts) >= 2:
            try:
                nums.append((float(parts[0]), float(parts[1])))
            except ValueError:
                pass
    pts = []
    for p in nums:
        if not pts or abs(p[0] - pts[-1][0]) > 1e-12 or abs(p[1] - pts[-1][1]) > 1e-12:
            pts.append(p)
    if len(pts) > 2 and abs(pts[0][0] - pts[-1][0]) < 1e-9 and abs(pts[0][1] - pts[-1][1]) < 1e-9:
        pts.pop()
    xmin = min(p[0] for p in pts); xmax = max(p[0] for p in pts)
    pts = [((x - xmin) / (xmax - xmin), y / (xmax - xmin)) for x, y in pts]
    i_te = next(i for i, p in enumerate(pts) if p[0] > 0.999999)
    nxt = pts[(i_te + 1) % len(pts)]
    if nxt[0] < 0.01:      # Lednicer: upper LE->TE, then lower LE->TE
        loop = pts[:i_te + 1][::-1] + pts[i_te + 1:][1:]
    else:                  # Selig loop file
        loop = pts[i_te:] + pts[:i_te]
        if loop[1][0] > loop[0][0]:
            loop = [loop[0]] + loop[1:][::-1]
    return [p[0] for p in loop], [p[1] for p in loop]


def foil(name, xs, ys, note, hinge=None):
    return {"name": name, "x": xs, "y": ys, "hinge": hinge, "note": note}


# ------------------------------------------------------------- solid helpers
def _sub(a, b): return (a[0]-b[0], a[1]-b[1], a[2]-b[2])
def _cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def _dot(a, b): return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]
def _norm(a):
    l = math.sqrt(_dot(a, a)) or 1.0
    return (a[0]/l, a[1]/l, a[2]/l)


def signed_volume(tris):
    v = 0.0
    for a, b, c in tris:
        v += _dot(a, _cross(b, c)) / 6.0
    return v


def loft_tris(rings):
    """Closed triangulated loft through rings (each ring a list of 3D points,
    same count, ordered around).  End caps are fans.  Winding is normalised
    to outward by signed volume."""
    tris = []
    n = len(rings[0])
    for i in range(len(rings) - 1):
        for k in range(n):
            a = rings[i][k]; b = rings[i][(k+1) % n]
            c = rings[i+1][(k+1) % n]; d = rings[i+1][k]
            tris.append((a, c, b)); tris.append((a, d, c))
    for ring, flip in ((rings[0], True), (rings[-1], False)):
        cen = tuple(sum(p[j] for p in ring) / n for j in range(3))
        for k in range(n):
            a = ring[k]; b = ring[(k+1) % n]
            tris.append((cen, a, b) if flip else (cen, b, a))
    if signed_volume(tris) < 0:
        tris = [(a, c, b) for a, b, c in tris]
    return tris


def superellipse_ring(x, hw, hh, zc, exp=2.7, npts=28):
    ring = []
    for k in range(npts):
        th = 2 * math.pi * k / npts
        s, c = math.sin(th), math.cos(th)
        y = hw * math.copysign(abs(s) ** (2.0/exp), s)
        z = zc + hh * math.copysign(abs(c) ** (2.0/exp), c)
        ring.append((x, y, z))
    return ring


def fuse_from_tris(name, tris, mass):
    """Foiley triangulated Fuse JSON (points relative to position.x)."""
    lo_x = min(p[0] for t in tris for p in t)
    rel = [[{"x": p[0]-lo_x, "y": p[1], "z": p[2]} for p in t] for t in tris]
    return {"name": name, "position": {"x": lo_x, "y": 0.0, "z": 0.0},
            "frames": [], "exponent": 2.0, "nx": 0, "nh": 0, "mass": mass,
            "nurbs": None, "triangles": rel}


def interp_table(table, x):
    """Linear interp over [(x, v0, v1, ...)] rows."""
    if x <= table[0][0]:
        return table[0][1:]
    for a, b in zip(table, table[1:]):
        if x <= b[0]:
            t = (x - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
            return tuple(a[i] + t * (b[i] - a[i]) for i in range(1, len(a)))
    return table[-1][1:]


# ---------------------------------------------------------------- sections
def section(y_ft, chord_ft, le_x_ft, le_ref_ft, twist_deg, foil_name, nx, ny):
    return {"y": y_ft * FT, "chord": chord_ft * FT,
            "offset": (le_x_ft - le_ref_ft) * FT, "dihedral": 0.0,
            "twist": twist_deg, "foil_left": foil_name, "foil_right": foil_name,
            "nx": nx, "ny": ny, "xdist": "Cosine", "ydist": "Uniform"}


# --------------------------------------------------------------- fuselage loft
def fuselage_tris(src: Path, spec):
    body = json.loads((src / "body_loft.json").read_text(encoding="utf-8"))
    canopy = json.loads((src / "canopy_loft.json").read_text(encoding="utf-8"))
    ctop = [(s["station_ft"], s["z_top_ft"]) for s in canopy["sections"]]
    chalf = [(s["station_ft"], 0.5 * s["width_ft"]) for s in canopy["sections"]]

    def at(table, x):
        if x < table[0][0] or x > table[-1][0]:
            return None
        return interp_table([(a, b) for a, b in table], x)[0]

    # (x_ft, hw_bottom, hw_top, z_top, z_bot): the canopy bubble is narrower
    # than the hull, so upper and lower halves get different half-widths
    # (lower half keeps the full plan body width).
    raw = []
    for s in body["sections"]:
        if s["height_ft"] <= 0:
            continue
        x = s["station_ft"]; hw = s["half_width_ft"]
        zt = s["z_top_ft"]; zb = s["z_bot_ft"]
        hw_top = hw
        ct = at(ctop, x); chw = at(chalf, x)
        if ct is not None and ct > zt:
            zt = ct
            if chw is not None:
                hw_top = chw + 0.35 * (hw - chw)
        raw.append((x, hw, hw_top, zt, zb))

    # resample uniformly (linear interp also smooths the aft-body junction
    # step in z_bot over one 0.3 ft interval instead of a spline overshoot)
    def body_ring(x_ft, hw_bot, hw_top, zt, zb, exp=2.7, npts=28):
        zc = 0.5 * (zt + zb); hh_t = zt - zc; hh_b = zc - zb
        ring = []
        for k in range(npts):
            th = 2 * math.pi * k / npts
            s_, c_ = math.sin(th), math.cos(th)
            hw = (hw_top if c_ >= 0 else hw_bot) * FT
            hh = (hh_t if c_ >= 0 else hh_b) * FT
            ring.append((x_ft * FT,
                         hw * math.copysign(abs(s_) ** (2.0/exp), s_),
                         zc * FT + hh * math.copysign(abs(c_) ** (2.0/exp), c_)))
        return ring

    rings = []
    def add_ring(x_ft, hw, zt, zb, exp=2.7):
        rings.append(superellipse_ring(x_ft * FT, hw * FT, 0.5*(zt-zb)*FT,
                                       0.5*(zt+zb)*FT, exp))
    # nose tip: small section near x=0
    _, _, zt0, zb0 = interp_table(raw, 0.35)
    add_ring(0.04, 0.03, 0.5*(zt0+zb0)+0.03, 0.5*(zt0+zb0)-0.03)
    x = 0.35
    x_end = raw[-1][0]
    while x < x_end - 1e-9:
        hw_b, hw_t, zt, zb = interp_table(raw, x)
        rings.append(body_ring(x, hw_b, hw_t, zt, zb))
        x += 0.30
    hw_b, hw_t, zt, zb = interp_table(raw, x_end)
    rings.append(body_ring(x_end, hw_b, hw_t, zt, zb))

    # spinner cone aft of the tail face (axis at prop_z, base r = spinner/2)
    pr = spec["propulsion"]
    zc = pr["prop_z_ft"]; r0 = 0.5 * pr["spinner_diameter_ft"]
    x_tip = pr["spinner_x_ft"] + pr["spinner_length_ft"]
    for xf, rf in ((pr["spinner_x_ft"] + 0.04, r0 * 1.18),
                   (pr["prop_x_ft"], r0),
                   (pr["spinner_x_ft"] + 0.55, r0 * 0.94),
                   (pr["spinner_x_ft"] + 0.95, r0 * 0.74),
                   (x_tip - 0.16, r0 * 0.40),
                   (x_tip, 0.02)):
        add_ring(xf, rf, zc + rf, zc - rf, exp=2.2)
    return loft_tris(rings)


# ---------------------------------------------------------------- propeller
def prop_tris(spec):
    pr = spec["propulsion"]
    R = 0.5 * pr["prop_diameter_ft"] * FT
    # disc 0.2 ft aft of the spec station so blade roots clear the spinner cone
    cx, cz = (pr["prop_x_ft"] + 0.20) * FT, pr["prop_z_ft"] * FT
    pitch = 74.0 * 0.0254                      # Catto 68x74 typical shop pitch
    stations = [(0.23, 0.135, 0.15), (0.34, 0.158, 0.125), (0.48, 0.168, 0.11),
                (0.62, 0.163, 0.102), (0.75, 0.148, 0.094), (0.86, 0.122, 0.088),
                (0.96, 0.085, 0.085), (1.0, 0.045, 0.09)]
    tris = []
    for k in range(3):
        phi = math.radians(90 + 120 * k)
        er = (0.0, math.cos(phi), math.sin(phi))
        et = (0.0, -math.sin(phi), math.cos(phi))
        rings = []
        for rf, chord_f, tc in stations:
            r = rf * R
            beta = min(math.atan(pitch / (2 * math.pi * r)), math.radians(42))
            ec = (math.sin(beta), et[1]*math.cos(beta), et[2]*math.cos(beta))
            en = _norm(_cross(ec, er))
            ring = []
            xs = [1.0 - i/7 for i in range(8)] + [i/7 for i in range(1, 8)]
            for idx, xc in enumerate(xs):
                sgn = 1.0 if idx < 8 else -1.0     # upper TE->LE, then lower LE->TE
                yt = sgn * 5*tc*(0.2969*math.sqrt(max(xc, 0)) - 0.1260*xc
                                 - 0.3516*xc**2 + 0.2843*xc**3 - 0.1015*xc**4)
                p = tuple((cx, 0.0, cz)[j] + er[j]*r
                          + ec[j]*(xc - 0.35)*chord_f
                          + en[j]*yt*chord_f for j in range(3))
                ring.append(p)
            rings.append(ring)
        tris.extend(loft_tris(rings))
    return tris


# ---------------------------------------------------------------- gear solids
def tube_tris(path, axes, npts=14):
    """Loft elliptical sections along a polyline path. axes[i] = (a_x, b)
    semi-axes (chord along world X, thickness across the path plane)."""
    rings = []
    for i, p in enumerate(path):
        q0 = path[max(i-1, 0)]; q1 = path[min(i+1, len(path)-1)]
        t = _norm(_sub(q1, q0))
        n2 = _norm(_cross(t, (1.0, 0.0, 0.0))) if abs(t[0]) < 0.9 else _norm(_cross(t, (0.0, 1.0, 0.0)))
        a, b = axes[i]
        ring = []
        for k in range(npts):
            th = 2 * math.pi * k / npts
            ring.append(tuple(p[j] + (1.0 if j == 0 else 0.0) * a * math.cos(th)
                              + n2[j] * b * math.sin(th) for j in range(3)))
        rings.append(ring)
    return loft_tris(rings)


def disc_loft(center, profile, npts=24):
    """Loft rings along the axle (Y). profile = [(y_offset_from_center, radius)]."""
    cx, cyy, cz = center
    rings = []
    for y_off, r in profile:
        ring = []
        for k in range(npts):
            th = 2 * math.pi * k / npts
            ring.append((cx + r * math.cos(th), cyy + y_off,
                         cz + r * math.sin(th)))
        rings.append(ring)
    return loft_tris(rings)


def tire_tris(center, R, width, rim_r):
    """Aircraft tire: flat crown, rounded shoulders down to the bead/seat."""
    prof = []
    for wf in (-1.0, -0.92, -0.8, -0.65, -0.45, -0.25, 0.0, 0.25, 0.45, 0.65, 0.8, 0.92, 1.0):
        aw = abs(wf)
        drop = 0.0 if aw <= 0.45 else ((aw - 0.45) / 0.55) ** 1.7
        prof.append((wf * 0.5 * width, R - (R - rim_r) * drop))
    return disc_loft(center, prof)


def hub_tris(center, rim_r, width, side):
    """Wheel hub/rim with axle nut on the outboard face (side = +1 starboard)."""
    w2 = 0.5 * width
    prof = [(-0.78 * w2, 0.55 * rim_r), (-0.72 * w2, rim_r), (0.72 * w2, rim_r),
            (0.78 * w2, 0.55 * rim_r)]
    prof = [(side * y if side > 0 else y, r) for y, r in prof]
    tris = disc_loft(center, sorted(prof))
    nut_r = 0.55 / 12 * FT
    nut_prof = [(side * 0.72 * w2, nut_r), (side * 1.02 * w2, nut_r)]
    tris += disc_loft(center, sorted(nut_prof))
    return tris


def brake_tris(center, disc_r, side):
    """Brake disc (inboard face) + caliper block at the aft edge of the disc."""
    cx, cyy, cz = center
    y_disc = cyy - side * (0.30 * FT)
    prof = [(y_disc - cyy - 0.018 * FT, disc_r), (y_disc - cyy + 0.018 * FT, disc_r)]
    tris = disc_loft(center, prof)
    tris += pant_loft((cx + 0.72 * disc_r, y_disc, cz + 0.15 * disc_r),
                      length=0.42 * FT, hw=0.10 * FT, hh=0.16 * FT)
    return tris


def rod_tris(p0, p1, r, npts=10, r1=None):
    """Closed cylinder (rod) between two 3D points with end caps."""
    p0 = tuple(float(v) for v in p0)
    p1 = tuple(float(v) for v in p1)
    t = _norm(_sub(p1, p0))
    ref = (0.0, 1.0, 0.0) if abs(t[1]) < 0.9 else (1.0, 0.0, 0.0)
    u = _norm(_cross(t, ref))
    v = _cross(t, u)
    rr1 = r if r1 is None else r1
    rings = []
    for p, rr in ((p0, r), (p1, rr1)):
        ring = []
        for k in range(npts):
            a = 2.0 * math.pi * k / npts
            ca, sa = math.cos(a), math.sin(a)
            ring.append(tuple(p[j] + rr * (ca * u[j] + sa * v[j]) for j in range(3)))
        rings.append(ring)
    return loft_tris(rings)


def box_tris(cx, cy, cz, hx, hy, hz):
    """Closed axis-aligned box with half-sizes hx, hy, hz."""
    pts = [(cx + sx * hx, cy + sy * hy, cz + sz * hz)
           for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    # index = (sx>0)*4 + (sy>0)*2 + (sz>0)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
             (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = []
    for a, b, c, d in quads:
        tris.append((pts[a], pts[b], pts[c]))
        tris.append((pts[a], pts[c], pts[d]))
    if signed_volume(tris) < 0:
        tris = [(a, c, b) for a, b, c in tris]
    return tris


def nose_retract_tris(pn, lg):
    """Manual nose-gear retraction mechanism (standard plans): hand crank +
    ratchet on the centre instrument panel, NG-61 torque tube down the nose,
    coupling/over-center block and nose-gear spur/worm gears.  Positions come
    from cozy_design_spec.json (panel.nose_gear_crank, landing_gear.nose_retract);
    geometry is an approximate derivation, not a plan-exact mechanism."""
    nc = pn["nose_gear_crank"]
    cxp = pn["x_front"] * FT
    y, z = nc["y"] * FT, nc["z"] * FT
    hy_g, hz_g = nc["handle_y"] * FT, nc["handle_z"] * FT
    knob_x = nc["knob_x"] * FT
    rx0, rx1 = nc["ratchet_x0"] * FT, nc["ratchet_x1"] * FT
    rr = nc["ratchet_radius"] * FT
    t1 = tuple(v * FT for v in nc["torque_tube_end"])
    hub_x = cxp - 0.08 * FT
    tris = []
    # panel bearing block + crank shaft through the IP
    tris += box_tris(cxp + 0.035 * FT, y, z, 0.035 * FT, 0.06 * FT, 0.06 * FT)
    hub = (hub_x, y, z)
    tris += rod_tris(hub, (rx1, y, z), 0.022 * FT, 8)
    # crank arm + grip/knob
    arm_end = (hub_x, hy_g, hz_g)
    tris += rod_tris(hub, arm_end, 0.020 * FT, 6)
    tris += rod_tris(arm_end, (knob_x, hy_g, hz_g), 0.030 * FT, 8)
    # ratchet drum (locks the crank up/down)
    tris += rod_tris((rx0, y, z), (rx1, y, z), rr, 16)
    # NG-61 torque tube from the ratchet to the nose compartment
    t0 = (rx1, y, z)
    tris += rod_tris(t0, t1, 0.028 * FT, 8)
    # coupling / over-center block at the torque-tube nose end
    tris += box_tris(t1[0], t1[1], t1[2], 0.05 * FT, 0.05 * FT, 0.05 * FT)
    # nose-gear spur gear on the hinge axis + worm/pinion on the tube axis
    ret = lg["nose_retract"]
    hx, hy, hz = (ret["hinge_x_ft"] * FT, ret["hinge_y_ft"] * FT,
                  ret["hinge_z_ft"] * FT)
    tris += rod_tris((hx, hy - 0.035 * FT, hz), (hx, hy + 0.035 * FT, hz),
                     0.17 * FT, 20)
    tris += rod_tris((t1[0] + 0.05 * FT, 0.0, t1[2] - 0.02 * FT),
                     (t1[0] - 0.07 * FT, 0.0, t1[2] - 0.20 * FT),
                     0.065 * FT, 12)
    # over-center down-lock link from the coupling to the nose strut
    tris += rod_tris((t1[0], 0.0, t1[2] - 0.05 * FT), (hx, 0.0, hz - 0.16 * FT),
                     0.030 * FT, 8)
    tris += box_tris(hx + 0.02 * FT, 0.0, hz, 0.07 * FT, 0.09 * FT, 0.05 * FT)
    return tris


def build(src: Path, ballast_x: float):
    spec = json.loads((src / "cozy_design_spec.json").read_text(encoding="utf-8"))
    g = spec["corrected_geometry"]
    pub = spec["published_specs"]

    ex, ey = read_dat(src / "airfoil" / "e1230.dat")
    rx, ry = read_dat(src / "airfoil" / "r1145ms.dat")
    exm = ex[::-1]; eym = [-v for v in ey][::-1]     # mirrored, Selig order kept
    foils = [
        foil("E1230", ex, ey, "Eppler 1230 (main wing / winglets)"),
        foil("E1230 (aileron)", ex, ey, "E1230, Frieze aileron hinge 0.80c", [0.80, 0.5]),
        foil("E1230 (rudder)", ex, ey, "E1230, winglet rudder hinge 0.70c", [0.70, 0.5]),
        foil("E1230L", exm, eym, "E1230 mirrored (port side)"),
        foil("E1230L (rudder)", exm, eym, "E1230 mirrored, port rudder hinge 0.70c", [0.70, 0.5]),
        foil("R1145MS", rx, ry, "Roncz R1145MS (canard)"),
        foil("R1145MS (elevator)", rx, ry, "R1145MS, elevator hinge 0.75c", [0.75, 0.5]),
    ]

    # ---- main wing -------------------------------------------------------
    mw = g["main_wing"]
    stations = [(s["y_ft"], s["le_x_ft"], s["chord_ft"], s["twist_deg"])
                for s in mw["sections"]]
    le_ref = stations[0][1]
    wing_z = mw["z_ft"] * FT
    main_plan = [(0.0, "E1230", 12), (1.7, "E1230", 24), (5.69, "E1230", 3),
                 (5.90, "E1230 (aileron)", 28), (10.91, "E1230 (aileron)", 3),
                 (11.12, "E1230", 16), (mw["sections"][-1]["y_ft"], "E1230", 8)]
    main_secs = []
    for y_ft, fname, ny in main_plan:
        le, chord, twist = interp_table([(a[0], a[1], a[2], a[3]) for a in stations], y_ft)
        main_secs.append(section(y_ft, chord, le, le_ref, twist, fname, 21, ny))
    main_wing = {"name": "Main wing", "kind": "Main", "sections": main_secs,
                 "position": {"x": le_ref * FT, "y": 0.0, "z": wing_z},
                 "rx": 0.0, "ry": 0.0, "two_sided": True, "symmetric": True,
                 "close_inner": False, "mass": 62.0, "point_masses": []}

    # ---- canard ----------------------------------------------------------
    cd = g["canard"]
    half = cd["span_ft"] / 2.0
    can_plan = [(0.0, "R1145MS", 10), (1.20, "R1145MS", 3),
                (1.38, "R1145MS (elevator)", 24), (6.00, "R1145MS (elevator)", 3),
                (half, "R1145MS", 6)]
    can_secs = [section(y, cd["chord_ft"], cd["x_ft"], cd["x_ft"], 0.0, f, 13, ny)
                for y, f, ny in can_plan]
    canard = {"name": "Canard (elevator)", "kind": "Elevator", "sections": can_secs,
              "position": {"x": cd["x_ft"] * FT, "y": 0.0, "z": cd["z_ft"] * FT},
              "rx": 0.0, "ry": cd["incidence_deg"], "two_sided": True,
              "symmetric": True, "close_inner": False, "mass": 9.0,
              "point_masses": []}

    # ---- winglets (upper + lower) ------------------------------------------
    # DXF front view: total vertical extent 4.53 ft, of which ~4.03 ft above
    # the wing centroid and ~0.50 ft below (mandatory lower winglets).
    wl = g["winglets"]
    cant_deg = wl["inward_cant_deg"]
    cant = math.radians(cant_deg)
    tip_chord_ft = wl["root_chord_ft"] * wl["taper"]
    tip_offset_ft = (wl["aft_station_ft"] - wl["root_x_ft"] - tip_chord_ft)

    def winglet(side, upper):
        vert_ft = 4.03 if upper else 0.50
        geom_ft = vert_ft / math.cos(cant)
        if upper:
            tip_c = tip_chord_ft
            tip_off = tip_offset_ft
            fname = "E1230 (rudder)" if side > 0 else "E1230L (rudder)"
            twist = 1.5
            rx = 90.0 + side * cant_deg
            mass = 4.2
        else:
            tip_c = wl["root_chord_ft"] * 0.55
            tip_off = tip_offset_ft / (4.03 / math.cos(cant)) * geom_ft
            fname = "E1230" if side > 0 else "E1230L"
            twist = -1.5
            rx = -(90.0 - side * cant_deg) if side > 0 else -(90.0 + cant_deg)
            mass = 1.2
        name = f"Winglet {'R' if side > 0 else 'L'}{' U' if upper else ' Lw'}"
        secs = [section(0.0, wl["root_chord_ft"], wl["root_x_ft"], wl["root_x_ft"],
                        twist, fname, 13, 12),
                section(geom_ft, tip_c, wl["root_x_ft"] + tip_off,
                        wl["root_x_ft"], twist, fname, 13, 6)]
        return {"name": name, "kind": "Fin", "sections": secs,
                "position": {"x": wl["root_x_ft"] * FT,
                             "y": side * wl["root_y_ft"] * FT, "z": wl["root_z_ft"] * FT},
                "rx": rx, "ry": 0.0, "two_sided": False, "symmetric": False,
                "close_inner": False, "mass": mass, "point_masses": []}

    wings = [main_wing, canard,
             winglet(+1, True), winglet(-1, True),
             winglet(+1, False), winglet(-1, False)]

    # ---- interior / internal-systems mass breakdown --------------------------
    pt = lambda tag, mass, x_ft, z_ft, y=0.0: {
        "tag": tag, "mass": mass,
        "position": {"x": x_ft * FT, "y": y * FT, "z": z_ft * FT}}
    ig = spec["interior"]["geometry"]
    seats_g = ig["seats"]
    pn = ig["panel"]
    tk = ig["fuel_tanks"]
    en = ig["engine"]
    lb = ig["landing_brake"]
    bt = ig["batteries"]
    nb = ig["nose_ballast"]
    fw = ig["firewall"]
    # (a) carved from the former 28 kg instrument/battery/nose closure
    #     instrument panel 14 + batteries 4.4 + nose ballast 9.6 = 28.0 kg
    part_points = [
        pt("Interior: instrument panel + dual EFIS + avionics", 14.0,
           0.5 * (pn["x_front"] + pn["x_back"]), 0.5 * (pn["z_bottom"] + pn["z_top"])),
        pt("Interior: batteries + ATO/ground fuse buses", 4.4 / 2.0, bt["x"], bt["z"], bt["y"]),
        pt("Interior: batteries + ATO/ground fuse buses", 4.4 / 2.0, bt["x"], bt["z"], -bt["y"]),
        pt("Interior: nose ballast / nose equipment", 9.6, nb["x"], nb["z"]),
    ]
    # (b) carved from the former 110 kg engine-mount/aft-systems closure
    #     mount 5 + exhaust 6 + baffles 2 + starter/alternators 8 = 21.0 kg
    acc = en["accessory_masses_kg"]
    part_points += [
        pt("Interior: engine mount", acc["mount"], en["mount_x"] + 0.72, 0.5 * sum(en["mount_z"])),
        pt("Interior: exhaust system", acc["exhaust"], 0.5 * (en["x"] - 0.25 + en["exhaust_x_end"]),
           en["exhaust_z"] + 0.15),
        pt("Interior: cooling baffles", acc["baffles"], en["x"], en["z"] + 0.10),
        pt("Interior: starter + alternators", acc["starter_alternators"], en["x"] - 0.50, en["z"] - 0.46),
    ]
    # (c) carved from the 122 kg fuselage structure closure (seats, bulkheads,
    #     firewall, fuel-tank shells, landing brake = 24.24 kg)
    fus_part_mass = (
        4.0 + 3.6 + 2.34 + 1.41 + 3.18 + 2.21 + 5.0 + 2.5
    )
    part_points += [
        pt("Interior: front seats (2)", 4.0, 57.0 / 12.0, 3.20),
        pt("Interior: rear seats (2)", 3.6, 101.0 / 12.0, 3.15),
        pt("Interior: front seatback bulkhead", 2.34,
           0.5 * (seats_g["front"]["bulkhead_x0"] + seats_g["front"]["bulkhead_x1"]),
           0.5 * (seats_g["front"]["bulkhead_z0"] + seats_g["front"]["bulkhead_z1"])),
        pt("Interior: bulkhead F22", 1.11, 22.04 / 12.0, 3.20),
        pt("Interior: bulkhead F28", 0.30, 28.0 / 12.0, 3.20),
        pt("Interior: firewall", 3.18, fw["x"], 0.5 * (fw["z_bottom"] + fw["z_top"])),
        pt("Interior: landing-gear bulkhead", 2.21, g["landing_gear"]["main_x_ft"], 3.62),
        pt("Interior: strake fuel-tank shells", 2.5, 103.0 / 12.0,
           g["main_wing"]["z_ft"] + 0.25, g["internal_envelopes"]["fuel_strake"]["y_ft"]),
        pt("Interior: strake fuel-tank shells", 2.5, 103.0 / 12.0,
           g["main_wing"]["z_ft"] + 0.25, -g["internal_envelopes"]["fuel_strake"]["y_ft"]),
        pt("Interior: landing brake + actuator", 2.5, lb["hinge_x"] + 0.5 * lb["length"], lb["z"] + 0.02),
    ]

    # ---- volumetric fuses ---------------------------------------------------
    fuses = []
    fuses.append(fuse_from_tris("Fuselage+Cowl+Spinner", fuselage_tris(src, g), 122.0 - fus_part_mass))
    fuses.append(fuse_from_tris("Propeller 3-blade 68in", prop_tris(g), 6.0))

    lg = g["landing_gear"]
    # Fitted hardware (kit list): mains McCreary 500-5 on 5-in wheels
    # (Cleveland 199-152 plans / Matco W51LT upgrade), nose 10x3.50-4 on 4-in rim.
    MAIN_R = 6.375 / 12 * FT      # 500-5 overall radius
    MAIN_W = 4.9 / 12 * FT        # 500-5 section width
    MAIN_RIM = 2.5 / 12 * FT
    NOSE_R = 0.5 * lg["nose_wheel_diameter_ft"] * FT   # 10.02 in (DXF) ~ 10x3.50-4
    NOSE_W = 3.5 / 12 * FT
    NOSE_RIM = 2.0 / 12 * FT
    for side in (+1, -1):
        s = side
        path = [(lg["main_x_ft"]*FT, s*1.42*FT, 2.62*FT),
                ((lg["main_x_ft"]+0.13)*FT, s*2.25*FT, 1.25*FT),
                ((lg["main_x_ft"]+0.05)*FT, s*2.70*FT, 0.75*FT),
                (lg["main_x_ft"]*FT, s*2.82*FT, MAIN_R + 0.05*FT)]
        axes = [(0.17*FT, 0.065*FT), (0.155*FT, 0.06*FT),
                (0.14*FT, 0.055*FT), (0.125*FT, 0.05*FT)]
        tris = tube_tris(path, axes)
        wc = (lg["main_x_ft"]*FT, s*0.5*lg["main_track_ft"]*FT, MAIN_R)
        tris += tire_tris(wc, MAIN_R, MAIN_W, MAIN_RIM)
        tris += hub_tris(wc, MAIN_RIM, MAIN_W, s)
        tris += brake_tris(wc, 0.92 * MAIN_RIM, s)
        tris += pant_loft((wc[0], wc[1], wc[2] + 0.15*FT), length=2.3*FT,
                          hw=0.27*FT, hh=0.60*FT)
        fuses.append(fuse_from_tris(f"Main gear {'R' if s > 0 else 'L'} + wheel pant", tris, 13.0))

    npath = [(lg["nose_x_ft"]*FT, 0.0, 2.34*FT),
             ((lg["nose_x_ft"]+0.07)*FT, 0.0, 1.30*FT),
             (lg["nose_x_ft"]*FT, 0.0, 0.45*FT)]
    naxes = [(0.075*FT, 0.05*FT), (0.07*FT, 0.045*FT), (0.065*FT, 0.042*FT)]
    ntris = tube_tris(npath, naxes)
    nwc = (lg["nose_x_ft"]*FT, 0.0, NOSE_R)
    for fs in (+1, -1):   # fork arms either side of the nose tire
        fpath = [(lg["nose_x_ft"]*FT, fs*0.06*FT, 0.98*FT),
                 ((lg["nose_x_ft"]+0.02)*FT, fs*(0.5*NOSE_W + 0.035*FT), 0.65*FT),
                 (lg["nose_x_ft"]*FT, fs*(0.5*NOSE_W + 0.035*FT), NOSE_R + 0.02*FT)]
        faxes = [(0.055*FT, 0.028*FT), (0.05*FT, 0.026*FT), (0.045*FT, 0.024*FT)]
        ntris += tube_tris(fpath, faxes)
    ntris += tire_tris(nwc, NOSE_R, NOSE_W, NOSE_RIM)
    ntris += hub_tris(nwc, NOSE_RIM, NOSE_W, +1)
    ntris += pant_loft((nwc[0], 0.0, nwc[2] + 0.07*FT), length=1.7*FT,
                       hw=0.20*FT, hh=0.42*FT)
    # 6.0 kg nose-gear closure split 5.0 kg gear+wheel / 1.0 kg manual retract
    # mechanism so the gross mass and trimmed CG stay unchanged.
    fuses.append(fuse_from_tris("Nose gear (extended) + wheel", ntris, 5.0))
    fuses.append(fuse_from_tris(
        "Manual nose-gear retract (crank + ratchet + NG-61)", 
        nose_retract_tris(pn, lg), 1.0))

    # ---- masses -------------------------------------------------------------
    pr = g["propulsion"]; ie = g["internal_envelopes"]
    fuel_arm = 103.0 / 12.0          # POH W&B fuel arm FS 103 in
    fuel_half = 141.5 / 2.0
    points = [
        pt("Lycoming O-360 engine", 95.0, 12.7, pr["cowl_z_ft"]),
        pt("Fuel 52 US gal - left strake (FS 103 in)", fuel_half, fuel_arm,
           ie["fuel_strake"]["z_ft"], ie["fuel_strake"]["y_ft"]),
        pt("Fuel 52 US gal - right strake (FS 103 in)", fuel_half, fuel_arm,
           ie["fuel_strake"]["z_ft"], -ie["fuel_strake"]["y_ft"]),
        pt("Front occupants 2x78 kg", 156.0, ie["front_occupants"]["x_ft"],
           ie["front_occupants"]["z_ft"]),
        pt("Rear occupants 2x74 kg", 148.0, ie["rear_occupants"]["x_ft"],
           ie["rear_occupants"]["z_ft"]),
    ] + part_points + [
        {"tag": "Aft systems / empty-weight closure (residual, CG trimmed)",
         "mass": 110.0 - sum(acc.values()), "position": {"x": ballast_x, "y": 0.0, "z": 1.15}},
    ]
    booked = (sum(w["mass"] for w in wings) + sum(f["mass"] for f in fuses)
              + sum(p["mass"] for p in points))
    baggage = GROSS_KG - booked
    points.append(pt("Baggage behind rear seats (gross-weight closure)",
                     baggage, 12.0, 3.8))

    plane = {"name": "COZY Mark IV",
             "description": ("4-place composite canard pusher, Lycoming O-360, Catto 68in "
                             "3-blade pusher prop. Fully volumetric: triangulated "
                             "fuselage/cowl/spinner loft, prop blades, landing gear with "
                             "wheelpants; thick wings on Eppler 1230 / Roncz R1145MS. "
                             "Nose gear retracts manually in the standard plans: hand crank "
                             "+ ratchet on the centre instrument panel, NG-61 torque tube, "
                             "coupling/over-center lock and nose spur/worm gears are modelled "
                             "as a separate solid fuse (1.0 kg carved from the 6.0 kg nose-gear "
                             "closure; gross mass/CG unchanged). On the ground the nose must be "
                             "held up by hand - never crank with weight on the nose wheel; the "
                             "electric nose lift (Wilhelmson/Orr) is an aftermarket option. "
                             "Built from the DXF loft in this repository; see README.md."),
             "wings": wings, "fuses": fuses, "point_masses": points}
    return {"format": 2, "name": "COZY Mark IV", "foils": foils,
            "foil_polars": [], "planes": [plane], "plane_polars": []}


def pant_loft(center, length, hw, hh):
    cx, cyy, cz = center
    prof = [(-0.50, 0.30, 0.78), (-0.30, 0.85, 0.99), (0.0, 1.0, 1.0),
            (0.30, 0.88, 0.92), (0.48, 0.45, 0.62), (0.52, 0.08, 0.30)]
    rings = [[(p[0], p[1] + cyy, p[2])
              for p in superellipse_ring(cx + sf*length, hw*wf, hh*hf, cz, 2.4, 20)]
             for sf, wf, hf in prof]
    return loft_tris(rings)


BALLAST_MASS = 110.0 - 21.0   # residual aft-systems closure after accessory carve


def cog_x(foiley: Path, project: Path):
    out = subprocess.run([str(foiley), "plane", "info", str(project)],
                         capture_output=True, text=True, timeout=300).stdout
    m = re.search(r"mass\s+([\d.]+)\s+kg\s+CoG\s+\(\s*(-?[\d.]+)", out)
    if not m:
        raise RuntimeError(f"could not parse CoG from:\n{out}")
    return float(m.group(1)), float(m.group(2))


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", default="",
                    help="cozy source repo (default: parent of this folder)")
    ap.add_argument("--foiley", default="",
                    help="foiley CLI binary for CG iteration "
                         "(default: $FOILEY_EXE, else `foiley` on PATH, else skip)")
    ap.add_argument("--out", default=str(here / "cozy_mark4.foiley"))
    args = ap.parse_args()
    src = Path(args.src) if args.src else here.parent

    import os, shutil
    foiley = Path(args.foiley or os.environ.get("FOILEY_EXE")
                  or shutil.which("foiley") or shutil.which("foiley.exe") or "")
    ballast_x = 3.6
    out = Path(args.out)
    for attempt in range(6):
        project = build(src, ballast_x)
        out.write_text(json.dumps(project), encoding="utf-8")
        if not foiley.exists():
            print(f"wrote {out} (no foiley binary; CG iteration skipped)")
            return
        mass, cx = cog_x(foiley, out)
        print(f"attempt {attempt}: mass {mass:.2f} kg  CoG x {cx:.4f} m "
              f"(target {TARGET_CG_X:.4f}, ballast x {ballast_x:.3f})")
        if abs(cx - TARGET_CG_X) < 0.002:
            break
        ballast_x += (TARGET_CG_X - cx) * mass / BALLAST_MASS
        ballast_x = min(max(ballast_x, 2.5), 4.35)
    print(f"final: {out}")


if __name__ == "__main__":
    main()
