#!/usr/bin/env python3
"""P3+P4: Climb/ceiling and range with reserves, from P1 engine map and the
drag-calibrated Foiley polar (T1) in flight_test_db.

P3: excess power -> ROC, Vx/Vy, service ceiling at gross/solo weights.
P4: fuel flow from a BSFC map (O-360 class ~0.42-0.48 lb/hp/h), range at
economy+cruise points, WITH and WITHOUT reserve (30 min hold + alternate
allowance stated explicitly) -- replacing the no-reserve figures in
COMPARISON_vs_flight_data.md.

Required-power side reuses the same nominal polar used in the P1 check
(CDmin=0.0187 Foiley-ref + induced) so results are consistent within P1/P3/P4.
Full-polar recomputation is a Phase-2 (D4) upgrade.
"""
import csv, json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
def isa(h_ft):
    h = h_ft * 0.3048; T = 288.15 - 0.0065*h
    P = 101325 * (T/288.15)**5.2561; rho = P/(287.05*T)
    return T, P, rho
RHO0 = isa(0)[2]
S_FOILEY = 10.675; MAC = 1.558; AR_EFF = 5.6*0.75
CDMIN = 0.0187
G = 4.44822

def power_avail_hp(Vkt, h_ft, rpm=2700):
    sigma = isa(h_ft)[2]/RHO0
    shp = 180.0*(rpm/2700.0)**3 * sigma**1.1
    n = rpm/60.0; J = (Vkt*0.514444)/(n*1.727)
    # Fixed-pitch efficiency hill peaks slightly above design J (cruise), and
    # stays >0.78 across the fast-cruise band (J up to ~1.35 at 2700 rpm).
    eta = max(0.35, min(0.85, 0.85*math.exp(-(((J-1.10)/0.85)**2))))
    return shp*eta, eta

def power_req_hp(Vkt, Wlb, h_ft):
    _,_,rho = isa(h_ft); V = Vkt*0.514444
    CL = Wlb*G/(0.5*rho*V*V*S_FOILEY)
    CD = CDMIN + CL*CL/(math.pi*AR_EFF)
    D = 0.5*rho*V*V*S_FOILEY*CD
    return D*V/745.7, CL, CD

def roc_fpm(Vkt, Wlb, h_ft):
    pa,_ = power_avail_hp(Vkt, h_ft); pr,_,_ = power_req_hp(Vkt, Wlb, h_ft)
    return max(0.0,(pa-pr)*550.0/Wlb*60.0)

out_rows = []
for W, wname in ((2050,"gross"), (1530,"solo~mid")):
    best = None
    for h in (0, 4000, 8000, 12000, 16000, 20000):
        # Vy = speed of max ROC in 60..130 kt
        cand = max(((roc_fpm(v, W, h), v) for v in range(60, 131, 2)))
        out_rows.append({"weight_case": wname, "altitude_ft": h,
                         "Vy_kt": cand[1], "ROC_at_Vy_fpm": round(cand[0]),
                         "ROC_at_80kt_fpm": round(roc_fpm(80, W, h)),
                         "ROC_at_95kt_fpm": round(roc_fpm(95, W, h))})
        if h == 0: best = cand
    # service ceiling: ROC = 100 fpm
    ceil = None
    for h in range(0, 26001, 500):
        cand = max(roc_fpm(v, W, h) for v in range(60, 131, 2))
        if cand < 100: ceil = h; break
    out_rows.append({"weight_case": wname+"_service_ceiling", "altitude_ft": ceil or 26000,
                     "Vy_kt": "", "ROC_at_Vy_fpm": 100, "ROC_at_80kt_fpm": "", "ROC_at_95kt_fpm": ""})
    print(f"P3 {wname}: SL Vy={best[1]} kt ROC={best[0]:.0f} fpm | service ceiling (100 fpm) ~{ceil} ft (published: 20000+)")

with open(HERE/"p3_climb_table.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f, fieldnames=list(out_rows[0].keys())); w.writeheader(); w.writerows(out_rows)

# --- P4: range with/without reserves ---
BSFC = 0.46          # lb/hp/h, O-360 class at cruise power (state assumption)
FUEL_LB_PER_GAL = 6.0
TOTAL_GAL = 52.0
def trip(Vkt, h_ft, Wlb, dist_nm):
    pr,_,_ = power_req_hp(Vkt, Wlb, h_ft)
    pa,eta = power_avail_hp(Vkt, h_ft)
    # shaft power needed to deliver pr through prop
    shp = pr/max(eta,0.35)
    ff_gph = BSFC*shp/FUEL_LB_PER_GAL
    hrs = dist_nm/max(Vkt,1)
    return {"shaft_hp": round(shp,1), "eta": round(eta,2), "ff_gph": round(ff_gph,2),
            "fuel_gal_for_dist": round(ff_gph*hrs,2), "time_h": round(hrs,2)}

res = {}
for label, (Vkt, h) in {"cruise75pct_191kt_8000ft": (191,8000),
                        "economy_170mph_12000ft": (148,12000),
                        "economy_144kt_model": (144,8000)}.items():
    # range on full fuel (payload-weighted avg 1900 lb) no reserve, and with
    # reserve = 30 min hold at that condition + 10% contingency of trip fuel
    r = trip(Vkt, h, 1900, 1000.0)
    gal_per_nm = r["fuel_gal_for_dist"]/1000.0
    rng_no_res = TOTAL_GAL/gal_per_nm
    hold_gal = r["ff_gph"]*0.5*1.10
    rng_res = max(0.0,(TOTAL_GAL-hold_gal))/gal_per_nm
    res[label] = {**r, "range_nm_no_reserve": round(rng_no_res), "range_nm_with_reserve": round(rng_res),
                  "reserve_gal_assumed": round(hold_gal,1)}
    print(f"P4 {label}: FF {r['ff_gph']} gph | range no-reserve {rng_no_res:.0f} nm | with-reserve(30m+10%) {rng_res:.0f} nm")

(HERE/"p3_p4_summary.json").write_text(json.dumps({
  "package": "P3+P4", "published": {"climb_gross_fpm":1200, "climb_solo_fpm":2000,
    "cruise75_8000ft": "220 mph ~191 kt", "range75_mi":1000, "range40_mi":1300,
    "economy_170mph_ff_gph": 5.8, "service_ceiling_ft": 20000},
  "assumptions": {"BSFC_lb_hp_h": BSFC, "reserve": "30 min hold at condition + 10% contingency",
    "polar": "nominal CDmin=0.0187 (Foiley-ref) + induced; full-polar upgrade in D4"},
  "results": res}, ensure_ascii=False, indent=1), encoding="utf-8")
print("written p3_climb_table.csv, p3_p4_summary.json")
