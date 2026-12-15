# A3 — Stall sequence indicator (canard vs wing)

From baseline T1 strips (`analysis_t1_vlm2.json`, elevator neutral) plus the
A2 CG-sweep T1 runs (α ≤ 6°). Strip CL is a VLM/viscous-corrected quantity,
not a separation model — read as a sequence *indicator* only.

| α | canard max strip CL | wing max strip CL | wing root CL |
|:--|:--|:--|:--|
| 0° | 0.54 | 0.34 | 0.16 |
| 2° | 0.76 | 0.54 | 0.25 |
| 4° | 0.99 | 0.74 | 0.33 |
| 6° | 1.22 | 0.94 | 0.41 |
| 8° | **1.44 (58 strips >1.25)** | 1.13 | 0.49 |
| 10° | 1.65 | **1.32 (48 strips >1.25)** | 0.57 |
| 14° | 2.06 | 1.69 | 0.72 |

Findings:
- Canard strips cross CL=1.25 at α≈7°, the wing only at α≈10° — the model
  reproduces the canard-first sequence by ~2–3° of α (at neutral elevator;
  at trimmed/high-α flight the elevator-up deflection advances the canard
  further). This matches the flight-test behaviour (canard bobbing limits
  minimum speed; wing cannot be stalled in the approved CG range).
- Wing-root strip CL stays ≤0.72 even at α=14° (washout + strake loading
  keep the root lightly loaded) — consistent with the deep-stall protection
  design intent, within VLM limits.
- CG sweep (α≤6°) shows no sequence change across FS 97.5–102.1 (strips are
  CG-independent in a fixed-α T1; CG enters via trim α in real flight).

Caveat: strip CL >1.44 exceeds the R1145MS polar's physical range — Foiley
clamps via the 2D polar envelope; treat α≥8° rows as saturation indicators,
not quantitative post-stall aerodynamics. Runner: `stall_sequence.py`.
