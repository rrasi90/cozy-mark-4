#!/usr/bin/env python3
"""Structured hex mesh of the right canard panel (S2 pilot) for FieldCraft.

Root at the fuselage side (y=0.3505 m) to tip (1.914 m); R1145MS sections with
+1.5 deg incidence (rotation sign verified: nose-up raises the LE).
Loads in the sidecar: (A) spanload from Foiley T1 strips (wing 1) scaled to
the aircraft 3.8g case; (B) elevator increment for 15 deg TE-down
(dcl = 0.82 on full chord, thin-airfoil flap theory, tau=0.5) at Va=72 m/s.

Usage: python make_canard_mesh.py
Output: canard_panel.msh, canard_sets.json
"""
import json, math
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
    spec = json.loads((ROOT / "cozy_design_spec.json").read_text(encoding="utf-8"))
    cd = spec["corrected_geometry"]["canard"]
    up, lo = surfaces(read_dat(ROOT / "airfoil" / "r1145ms.dat"))
    NX, NY, NS = 20, 7, 13
    y0_ft, y1_ft = 1.15, cd["span_ft"] / 2.0
    ys_ft = [y0_ft + (y1_ft - y0_ft) * i / (NS - 1) for i in range(NS)]
    xi = [0.5 - 0.5 * math.cos(math.pi * i / (NX - 1)) for i in range(NX)]
    tj = [0.5 - 0.5 * math.cos(math.pi * j / (NY - 1)) for j in range(NY)]
    chord_ft, le_ft, z_ft, inc = cd["chord_ft"], cd["x_ft"], cd["z_ft"], math.radians(cd["incidence_deg"])
    qc_x = le_ft + 0.25 * chord_ft

    nodes = []
    for y_ft in ys_ft:
        for xv in xi:
            x0 = le_ft + xv * chord_ft
            zlo, zhi = lo(xv) * chord_ft, up(xv) * chord_ft
            for tv in tj:
                zz = zlo + tv * (zhi - zlo)
                dx, dz = x0 - qc_x, zz
                # nose-up rotation about span axis (LE up for +incidence)
                xr = qc_x + dx * math.cos(inc) + dz * math.sin(inc)
                zr = -dx * math.sin(inc) + dz * math.cos(inc)
                nodes.append((xr * FT, y_ft * FT, (z_ft + zr) * FT))

    def nid(si, ix, iy):
        return si * (NX * NY) + ix * NY + iy + 1

    elems = []
    for si in range(NS - 1):
        for ix in range(NX - 1):
            for iy in range(NY - 1):
                elems.append([nid(si, ix, iy), nid(si, ix, iy + 1), nid(si, ix + 1, iy + 1), nid(si, ix + 1, iy),
                              nid(si + 1, ix, iy), nid(si + 1, ix, iy + 1), nid(si + 1, ix + 1, iy + 1), nid(si + 1, ix + 1, iy)])

    t1 = json.loads((ROOT / "foiley" / "analysis_t1_vlm2.json").read_text(encoding="utf-8"))
    p2 = [q for q in t1["points"] if q["alpha"] == 2][0]
    W = 929.8644 * 9.81
    q_dyn = 0.5 * 1.225 * p2["velocity"] ** 2
    scale = (3.8 * W) / (q_dyn * p2["cl"] * t1["ref_dims"][0])
    strips = sorted([s for s in p2["strips"] if s["wing"] == 1 and s["span_pos"] > 0],
                    key=lambda s: s["span_pos"])
    bandsA = []
    for si in range(NS - 1):
        ya, yb = ys_ft[si] * FT, ys_ft[si + 1] * FT
        F = 0.0
        for i, s in enumerate(strips):
            dw = (strips[i + 1]["span_pos"] - s["span_pos"]) if i + 1 < len(strips) else 0.0
            yc = s["span_pos"] + 0.5 * dw
            if ya <= yc < yb or (si == NS - 2 and yc >= ya):
                F += s["lift_per_span"] * dw * scale
        bandsA.append(F)

    iq = min(range(NX), key=lambda i: abs(xi[i] - 0.25))
    ie = [i for i in range(NX) if xi[i] >= 0.75]
    q_va = 0.5 * 1.225 * 72.0 ** 2
    dcl_elev = 2 * math.pi * 0.5 * math.radians(15.0)  # thin-airfoil flap, tau=0.5
    bandsB = []
    for si in range(NS - 1):
        ya, yb = ys_ft[si] * FT, ys_ft[si + 1] * FT
        yc = 0.5 * (ya + yb)
        w = yb - ya
        bandsB.append(dcl_elev * q_va * (chord_ft * FT) * w if 1.38 * FT <= yc <= 6.0 * FT else 0.0)

    sidecar = {
        "element_count": len(elems),
        "root_nodes": [nid(0, ix, iy) for ix in range(NX) for iy in range(NY)],
        "root_top_nodes": [nid(0, ix, NY - 1) for ix in range(NX)],
        "tip_qc_nodes": [nid(NS - 1, iq, iy) for iy in range(NY)],
        "caseA_lift": [{"set": f"lift_s{si:02d}", "nodes": [nid(si, iq, iy) for iy in range(NY)],
                        "force_z_N": bandsA[si]} for si in range(NS - 1) if bandsA[si] > 1.0],
        "caseB_elevator": [{"set": f"elev_s{si:02d}",
                            "nodes": [nid(si, ix, iy) for ix in ie for iy in range(NY)],
                            "force_z_N": bandsB[si]}
                           for si in range(NS - 1) if bandsB[si] > 1.0],
        "totalA_N": sum(bandsA), "totalB_N": sum(bandsB),
        "dcl_elevator_15deg": dcl_elev,
    }

    out = HERE / "canard_panel.msh"
    with open(out, "w", encoding="utf-8") as f:
        f.write("$MeshFormat\n4.1 0 8\n$EndMeshFormat\n")
        f.write('$PhysicalNames\n1\n3 1 "canard"\n$EndPhysicalNames\n')
        f.write(f"$Nodes\n1 {len(nodes)} 1 {len(nodes)}\n3 1 0 {len(nodes)}\n")
        tags = [str(i) for i in range(1, len(nodes) + 1)]
        for k in range(0, len(tags), 20):
            f.write(" ".join(tags[k:k + 20]) + "\n")
        for (x, y, z) in nodes:
            f.write(f"{x:.6f} {y:.6f} {z:.6f}\n")
        f.write("$EndNodes\n")
        f.write(f"$Elements\n1 {len(elems)} 1 {len(elems)}\n3 1 5 {len(elems)}\n")
        for i, e in enumerate(elems, 1):
            f.write(f"{i} " + " ".join(map(str, e)) + "\n")
        f.write("$EndElements\n")
    (HERE / "canard_sets.json").write_text(json.dumps(sidecar, indent=1), encoding="utf-8")
    print(f"nodes={len(nodes)} hex8={len(elems)} caseA={sum(bandsA):.0f}N caseB={sum(bandsB):.0f}N dcl={dcl_elev:.2f}")


if __name__ == "__main__":
    main()
