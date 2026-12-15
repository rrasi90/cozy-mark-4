#!/usr/bin/env python3
"""Layered (sandwich) hex mesh of the right main-wing panel for FieldCraft S1.

Same span stations and chordwise cosine spacing as the solid pilot, but
through-thickness layers are clustered: 2 thin bands per skin (outer 4% of
thickness total per side) and 6 core bands between.  Element labels are
grouped by zone in the sidecar (skin_elements / core_elements) so the
FieldCraft script can assign skin and core sections separately.

Usage: python make_sandwich_mesh.py [--span-stations N]
Output: wing_sandwich.msh, wing_sandwich_sets.json (next to this script)
"""
import argparse, json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FT = 0.3048
TJ = [0.0, 0.02, 0.04, 0.16, 0.32, 0.5, 0.68, 0.84, 0.96, 0.98, 1.0]  # skin,core,skin bands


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
    xmax = max(x for x, _ in dat)
    i_te = next(i for i, p in enumerate(dat) if p[0] > 0.999999 * xmax)
    upper = sorted(dat[: i_te + 1]); lower = sorted(dat[i_te + 1:])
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
    mw = spec["corrected_geometry"]["main_wing"]
    stations = [(s["y_ft"], s["le_x_ft"], s["chord_ft"], s["twist_deg"]) for s in mw["sections"]]
    wing_z_ft = mw["z_ft"]

    def section_at(y_ft):
        for a, b in zip(stations, stations[1:]):
            if y_ft <= b[0]:
                t = (y_ft - a[0]) / (b[0] - a[0])
                return tuple(a[i] + t * (b[i] - a[i]) for i in (1, 2, 3))
        return stations[-1][1:]

    up, lo = surfaces(read_dat(ROOT / "airfoil" / "e1230.dat"))
    NX, NY = 28, len(TJ)
    y0_ft, y1_ft = 1.7, stations[-1][0]
    ys_ft = [y0_ft + (y1_ft - y0_ft) * i / (args.span_stations - 1) for i in range(args.span_stations)]
    xi = [0.5 - 0.5 * math.cos(math.pi * i / (NX - 1)) for i in range(NX)]

    nodes = []
    for y_ft in ys_ft:
        le_ft, chord_ft, twist_deg = section_at(y_ft)
        th = math.radians(twist_deg)
        qc_x = le_ft + 0.25 * chord_ft
        for xv in xi:
            x0 = le_ft + xv * chord_ft
            zlo, zhi = lo(xv) * chord_ft, up(xv) * chord_ft
            for tv in TJ:
                zz = zlo + tv * (zhi - zlo)
                dx, dz = x0 - qc_x, zz
                xr = qc_x + dx * math.cos(th) - dz * math.sin(th)
                zr = dx * math.sin(th) + dz * math.cos(th)
                nodes.append((xr * FT, y_ft * FT, (wing_z_ft + zr) * FT))

    def nid(si, ix, iy):
        return si * (NX * NY) + ix * NY + iy + 1

    elems, skin_elems, core_elems = [], [], []
    NS = args.span_stations
    for si in range(NS - 1):
        for ix in range(NX - 1):
            for iy in range(NY - 1):
                n = [nid(si, ix, iy), nid(si, ix, iy + 1), nid(si, ix + 1, iy + 1), nid(si, ix + 1, iy),
                     nid(si + 1, ix, iy), nid(si + 1, ix, iy + 1), nid(si + 1, ix + 1, iy + 1), nid(si + 1, ix + 1, iy)]
                elems.append(n)
                (skin_elems if iy < 2 or iy > NY - 4 else core_elems).append(len(elems))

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
        "skin_elements": skin_elems,
        "core_elements": core_elems,
        "root_nodes": [nid(0, ix, iy) for ix in range(NX) for iy in range(NY)],
        "root_top_nodes": [nid(0, ix, NY - 1) for ix in range(NX)],
        "tip_qc_nodes": [nid(NS - 1, iq, iy) for iy in range(NY)],
        "band_loads": [
            {"set": f"lift_s{si:02d}", "nodes": [nid(si, iq, iy) for iy in range(NY)],
             "force_z_N": bands[si]}
            for si in range(NS - 1) if bands[si] > 1.0],
        "total_lift_N": sum(bands),
        "station_y_m": [round(y * FT, 4) for y in ys_ft],
        "tj": TJ, "nx": NX, "ny": NY, "iq": iq,
    }

    out = HERE / "wing_sandwich.msh"
    with open(out, "w", encoding="utf-8") as f:
        f.write("$MeshFormat\n4.1 0 8\n$EndMeshFormat\n")
        f.write('$PhysicalNames\n1\n3 1 "wing"\n$EndPhysicalNames\n')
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
    (HERE / "wing_sandwich_sets.json").write_text(json.dumps(sidecar, indent=1), encoding="utf-8")
    print(f"nodes={len(nodes)} hex8={len(elems)} skin={len(skin_elems)} core={len(core_elems)}")
    print(f"total band lift at 3.8g = {sum(bands):.0f} N")
    print("wrote", out)


if __name__ == "__main__":
    main()
