# COZY Mark IV in Foiley — fully volumetric

A complete, solid-modelled Foiley project of the COZY Mark IV four-place
composite canard pusher (Lycoming O-360), built from the DXF-digitised design
work in this repository (`cozy_design_spec.json`, `body_loft.json`,
`canopy_loft.json`, `airfoil/*.dat`) and cross-checked against
cozyaircraft.com / cozybuilders.org builder data.

## Open it

```
foiley studio cozy_mark4.foiley        # or double-click cozy_mark4.foiley
```

## Solid parts (every part is a closed volume)

| part | model |
|---|---|
| Main wing | thick Eppler 1230 wing, 3-section blended planform (carry-through, delta strake, swept outer panel), incidence +0.5° root → −2.5° tip washout, span 8.573 m |
| Ailerons | hinged E1230 (0.80c) y = 1.74…3.33 m — Frieze ailerons on the real aircraft |
| Canard | thick Roncz R1145MS, +1.5° incidence, span 3.829 m |
| Elevator | hinged R1145MS (0.75c) y = 0.42…1.83 m; plans travel +30°/−15° |
| Winglets | upper pair (DXF front view: 4.03 ft above wing centroid) + mandatory lower pair (0.50 ft below), Eppler 1230, 4.27° inward cant, 1.5° toe-in; rudders hinged 0.70c, deflect outboard only on the real aircraft |
| Fuselage | triangulated superellipse loft resampled from the 38-station plan body loft with the bubble-canopy top merged in (one body), continued aft through the engine-cowl stations into the pusher spinner cone (tip at station 15.42 ft) |
| Propeller | triangulated 3-blade Catto-type 68 in pusher prop (74 in shop pitch twist), blades clear of the spinner |
| Landing gear | airfoil-section main struts, 500-5 tires on 5-in wheels with hubs, brake discs/calipers and teardrop wheelpants; retractable nose gear modelled extended — strut, fork, 10x3.50-4 tire on 4-in rim and pant |
| Masses | gross 929.86 kg (2050 lb), empty ≈ 476 kg; engine, 52 US gal fuel, 4 occupants, instruments/baggage point masses plus all solid-part masses; CoG x = 2.4996 m (FS 98.41 in), z = 1.1005 m |

Foiley's projected wing area (10.675 m²) includes the carry-through inside
the fuselage; exposed area is 8.23 m² (88.6 ft²) vs published 88.3 ft².
Overall size from the thick STL: length 5.13 m (16.8 ft), span 8.70 m,
height 2.42 m (7.93 ft) — published: 16.9 ft / 28.1 ft / 7.9 ft.

## Embedded results

* `T1-VLM2-60.0m/s` — viscous alpha polar (−4°…14°, 5276 unknowns) with
  auto-generated 2D polars for all seven foils. CLα ≈ 0.079/deg,
  CL(α=0°) = 0.279, Cm(α=0°) = −0.097 (Foiley reference S = 10.675 m²,
  MAC = 1.558 m). Agrees with the independent pre-Foiley VLM baseline
  computed during development within ~10 % after reference conversion.
* `T9-VLM2` — elevator-trimmed glide at gross weight, elevator travel
  −15°…+30°: trimmed at 55–95 m/s, elevator +22.5°…+11.7°, best L/D 18.6
  at 70 m/s (CL 0.284, CD 0.0153).

Both polars were computed with `include_fuse = false`: with the
slender-body fuselage coupled, body-interference velocity at the wing
carry-through panels inside the body roughly doubles the lift slope,
contradicting the VSPAERO baseline. The solid fuselage/gear/prop bodies are
still there for display, mass and STL/AVL export; toggle "include fuselage"
in the polar settings to compare.

The polar defs carry `extra_drag` for the bodies' drag (fuselage+cowl
Hoerner skin+form, plus a lumped gear/prop/cooling ΔCD=0.0040), calibrated
so CDmin ≈ 0.019 (Foiley ref) matches flight-test-derived values; see
COMPARISON_vs_flight_data.md for the full model-vs-flight-data audit,
including the diagnosed VLM neutral-point/elevator-trim bias
(model NP ≈112 in vs flight-test 105.4 in).

## Rebuild / export

```
python build_cozy_mk4.py                       # rewrites cozy_mark4.foiley, CG-iterated
foiley plane export cozy_mark4.foiley --avl cozy_mark4.avl --mass cozy_mark4.mass --stl cozy_mark4.stl --xml cozy_mark4.xml
```

`build_cozy_mk4.py` reads the source data from the repository root
(override with `--src`); the Foiley binary is found via `--foiley`,
`$FOILEY_EXE`, or `foiley` on PATH. The `.dat` files next to
`cozy_mark4.avl` are the airfoil files the AVL export references;
`airfoil/` holds the original Lednicer sources.
