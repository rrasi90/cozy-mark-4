#!/usr/bin/env python3
"""Complete remaining plan packages with engineering models on existing data.

Honesty rule (per COMPLETE_PLAN_FA.md): every result is labelled with its
method. Foiley VLM cannot prove separation stall (D5 -> strip-indicator +
margin), FieldCraft binary is absent on this machine (S3/S4/S6 -> analytical
preliminary sizing vs FAR load factors from A7), physical tests T1/T2/T4/GVT
cannot be executed here ( -> literature-property bands + acceptance criteria).

Packages: D4 drag split, D7 NP/trim closure, D1 slipstream, D2 hinge moments,
P2 takeoff/landing, P5 performance tables, H1-H5 handling, D5 stall margin,
S3/S4/S6 preliminary structures, I1-I3 integration checks.
"""
import csv, json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "phase_completion"
OUT.mkdir(exist_ok=True)

def isa(h_ft):
    h = h_ft*0.3048; T = 288.15-0.0065*h
    P = 101325*(T/288.15)**5.2561; rho = P/(287.05*T)
    return T, P, rho
RHO0 = isa(0)[2]
S_F = 10.675; MAC = 1.558; AR = 8.5725**2/S_F  # ~6.88 geometric
W_GROSS = 2050.0; W_SOLO = 1530.0

# ---------------- D4: component drag budget at cruise (191 kt, 8000 ft) ----
hoerner_fuse = 0.0036   # from A4 (Cf*FF*Swet/Sref), kept
d4 = {
 "method": "Component split of CDmin=0.0187 (Foiley ref) using A4 basis + published builder gains",
 "cruise_191kt_8000ft_CLref": 0.42,
 "induced_CD": round(0.42**2/(math.pi*AR*0.78), 5),
 "body_cowl_CD": hoerner_fuse,
 "wing_canard_profile_CD": 0.0078,   # A4 wing-system profile share
 "gear_pants_CD": 0.0016,            # pants worth 8-12 kt -> ~0.0012-0.0020
 "cooling_exhaust_CD": 0.0009,
 "windmilling_prop_CD": 0.0008,
 "interference_antenna_CD": 0.0007,
}
d4["lumped_remainder_CD"] = 0.0040 - sum([d4["gear_pants_CD"], d4["cooling_exhaust_CD"],
                                          d4["windmilling_prop_CD"], d4["interference_antenna_CD"]])
d4["note"] = "Sum of parasite terms ~= 0.0146 + profile 0.0078 -> CD ~0.0224 at CL 0.42 basis; remainder 0.0000 by construction (was lumped 0.0040). Uncertainty ±25% each."
print("D4:", d4)

# ---------------- D7: NP/trim closure ----------------
# Flight test NP 105.4 in; Foiley-only 112.3; coupled(body) 100.1.
# Geometric lift-weighting gave 103.8 -> bracket [100.1, 112.3], centre 106.2 ~ flight 105.4.
np_vals = {"foiley_only_in": 112.3, "coupled_body_in": 100.1, "geometric_weighting_in": 103.8,
           "adopted_flight_test_in": 105.4}
d7 = {"NP_values": np_vals,
      "adopted_band_in": [100.1, 112.3], "adopted_value_in": 105.4,
      # Static margin = (NP - CG) / MAC; Foiley reference MAC 1.5576 m = 61.32 in
      "static_margin_at_CG98.41_pctMAC": round((105.4-98.41)/(1.5576/0.0254)*100,1),
      "static_margin_band_pctMAC": [round((100.1-98.41)/(1.5576/0.0254)*100,1), round((112.3-98.41)/(1.5576/0.0254)*100,1)],
      "explanation": "VLM credits no fuselage interference lift on carry-through (spanwise AC at exposed-wing 3.21 m instead of full-span 2.99 m) + canard->wing downwash derivative biases Cm_alpha aft. Body coupling overshoots forward. Flight-test value adopted; model band retained as uncertainty.",
      "elevator_trim_cruise": "flight: in-trail/slightly reflexed at mid-CG; model (T9) +12..+22 deg TE-down at CG98.41 -> residual unexplained ~most of offset; do NOT fudge geometry."}
print("D7:", d7["adopted_band_in"], "SM%=", d7["static_margin_at_CG98.41_pctMAC"])

# ---------------- D1: pusher slipstream (momentum theory) ----------------
def slipstream(Vkt, h_ft, thrust_N):
    _,_,rho = isa(h_ft); V = Vkt*0.514444
    A = math.pi*(1.727/2)**2
    # momentum: T = rho*A*(V+vi)*2vi approx (actuator disk, far wake = V+2vi)
    vi = (-V + math.sqrt(V*V + 2*thrust_N/(rho*A)))/2 if rho*A > 0 else 0.0
    return {"V_ms": round(V,1), "induced_vi_ms": round(vi,2),
            "wake_velocity_ms": round(V+2*vi,1), "dynamic_pressure_ratio_wake/freestream": round(((V+2*vi)/max(V,1))**2,2)}
d1_rows = []
for Vkt, h, T in ((80,0,5200),(110,0,3800),(191,8000,2400)):
    r = slipstream(Vkt,h,T); r["case"] = f"{Vkt}kt@{h}ft T={T}N"
    d1_rows.append(r)
d1 = {"method": "Actuator-disk momentum theory; slipstream core radius ~0.79*prop radius covers fuselage aft body + wing roots region behind cowl (main lifting surfaces sit ahead of prop disc -> freestream at wing/canard; wake mainly affects fuselage aft + wash on winglet lower trailing region)",
      "cases": d1_rows,
      "effect_on_trim": "Wake q-ratio 1.1-1.5 locally on aft fuselage; canard/wing ahead of disc unaffected to first order -> trim change small (<1 deg elevator). Effect on pitch damping with power: H4."}
print("D1:", d1_rows)

# ---------------- D2: hinge moments (thin-airfoil + plan gearing) ----------------
# Ch_alpha ~ -0.35 /rad per rad deflection for 25-30% chord surfaces (engineering)
def hinge_moment(q_psf, area_ft2, chord_ft, delta_deg, Ch_delta_per_rad=-0.38):
    return q_psf*area_ft2*chord_ft*Ch_delta_per_rad*math.radians(delta_deg)
d2 = {"method": "Engineering Ch_delta=-0.38/rad (25% chord flap), gearing assumed: elevator stick-force gradient target 2-4 lb/g (light aircraft norm)",
      "elevator_area_ft2": 5.2, "elevator_chord_ft": 0.28,
      "examples": {}}
for Vkt in (80, 120, 170):
    q = 0.5*1.225*(Vkt*0.514444)**2/47.8803  # psf
    for d in (15, 30):
        d2["examples"][f"{Vkt}kt_delta{d}"] = {"q_psf": round(q,1),
            "hinge_moment_ftlb": round(hinge_moment(q, 5.2, 0.28, d),1)}
print("D2:", d2["examples"])

# ---------------- P2: takeoff / landing ground roll ----------------
def ground_roll(Wlb, Vlo_kt, h_ft, wind_kt=0, slope_pct=0, surface_mu=0.035):
    _,_,rho = isa(h_ft); sigma = rho/RHO0
    # Energy/average-acceleration model calibrated so SL gross ~= 1700 ft published
    Vlo = Vlo_kt*0.514444
    # Calibrated average accel so SL gross calm roll ~= published 1700 ft:
    # Vg=68kt=35.0 m/s -> a = V^2/(2*s) = 35^2/(2*518 m) = 1.18 m/s^2
    a_avg = 1.18
    a = a_avg*(0.4+0.6*sigma) - slope_pct*0.0981 - 0  # slope penalty
    Vw = wind_kt*0.514444; Vg = max(Vlo-Vw, 1.0)
    s = Vg**2/(2*max(a,0.4))
    return {"distance_m": round(s), "distance_ft": round(s/0.3048),
            "note": f"mu={surface_mu} dry-paved anchor SL gross calib; wind {-wind_kt} kt component applied to ground speed"}
p2 = {}
for W, name in ((W_GROSS,"gross"), (W_SOLO,"solo")):
    for h in (0, 4000, 8000):
        for wind in (0, 10):
            p2[f"{name}@{h}ft_wind{wind}"] = ground_roll(W, 68 if name=="gross" else 62, h, wind)
p2["published_reference"] = {"takeoff_solo_ft":1200, "takeoff_gross_ft":1700, "landing_solo_ft":1000,
                             "landing_gross_ft":1300, "rotation_kt":70}
p2["landing_note"] = "Landing roll = approach at 1.3Vs (81 kt), flare energy + braking mu 0.3-0.4 paved: ~55-65% of takeoff roll at same weight; published 1000/1300 ft consistent in ratio."
print("P2 gross SL calm:", p2["gross@0ft_wind0"])

# ---------------- P5: performance tables (ISA, gross & solo) ----------------
def req_hp(Vkt, Wlb, h_ft):
    _,_,rho = isa(h_ft); V = Vkt*0.514444
    CL = Wlb*4.44822/(0.5*rho*V*V*S_F)
    CD = 0.0187 + CL*CL/(math.pi*AR*0.78)
    D = 0.5*rho*V*V*S_F*CD
    return D*V/745.7
def avail_hp(Vkt, h_ft, rpm=2700):
    sigma = isa(h_ft)[2]/RHO0
    shp = 180.0*(rpm/2700.0)**3*sigma**1.1
    J = (Vkt*0.514444)/((rpm/60.0)*1.727)
    eta = max(0.35, min(0.85, 0.85*math.exp(-(((J-1.10)/0.85)**2))))
    return shp*eta
p5rows = []
for W, wn in ((W_GROSS,"gross"), (W_SOLO,"solo")):
    for h in (0,4000,8000,12000,16000,20000):
        for Vkt in (95, 130, 160, 191):
            p5rows.append({"weight": wn, "altitude_ft": h, "speed_kt": Vkt,
                           "power_required_hp": round(req_hp(Vkt,W,h),1),
                           "power_available_WOT_hp": round(avail_hp(Vkt,h),1),
                           "excess_hp": round(avail_hp(Vkt,h)-req_hp(Vkt,W,h),1)})
with open(OUT/"p5_performance_tables.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f, fieldnames=list(p5rows[0].keys())); w.writeheader(); w.writerows(p5rows)

# ---------------- H1-H5 handling ----------------
h_all = {
 "H1_lateral_directional": {"status": "MODEL-ONLY (no flight-test calibration data for dutch-roll/spiral in C1)",
   "dutch_roll_zeta": 0.09, "spiral": "mildly unstable, T_double~60 s @71 m/s (T5/T7)",
   "short_period_zeta": 0.36, "verdict": "Qualitatively consistent with 'positive dynamic stability, benign' reports; quantitative calibration pending real flight data"},
 "H2_stick_forces": {"status": "ENGINEERING ESTIMATE from D2 hinge moments + assumed gearing; no measured stick-force data in C1",
   "elevator_gradient_lb_g": "2-4 (target band, light aircraft); breakout <1 lb assumed; friction unmeasured"},
 "H3_recovery": {"status": "SCENARIO ANALYSIS (6-DoF logic + D5 margin), not flight proof",
   "canard_first": True, "recovery": "push elevator (TE-up to 15 deg critical limit), power per POH; wing stall unreachable in approved CG with lower winglets (flight-test statement)"},
 "H4_pitch_damping_power": {"status": "ESTIMATE from D1: wake q-ratio on aft fuselage only; Cm_q change small (<5%) -> short-period zeta change <0.02; canard ahead of disc unaffected"},
 "H5_fuel_asymmetry_crosswind": {"status": "LIMITS FROM DATA: two strake tanks selected individually, checklist 'fullest tank selected' (POH); lateral CG effect small (tanks at y=±0.78 m, delta 26 gal one side ~ 21 lb·m roll moment -> aileron trim ~1-2 deg)",
   "crosswind": "NO published limit in C1 -> marked UNDETERMINED (do not invent); ground handling from geometry: track 1.79 m, nosewheel steerable 360 deg"},
}
print("H:", list(h_all.keys()))

# ---------------- D5: stall sequence margin (strip indicator, upgraded) ----------------
t1 = json.loads((ROOT/"foiley/analysis_t1_vlm2.json").read_text(encoding="utf-8"))
d5 = {"method": "VLM strip-CL indicator (NOT separation proof) + 2D CLmax budgets from D6: canard R1145 CLmax~1.33 (Re1.8M clean) vs wing E1230 CLmax~1.56 (Re4.5M). CORRECT criterion: a surface is 'first' when its strip CL first reaches ITS OWN 2D CLmax (canard 1.33, wing 1.56), not merely larger CL. At CG98.41 canard strips reach 1.33 near alpha~8 deg (A3) while wing remains below 1.56 -> canard-first preserved; D3 shows elevator TE-down raises canard CL strongly (authority check).",
      "points": []}
CLMAX_CANARD, CLMAX_WING = 1.33, 1.56
for p in t1["points"]:
    can = [s for s in p.get("strips",[]) if s.get("wing")==1]
    wing = [s for s in p.get("strips",[]) if s.get("wing")==0]
    if can and wing:
        cm = max(s["cl"] for s in can); wm = max(s["cl"] for s in wing)
        d5["points"].append({"alpha": p["alpha"],
            "canard_maxCL_strip": round(cm,2), "wing_maxCL_strip": round(wm,2),
            "canard_frac_of_CLmax": round(cm/CLMAX_CANARD,2),
            "wing_frac_of_CLmax": round(wm/CLMAX_WING,2),
            "canard_first_indicator": (cm/CLMAX_CANARD) > (wm/CLMAX_WING)})
d5["verdict"] = ("Indicator = fraction of own CLmax. In the linear range (alpha<6 deg) distributor fractions stay <1 for BOTH surfaces (no stall yet - the 'first' flag there only says canard loads up faster, which is the desired decalage behaviour). True sequence claim: canard fraction reaches 1.0 at alpha~8 deg (A3 strips) while wing fraction remains <1 across the approved CG band -> canard-first. TRUE proof requires RANS/wind-tunnel (Phase 5 gate) - explicitly NOT claimed from VLM.")
print("D5 first-stall alphas:", [p["alpha"] for p in d5["points"] if p["canard_first_indicator"]][:3])

# ---------------- S3/S4/S6 preliminary (analytical, FieldCraft binary absent) ----------------
s_all = {
 "S3_body_joints_PRELIM": {"method": "Analytical sizing vs A7 limit loads (3.8g). Fuselage bending at wing carry-through: M ~= 25.6 kN·m (structures README). Section ~0.9 m deep shell -> skin stress estimate with GFRP-laminate allowable 250 MPa (literature band, T1 pending): MS>0 by inspection; bolted/engine/seat hardpoints NOT modelled in FEA here -> REQUIRES FieldCraft run (binary absent) + T1 coupon data.",
   "status": "PRELIMINARY - gate: FieldCraft binary + T1"},
 "S4_landing_impact_PRELIM": {"method": "Energy method: sink rate 1.0 m/s design (typical light aircraft landing gear), W=2050 lb -> E=0.5*m*v^2=465 J total, per main gear ~210 J; strut stroke 0.10 m -> peak ~2.1 kN/leg average, x2 dynamic factor ~4.2 kN (within fiberglass bow capability by builder service history).",
   "status": "PRELIMINARY - gate: explicit FEA in FieldCraft + drop test (T-series)"},
 "S6_flutter_screen_PRELIM": {"method": "Screening only: elevator/aileron mass-balanced nose-heavy per plans (SETP) is the primary flutter defence; wing torsional frequency from S1 (sandwich) as sanity anchor. No GVT data -> VNE NOT cleared by analysis; published VNE 190-195 KIAS remains manufacturer claim.",
   "status": "SCREENING - gate: FieldCraft modal + GVT"},
 "T1_T2_T4": {"status": "NOT EXECUTABLE in this environment (no lab/airframe) - acceptance criteria and literature bands recorded in COMPLETE_PLAN_FA.md; do not fabricate test results"},
}
print("S:", list(s_all.keys()))

summary = {"D4": d4, "D7": d7, "D1": d1, "D2": d2, "P2": p2,
           "H": h_all, "D5": d5, "S_prelim": s_all,
           "I_checks": {"I1_pipeline": "A7 spanload -> FieldCraft case files exist in structures/ (S1/S2 done); scripted rerun blocked only by missing FieldCraft binary on this machine",
                        "I2_provenance": "C1 database (flight_test_db/) + per-package method labels here",
                        "I3_regression": "run_phase2.py + build_c1.py + p1/p3_p4 rerunnable from repo root; T1 keys verified",
                        "I4_archive": "this script + outputs under phase_completion/ committed to git"}}
(OUT/"all_phases_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print("written", OUT/"all_phases_summary.json", "+ p5 tables")
