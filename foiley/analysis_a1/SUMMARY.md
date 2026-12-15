# A1 — Component-Reynolds foil polars

## Strip Re coverage (baseline T1 @60 m/s, ν=1.4605e-5)

| component | strip Re range (×10⁶) |
|:--|:--|
| Main wing | 2.17 – 9.71 |
| Canard | 1.41 (constant chord) |
| Winglets (4) | 0.62 – 2.11 |

Embedded auto-polars already span Re 0.37–16.9×10⁶ across foil variants
(alpha −15…22°, 75 points each); T1 strips report **0 out-of-polar** at
α = 0/2/6/10°. Coverage is adequate — no regeneration needed for the baseline.

## Dedicated polars (this package)

| foil | Re (×10⁶) | CL@α0 | CD@α2° | CL@α2° | Cm@α0 |
|:--|:--|:--|:--|:--|:--|
| E1230 | 0.7 | 0.357 | 0.0097 | 0.574 | −0.058 |
| E1230 | 2.0 | 0.373 | 0.0074 | 0.598 | −0.061 |
| E1230 | 5.0 | 0.384 | 0.0060 | 0.609 | −0.063 |
| E1230 | 9.5 | 0.396 | 0.0055 | 0.617 | −0.066 |
| R1145MS | 0.7 | 0.493 | 0.0077 | 0.716 | −0.098 |
| R1145MS | 1.4 | 0.507 | 0.0064 | 0.728 | −0.099 |
| R1145MS | 2.8 | 0.510 | 0.0062 | 0.726 | −0.100 |

- Spanwise CD variation is real and large: E1230 profile CD at α=2° falls
  0.0097 → 0.0055 from winglet/tip Re to root Re. The auto families capture
  this; a single-Re polar would mis-state wing drag by up to ~40 %.
- Cm is Re-insensitive (−0.055…−0.066 E1230; −0.092…−0.100 R1145MS) — the
  trim/NP bias found in A2 is **not** a Reynolds effect.

## Mach 0.5 (v2 cruise target, E1230 Re 3×10⁶)

| α | CL (M0.5) | CD (M0.5) | incompressible interp. CD |
|:--|:--|:--|:--|
| −2° (cruise CL≈0.19) | 0.189 | 0.0080 | ~0.006 |
| 0° | 0.433 | 0.0068 | ~0.0062 |
| +2° | 0.701 | 0.0075 | ~0.007 |

CL rises ≈15 % (Prandtl–Glauert) and CD creeps ≈+30 % at cruise CL — the
v2 high-speed design needs a Mach-aware airfoil/geometry study, not just
more power. Files: `a1_*.json` (runner: `run_a1.py`).
