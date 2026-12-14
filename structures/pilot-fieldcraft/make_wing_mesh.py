#!/usr/bin/env python3
"""Structured hex mesh of the right main-wing panel for the FieldCraft pilot.

Stations along the span use the corrected wing geometry (cozy_design_spec.json);
section grids use cosine spacing chordwise and through thickness (vertical
mapping between lower/upper surfaces, twist applied about the quarter chord).
Writes a Gmsh MSH 4.1 file (physical volume "wing") and a JSON sidecar with
node sets: root section nodes and quarter-chord node sets per span band, plus
the per-band lift forces at +3.8g scaled from the Foiley T1 spanload
(foiley/analysis_t1_vlm2.json, alpha=2 deg point).

Usage: python make_wing_mesh.py [--span-stations N]
Output: wing_panel.msh, wing_panel_sets.json (next to this script)
"""
import argparse, json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FT = 0.3048


def read_dat(path):
    nums = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[2:]:
        t = line.split()
        if len(t) >= 2:
            try:
                nums.append((float(t[0]), float(t[1])))
            except ValueError:
                pass
    return nums


def surfaces(dat):
    """Upper/lower surface interpolants from a Lednicer dat (upper LE->TE, lower LE->TE)."""
    xmax = max(x for x, _ in dat)
    i_te = next(i for i, p in enumerate(dat) if p[0] > 0.999999 * xmax)
    upper = sorted(dat[: i_te + 1])
    lower = sorted(dat[i_te + 1:])
    def interp(tab, x):
        if x <= tab[0][0]:
            return tab[0][1]
        for a, b in zip(tab, tab[1:]):
            if x <= b[0]:
                t = (x - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
                return a[1] + t * (b[1] - a[1])
        return tab[-1][1]
    return (lambda x: interp(upper, x)), (lambda x: interp(lower, x))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--span-stations", type=int, default=21)
    args = ap.parse_args()

    spec = json.loads((ROOT / "cozy_design_spec.json").read_text(encoding="utf-8"))
    g = spec["corrected_geometry"]
    mw = g["main_wing"]
    stations = [(s["y_ft"], s["le_x_ft"], s["chord_ft"], s["twist_deg"]) for s in mw["sections"]]
    wing_z_ft = mw["z_ft"]

    def section_at(y_ft):
        for a, b in zip(stations, stations[1:]):
            if y_ft <= b[0]:
                t = (y_ft - a[0]) / (b[0] - a[0])
                return tuple(a[i] + t * (b[i] - a[i]) for i in (1, 2, 3))
        return stations[-1][1:]

    up, lo = surfaces(read_dat(ROOT / "airfoil" / "e1230.dat"))
    NX, NY = 28, 9                       # chordwise x through-thickness nodes per section
    y0_ft, y1_ft = 1.7, stations[-1][0]  # fuselage side -> tip
    ys_ft = [y0_ft + (y1_ft - y0_ft) * i / (args.span_stations - 1) for i in range(args.span_stations)]
    xi = [0.5 - 0.5 * math.cos(math.pi * i / (NX - 1)) for i in range(NX)]          # cosine 0..1
    tj = [0.5 - 0.5 * math.cos(math.pi * j / (NY - 1)) for j in range(NY)]          # cosine layers

    nodes = []          # (x, y, z) metres, Foiley axes: x aft, y starboard, z up
    for y_ft in ys_ft:
        le_ft, chord_ft, twist_deg = section_at(y_ft)
        th = math.radians(twist_deg)
        qc_x = le_ft + 0.25 * chord_ft
        for xv in xi:
            x0 = le_ft + xv * chord_ft
            zlo, zhi = lo(xv) * chord_ft, up(xv) * chord_ft   # relative to LE in ft (foil coords x chord)
            for tv in tj:
                zz = zlo + tv * (zhi - zlo)
                # rotate (x,z) about quarter-chord point by twist (nose-up positive)
                dx, dz = x0 - qc_x, zz
                xr = qc_x + dx * math.cos(th) - dz * math.sin(th)
                zr = dx * math.sin(th) + dz * math.cos(th)
                nodes.append((xr * FT, y_ft * FT, (wing_z_ft + zr) * FT))

    def nid(si, ix, iy):
        return si * (NX * NY) + ix * NY + iy + 1     # 1-based

    elems = []
    NS = args.span_stations
    for si in range(NS - 1):
        for ix in range(NX - 1):
            for iy in range(NY - 1):
                # node order (thickness, chord, span) gives a positive Jacobian
                # for Gmsh hex8: (n2-n1) x (n4-n1) points along +span (n5-n1)
                n = [nid(si, ix, iy), nid(si, ix, iy + 1), nid(si, ix + 1, iy + 1), nid(si, ix + 1, iy),
                     nid(si + 1, ix, iy), nid(si + 1, ix, iy + 1), nid(si + 1, ix + 1, iy + 1), nid(si + 1, ix + 1, iy)]
                elems.append(n)

    # --- per-band lift at +3.8g from Foiley T1 strips (alpha=2 point) ---
    t1 = json.loads((ROOT / "foiley" / "analysis_t1_vlm2.json").read_text(encoding="utf-8"))
    p2 = [q for q in t1["points"] if q["alpha"] == 2][0]
    W = 929.8644 * 9.81
    q_dyn = 0.5 * 1.225 * p2["velocity"] ** 2
    scale = (3.8 * W) / (q_dyn * p2["cl"] * t1["ref_dims"][0])
    strips = sorted([s for s in p2["strips"] if s["wing"] == 0 and s["span_pos"] > 0],
                    key=lambda s: s["span_pos"])
    bands = []
    for si in range(NS - 1):
        ya, yb = ys_ft[si] * FT, ys_ft[si + 1] * FT
        F = 0.0
        for i, s in enumerate(strips):
            dw = (strips[i + 1]["span_pos"] - s["span_pos"]) if i + 1 < len(strips) else 0.0
            yc = s["span_pos"] + 0.5 * dw
            if ya <= yc < yb or (si == NS - 2 and yc >= ya):
                F += s["lift_per_span"] * dw * scale
        bands.append(F)
    iq = min(range(NX), key=lambda i: abs(xi[i] - 0.25))
    sidecar = {
        "element_count": len(elems),
        "root_nodes": [nid(0, ix, iy) for ix in range(NX) for iy in range(NY)],
        "tip_qc_nodes": [nid(NS - 1, iq, iy) for iy in range(NY)],
        "band_loads": [
            {"set": f"lift_s{si:02d}",
             "nodes": [nid(si, iq, iy) for iy in range(NY)],
             "force_z_N": bands[si]}
            for si in range(NS - 1) if bands[si] > 1.0],
        "total_lift_N": sum(bands),
        "scale_to_3p8g": scale,
        "station_y_m": [round(y * FT, 4) for y in ys_ft],
        "iq": iq,
    }

    # --- write Gmsh MSH 4.1 ---
    out = HERE / "wing_panel.msh"
    with open(out, "w", encoding="utf-8") as f:
        f.write("$MeshFormat\n4.1 0 8\n$EndMeshFormat\n")
        f.write('$PhysicalNames\n1\n3 1 "wing"\n$EndPhysicalNames\n')
        # NOTE: no $Entities section (FieldCraft's MSH 4.1 reader rejects it);
        # $Nodes blocks list all tags first, then all coordinates.
        f.write(f"$Nodes\n1 {len(nodes)} 1 {len(nodes)}\n")
        f.write(f"3 1 0 {len(nodes)}\n")
        tags = [str(i) for i in range(1, len(nodes) + 1)]
        for k in range(0, len(tags), 20):
            f.write(" ".join(tags[k:k + 20]) + "\n")
        for (x, y, z) in nodes:
            f.write(f"{x:.6f} {y:.6f} {z:.6f}\n")
        f.write("$EndNodes\n")
        f.write(f"$Elements\n1 {len(elems)} 1 {len(elems)}\n")
        f.write(f"3 1 5 {len(elems)}\n")
        for i, e in enumerate(elems, 1):
            f.write(f"{i} " + " ".join(map(str, e)) + "\n")
        f.write("$EndElements\n")
    (HERE / "wing_panel_sets.json").write_text(json.dumps(sidecar, indent=1), encoding="utf-8")
    print(f"nodes={len(nodes)} hex8={len(elems)} stations={NS}")
    print(f"total band lift at 3.8g = {sum(bands):.0f} N (target 3.8W = {3.8*W:.0f} N; wing share expected ~84%)")
    print("wrote", out)


if __name__ == "__main__":
    main()
