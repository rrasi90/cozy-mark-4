# A4 — Component drag budget

From the patched T1 polar (`analysis_t1_vlm2.json`); totals pinned by the
calibrated `extra_drag` (fuselage Hoerner + lump 0.0040). Runner:
`drag_budget.py`.

## 220 mph @ 8000 ft (gross, CL=0.184, CDtot=0.0196)

| component | ΔCD | share |
|:--|:--|:--|
| Induced (wing system) | 0.0026 | 13 % |
| Wing+canard+winglet profile | 0.0086 | 44 % |
| Fuselage+cowl skin+form (Hoerner) | 0.0044 | 22 % |
| Gear+pants+struts (est.) | ~0.0024 | 12 % |
| Prop windmilling (est.) | ~0.0012 | 6 % |
| Cooling+interference (residual) | ~0.0004 | 2 % |

## 70 m/s SL economy (gross, CL=0.285, CDtot=0.0210)

| component | ΔCD | share |
|:--|:--|:--|
| Induced | 0.0044 | 21 % |
| Wing-system profile | 0.0081 | 39 % |
| Fuselage+cowl | 0.0045 | 21 % |
| Gear assembly (est.) | ~0.0026 | 12 % |
| Prop windmilling (est.) | ~0.0012 | 6 % |
| Cooling+interference (residual) | ~0.0002 | 1 % |

## Findings for v2 levers

- Profile drag of the lifting system and fuselage skin/form dominate; the
  gear assembly is ~12 % of cruise drag — retracting the **nose gear alone**
  is worth only ΔCD≈0.0005 (~0.7 m/s at cruise power); retracting **mains**
  is the real prize (~0.0024 + interference).
- The 0.0040 lump splits consistently as gear ≈0.0024–0.0026 + prop ≈0.0012
  + residual ≈0.0002–0.0004 — no hidden large term remains.
- At the v2 target (600 km/h), profile CD must fall ~35 % overall (see
  `versions/README.md` feasibility) — gear retraction alone cannot do it;
  laminar sections and fuselage cleanup must contribute the rest.
