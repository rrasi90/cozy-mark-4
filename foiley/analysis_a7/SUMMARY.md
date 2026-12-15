# A7 — V-n envelope & gust loads

From the patched T1 polar (Foiley ref S=10.675 m², MAC=1.558 m).
Stall boundary uses the **canard-limited** total CL from A3 (CL=0.903 at
α≈8°), not the wing CLmax (1.360) — matching flight-test behaviour.
Script: `vn_envelope.py`; data: `vn_envelope.csv`.

## Key points (gross 2050 lb, sea level)

| V (KIAS) | n_max (operational) | Δn gust (U=50 fps) | n_gust = 1+Δn |
|:--|:--|:--|:--|
| 60 | 0.62 (stall boundary) | 1.26 | 2.26 |
| 80 | 1.10 | 1.68 | 2.68 |
| 100 | 1.71 | 2.09 | 3.09 |
| 120 | 2.47 | 2.51 | 3.51 |
| 140 (Va placard) | 3.36 | 2.93 | **3.93 > 3.8 limit** |
| 160 | 3.80 (structural) | 3.35 | 4.35 |
| 195 (Vne) | 3.80 | 4.09 | 5.09 |

- Canard-limited Vs (gross, SL) = **76 kt** in the model vs flight-test
  60–64 KIAS at 1800 lb (≈65–69 kt scaled to gross) — model still optimistic
  by ~10 % on canard stall α (strip CL exceeds physical clmax before clamping).
- Wing-CLmax Vs = 62 kt (for reference only; operational limit is the canard).
- **Gust finding:** with a 50 fps sharp-edged gust and Kg alleviation only,
  the gust load factor at/above ≈135 KIAS (SL, gross) exceeds the +3.8 limit.
  This is consistent with Newsletter #86 guidance to slow to ≈120 KIAS in
  turbulence (Δn there: n≈3.5 < 3.8). At altitude the increment scales down
  roughly with ρ. Full Krüssmann/alleviation factors (lift-distribution,
  penetration) are not included — values are upper-bound estimates.
- Negative side: structural −1.52 line governs above ≈150 kt at SL gross;
  below that the (weak) negative stall boundary from the polar is used.

## For structures (load cases exported)

- Maneuver: +3.8g at Va=140 KIAS (placard) — wing case already run (S1);
  canard case S2 uses the same spanload scaling.
- Gust: cruise-speed turbulence case exceeds limit above ~135 KIAS SL —
  operational restriction, recorded here for the flight manual data package.
- Negative: −1.52g descent case (canard download, wing download) — next
  FieldCraft case after S2.
