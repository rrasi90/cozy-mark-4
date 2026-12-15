#!/usr/bin/env python3
"""A4: component drag budget at two cruise points from the patched T1 polar.

Total CD(CL) from foiley/analysis_t1_vlm2.json (extra_drag already applied).
Split: induced (cdi) / wing-system profile (cdv minus patch) / fuselage+cowl
(Hoerner, same formula as the patch) / lumped gear+prop+cooling (0.0040 in the
patch), with an engineering split of the lump from component wetted areas.
"""
import json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
t1 = json.loads((HERE.parent / "analysis_t1_vlm2.json").read_text(encoding="utf-8"))
SREF = t1["ref_dims"][0]


def interp(pts, key, cl):
    pp = sorted(pts, key=lambda p: p["cl"])
    for a, b in zip(pp, pp[1:]):
        if a["cl"] <= cl <= b["cl"]:
            t = (cl - a["cl"]) / (b["cl"] - a["cl"] or 1)
            return a[key] + t * (b[key] - a[key])
    return pp[-1][key]


def cf_turb(V, L=4.686, nu=1.4605e-5):
    Re = V * L / nu
    return 0.455 / (math.log10(Re) ** 2.58)


FF_FUSE = 1 + 1.5 * (0.935 / 4.686) ** 1.5 + 50 * (0.935 / 4.686) ** 3
WET_FUSE = 11.8411
LUMP = 0.0040

for name, V, rho in [("220 mph @ 8000 ft (98.3 m/s)", 98.35, 0.9626),
                     ("70 m/s SL cruise-economy", 70.0, 1.225)]:
    q = 0.5 * rho * V * V
    W = 929.8644 * 9.81
    CL = W / (q * SREF)
    cd_tot = interp(t1["points"], "cd", CL)
    cdi = interp(t1["points"], "cdi", CL)
    d_fuse = cf_turb(V, nu=1.4605e-5 * (1.225 / rho)) * FF_FUSE * WET_FUSE / SREF
    d_patch = d_fuse + LUMP + (cf_turb(60.0) * FF_FUSE * WET_FUSE / SREF - cf_turb(V, nu=1.4605e-5 * (1.225 / rho)) * FF_FUSE * WET_FUSE / SREF)
    cd_wingsys = cd_tot - cdi - d_fuse - LUMP
    print(f"\n{name}: q={q:.0f} Pa CL={CL:.3f} CDtot={cd_tot:.4f}")
    print(f"  induced (wing system)      {cdi:.4f}")
    print(f"  wing+canard+winglet profile {cd_wingsys:.4f}")
    print(f"  fuselage+cowl (Hoerner)     {d_fuse:.4f}")
    print(f"  lumped gear+prop+cooling    {LUMP:.4f}  (split estimate below)")
    print(f"  sum check                   {cdi+cd_wingsys+d_fuse+LUMP:.4f}")

print("\nLump split estimate (wetted-area method, Cf*FF*S/Sref):")
for V in (98.35, 70.0):
    cf = cf_turb(V, L=0.4)
    gear = cf * 1.4 * 4.9 / SREF
    print(f"  V={V}: gear assy (S_wet~4.9 m2, FF~1.4) dCD~{gear:.4f}; "
          f"prop windmill ~0.0012; cooling+interference residual ~{0.0040-gear-0.0012:.4f}")
print(f"nose-gear-down share: S_wet~0.9 m2 -> dCD~{cf_turb(98.35, L=0.3)*1.6*0.9/SREF:.4f} "
      f"(retracting it gains ~{(98.35/3)*(cf_turb(98.35, L=0.3)*1.6*0.9/SREF)/0.026:.1f} m/s at same power)")

# Mach 0.5 check for A1 summary
import pathlib
mach = json.loads((HERE.parent / "analysis_a1" / "a1_e1230_re3_mach05.json").read_text(encoding="utf-8"))
for a in (-2, 0, 2):
    p = min(mach["points"], key=lambda q: abs(q["alpha"] - a))
    print(f"E1230 M0.5 Re3e6 a={a}: CL={p['cl']:.3f} CD={p['cd']:.4f}")
