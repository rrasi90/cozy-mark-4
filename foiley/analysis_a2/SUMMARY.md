# A2 — Neutral point & trim elevator bias quantification

Question: why does the Foiley model give NP ≈ FS112.3 in and cruise elevator
+12…+22° (TE down), while flight-test data give NP = FS105.4 in and an optimum
of elevator ≈ trail at mid CG? Runs: `run_a2.py` (15 Foiley analyses),
`analyze_a2.py` (this summary's numbers).

## Method invariance (CG sweep, uncoupled VLM2 viscous)

| CG (FS in) | CLα (/deg) | Cmα (/deg) | NP from slope (in) | Elevator @55/70/85 m/s (deg, TE down +) |
|:--|:--|:--|:--|:--|
| 97.5 | 0.0784 | −0.01886 | 112.2 | 23.5 / 17.1 / 13.6 |
| 98.41 | 0.0784 | −0.01770 | 112.2 | 22.5 / 16.4 / 13.1 |
| 99.8 | 0.0784 | −0.01593 | 112.3 | 21.0 / 15.4 / 12.4 |
| 101.0 | 0.0784 | −0.01440 | 112.3 | 19.6 / 14.5 / 11.8 |
| 102.1 | 0.0784 | −0.01299 | 112.3 | 18.4 / 13.7 / 11.2 |

- NP from the Cmα/CLα slope is **CG-invariant at 112.2–112.3 in** — the method
  is self-consistent; the offset from flight test is a modelling bias, not noise.
- Elevator-vs-CG slope at 70 m/s: **−0.74 °/in**; extrapolated zero-elevator CG
  would be at FS ≈120.7 in — far outside the approved range, i.e. in the model
  the elevator is always TE-down in cruise. With Cmδe,eff ≈0.36/rad implied by
  the slope, the missing nose-up moment at mid CG is **ΔCm ≈ +0.09…0.10**.

## Sensitivity: canard incidence (ry, CG FS98.41)

| incidence | NP (in) | Elevator @70 m/s |
|:--|:--|:--|
| +1.5° (baseline) | 112.3 | +16.4° |
| +3.0° | 112.3 | +13.5° |
| +4.5° | 112.3 | +10.4° |

Incidence does not move NP (slopes unchanged) and buys only ≈2° elevator per
degree — reaching ≈0° elevator would need ry ≈ +8°, which would put the
canard near stall in cruise. **Incidence alone cannot explain the trim offset**;
the baseline +1.5° (source geometry) is retained.

## Fuselage-coupled bound

With the slender-body fuselage coupled (inviscid), NP = **100.1 in**
(CLα doubles to 0.152/deg — the known interference-velocity artefact at
carry-through panels inside the body). The flight-test value **105.4 in lies
between the uncoupled (112.3 in) and coupled (100.1 in) estimates**.

## Adopted values for design work

- **Neutral point: FS 105.4 in (2.677 m)** — flight-test value is authoritative;
  model bracket for sensitivity studies: **100–112 in**.
- Static margin at FS98.41: flight-test basis 11.4 % MAC on the Foiley reference
  MAC (61.3 in); model uncoupled reads 22.6 % on the same MAC — the model is
  ~11 % MAC more stable. Do not use for stability decisions without the bracket.
- Trim: expect the real elevator ≈10–15° less TE-down than the uncoupled model
  (ΔCm ≈ +0.09 missing nose-up moment, attributed to excluded fuselage
  interference lift on the carry-through — geometric lift-weighting independently
  gives NP ≈103.8 in — plus canard nose-upwash; VLM downwash derivative also
  biases Cmα aft). Geometry was **not** adjusted to force agreement.

## Files

- `run_a2.py` — reproducible runner (CG sweep, incidence variants, coupled case)
- `analyze_a2.py` — slopes, NP table, trim slopes
- `a2_*.json` — raw Foiley outputs per run
