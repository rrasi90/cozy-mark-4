# Cozy Mark IV — model results vs published flight data

Model: Foiley VLM2 (viscous, embedded 2D polars), gross 2050 lb, CG FS 98.41 in,
sea level ISA unless noted. Published data: Co-Z specs (cozyaircraft.com),
Sport Aviation / CAFÉ Foundation flight evaluations, PFA flight test of
G-BYLZ (Newsletter #84), factory stall programme (Newsletter #86), builder
flight reports (cozybuilders.org), pilotfriend/findmywings compilations.

| Parameter | Published (internet) | This model | Verdict |
|---|---|---|---|
| Stall / min speed | Vsl 60 kt; canard bobbing 60–64 KIAS full aft stick (UK test, 1800 lb); 65–67 mph ind. @ ~1530 lb (builder test) | Vs 62 kt @2050 lb from CLmax; mechanism = wing CLmax (VLM cannot reproduce canard-first stall) | **Consistent** — numbers agree; real limit is canard stall, model limit is wing CLmax, coincidence at gross weight |
| Approach speed | 80–85 KIAS, touchdown ~65 kt | 1.3·Vs = 81 kt | **Consistent** |
| Best glide | angle 3.7° → L/D 15.5 (Sport Aviation eval); " ≈12:1" in some secondary sources; best-glide speed ~90 KIAS (aggregators) | trimmed L/D 18.6 @ 136 kt (T9); untrimmed 25.6 @ 111 kt | **Optimistic** — ratio +20 % vs 15.5, speed far too high; T9 could not trim below 55 m/s (2D envelope) and elevator trim drag is over-read |
| Cruise 75 % | 220 mph (191 kt) TAS @ 8000 ft, ~11 gph | 190 kt needs ~127 hp shaft (+15 % drag) ≈ 70 % power, ~9.5 gph modelled | **Consistent** |
| Cruise 40 % | 185 mph @ 12000 ft, 5.8 gph @ 170 mph economy (builder report) | 144 kt needs 62 hp, model FF 4.6 gph | Model optimistic ~20 % on fuel flow at economy power |
| Max speed / Vne | max 195 kt, Vne 190–195 KIAS | raw Vmax 229 kt; 218 kt with +15 % drag | **Optimistic ~12 %** — fuselage/gear/cooling drag absent |
| Climb | 2000 fpm solo / 1200 fpm gross; Vy ≈ 95 KIAS (aggregator) | 1854 fpm gross @ 85 kt; 3439 fpm solo @ 66 kt (η=0.80 assumed) | **Optimistic** — fixed-pitch prop efficiency at climb speeds is well below 0.80; gross figure +55 % |
| Range | 1000 mi @75 %, 1300 mi @40–50 % (52 gal) | 1200 mi @190 kt modelled; 1856 mi @144 kt modelled (no reserve) | 75 % point consistent; economy range optimistic |
| Takeoff / landing distance | T/O 1200 solo / 1700 gross ft; landing 1000/1300 ft; rotation ~70 kt (builder) | not computable in Foiley (no thrust/ground model); 1.1·Vs = 68 kt rotation | Speeds consistent; distances unverifiable by this tool |
| Neutral point / static margin | NP at FS 105.4 in → SM 11.4 % at CG 98.41 (flight-test programme; Foiley ref MAC 61.3 in) | NP at 2.852 m (112.3 in) → SM 22.6 % | **Model too stable** by ~11 % MAC — main longitudinal mismatch |
| Elevator in cruise | in trail / slightly reflexed optimum at mid-CG (Newsletter #80, revised template F) | +12…+22° TE-down at CG 98.41 (T9/T7) | **Mismatch partly explained** by forward CG; remainder unexplained — model canard lift share appears low |
| Stability modes | "positive dynamic stability", benign (Sport Aviation) | short period ζ≈0.36, dutch roll ζ≈0.09 stable, spiral mildly unstable (T_double ≈ 60 s @ 71 m/s) | Qualitatively consistent; spiral instability is mild and typical |
| Stall behaviour | canard stalls first, nose bob/drop, wing never stalls ≤102.1 in CG (with lower winglets) | VLM2 cannot model canard stall sequencing | Not verifiable in Foiley VLM; geometry (lower winglets) is in the model |

## Corrections applied after this comparison

Root causes found and fixed in the model (geometry unchanged — DXF-faithful):

1. **Missing body/gear/prop drag** (was the main optimism driver): the
   embedded polars now carry Foiley `extra_drag` entries — fuselage+cowl
   Hoerner skin+form drag (Cf·FF·S_wet, FF=1.53, S_wet=11.84 m²) plus a
   lumped ΔCD=0.0040 for gear, windmilling prop, cooling and interference.
   CDmin rose 0.0104 → 0.0187 (Foiley ref). `fuse_drag` was *not* used: it
   ingests the propeller fuse and its fineness factor explodes.
2. **Low-speed polar coverage**: 2D polars regenerated with 4 Reynolds
   families per foil. T9 still cannot trim below 55 m/s — at those speeds
   the canard strips exceed the 2D polar CL envelope (the real canard is
   at its stall there), a VLM strip-method limit, not a missing-Re issue.

Recomputed with the drag fix (gross, SL): Vmax 183 kt (η=0.80) / 189 kt
(η=0.85); best ROC 1600 fpm @ 76 kt (η=0.72); economy 74 m/s needs
89 hp / 6.7 gph → 1122 nm on 52 gal (published: 1300 mi = 1130 nm ✓);
untrimmed best glide L/D 17.8 @ 94 kt (published ~90 kt ✓ speed, ratio
still optimistic); trimmed glide 12.8 @ 117 kt — the remaining glide
error is elevator-deflection drag, see (3).

3. **Neutral point / elevator trim (diagnosed, not geometry-fudged)**:
   variants tested — wing-from-fuselage-side (NP 115 in, worse),
   side-start + slender fuselage coupled (NP 113.9 in), canard incidence
   +3° (trim elevator 16.4°→10.4° @70 m/s, NP unchanged). None reaches the
   flight-test NP of 105.4 in. Strip decomposition shows the model's
   wing lift-slope AC sits at the *exposed*-wing quarter-chord (3.21 m)
   because VLM credits no fuselage interference lift on the carry-through;
   geometric lift-weighting (full-span AC 2.99 m, canard share 16 %) gives
   NP ≈ 103.8 in, bracketing the flight-test value. The VLM downwash
   derivative (canard→wing) also biases Cmα aft. The same excluded
   nose-upwash/interference explains most of the trim-elevator offset;
   canard incidence 1.5° is source geometry and was left unchanged.

## Bottom line

The model is **aerodynamically consistent with published Cozy Mark IV data
in cruise speed/power, stall and approach speeds, and qualitative handling**
(canard-first stall behaviour is by design and outside VLM scope). It is
**systematically optimistic** wherever parasite drag of the fuselage, gear,
cooling and prop-off losses matter: top speed, climb, economy fuel flow and
glide ratio run 15–50 % better than flight data. Two genuine longitudinal
mismatches remain: the model is too stable (NP ~7 in too far aft) and needs
more elevator-down trim than the flight-test optimum. Treat Foiley numbers
as a clean-airframe lower bound on drag, not as a flight manual.
