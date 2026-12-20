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
| Landing gear | airfoil-section main struts, 500-5 tires on 5-in wheels with hubs, brake discs/calipers and teardrop wheelpants; mechanically retractable nose gear (standard plans: hand crank on instrument panel + ratchet; electric lift is an aftermarket option) modelled extended — strut, fork, 10x3.50-4 tire on 4-in rim and pant |
| Manual nose-gear retraction mechanism | separate solid fuse built from `cozy_design_spec.json` (`panel.nose_gear_crank`, `landing_gear.nose_retract`): hand crank arm/grip + bearing/shaft through the centre instrument panel, ratchet drum, NG-61 torque tube to the nose compartment, coupling/over-center block, nose-gear spur gear on the hinge axis with worm/pinion, and over-center down-lock link/stop. Approximate derived geometry (not plan-exact). 1.0 kg carved from the 6.0 kg nose-gear closure (5.0 kg gear + wheel remains), so gross mass and trimmed CG stay unchanged; on the ground the nose must be held up by hand — never crank with weight on the nose wheel. Electric nose lift (Wilhelmson/Orr) is aftermarket and not modelled |
| Interior / systems (display) | the same breakdown is modelled in detail in the offline HTML viewer (`cozy_mark4_view.html`): cabin floor, 4 seats + headrests, armrest consoles with side sticks/pockets, centre console levers, panel + EFIS screens, fuel selector, baggage floor, bulkheads F22/F28/seatback/IP/LG, firewall, wet strake tanks with caps/sumps/drains, engine block/mount/exhaust/baffles/accessories, batteries/fuse buses, landing brake and nose ballast |
| Interior / internal systems (point masses) | instrument panel + dual EFIS + avionics 14 kg; batteries + fuse buses 4.4 kg (left/right under front seats); nose ballast 9.6 kg; front seats 4.0 kg (FS 57 in), rear seats 3.6 kg (FS 101 in); seatback bulkhead 2.34 kg; bulkheads F22/F28 1.11/0.30 kg; firewall 3.18 kg; landing-gear bulkhead 2.21 kg; strake fuel-tank shells 5.0 kg; engine mount 5, exhaust 6, baffles 2, starter/alternators 8 kg; landing brake + actuator 2.5 kg. Carved from the former 28 kg instrument, 110 kg aft-systems and 122 kg fuselage closures (no gross-mass change); 52 US gal fuel split left/right at POH arm FS 103 in. Sources: `cozy_design_spec.json` -> `interior` (POH N83MZ, HPGL/DXF templates, newsletter estimator weights) |
| Masses | gross 929.86 kg (2050 lb), empty ≈ 476 kg; engine, 52 US gal fuel, 4 occupants, baggage plus the detailed interior/internal-systems breakdown and all solid-part masses; CoG x = 2.4996 m (FS 98.41 in), z = 1.0960 m; inertia about CoG Ixx 491.8, Iyy 877.0, Izz 1288.7, Ixz 50.9 kg·m2 (after adding the 1.0 kg manual nose-gear mechanism fuse) |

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
