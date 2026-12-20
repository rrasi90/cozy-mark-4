#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""COZY Mark IV flight profile builder (model profile + published anchors).

Reads the calibrated joint-fit outputs (phase_completion/fixed_summary.json,
CSVs), the published-data database (flight_test_db.json), the geometry/CG
reference (flight_conditions.json), the phase-2 summary (all_phases_summary.json)
and the fresh model test runs (foiley/analysis_2026-12-21/), integrates a
mission example with the same calibrated functions used by fix_problems.py,
and writes:

  flight_test_db/flight_profile.json   (machine readable)
  FLIGHT_PROFILE_FA.md                 (Persian profile document)

Honesty rule: every number is labelled model / published / assumption.
Nothing here is real flight-test data of a physical aircraft.
"""
import csv, json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "flight_test_db"
PH = ROOT / "phase_completion"
KT = 0.514444
G_LBF = 4.44822

fixed = json.loads((PH / "fixed_summary.json").read_text(encoding="utf-8"))
all_ph = json.loads((PH / "all_phases_summary.json").read_text(encoding="utf-8"))
ftdb = json.loads((DB / "flight_test_db.json").read_text(encoding="utf-8"))
cond = json.loads((ROOT / "flight_conditions.json").read_text(encoding="utf-8"))
model_tests = json.loads((ROOT / "foiley" / "analysis_2026-12-21" / "model_flight_test_summary.json").read_text(encoding="utf-8"))
PUB = {r["key"]: r for r in ftdb["records"]}

# ---------------- calibrated functions (copied from fix_problems.py) -------
P = fixed["parameters"]
CD0, KIND, SC = P["CD0"], P["k_induced"], P["eta_climb_scale"]
ETA_CAP = P["eta_cruise_cap"]
S_REF = 10.675221671136987
W_GROSS = 2050.0
W_SOLO = 1530.0


def isa(h_ft):
    h = h_ft * 0.3048
    T = 288.15 - 0.0065 * h
    P_ = 101325.0 * (T / 288.15) ** 5.2561
    if h_ft > 36089:
        T, P_ = 216.65, 22632.1 * math.exp(-(h - 11000.0) / 6341.6)
    return T, P_, P_ / (287.05 * T)


RHO0 = isa(0)[2]
bemt_rows = list(csv.DictReader(open(PH / "p1_prop_bemt_table.csv", encoding="utf-8")))
_BEMT = {(float(r["altitude_ft"]), float(r["speed_kt"]), float(r["rpm"])): float(r["prop_eta_bemt"]) for r in bemt_rows}
_BH = sorted({k[0] for k in _BEMT}); _BV = sorted({k[1] for k in _BEMT}); _BR = sorted({k[2] for k in _BEMT})


def _bracket(xs, x):
    if x <= xs[0]:
        return xs[0], xs[0]
    if x >= xs[-1]:
        return xs[-1], xs[-1]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            return xs[i], xs[i + 1]
    return xs[-1], xs[-1]


def eta_bemt(Vkt, h_ft, rpm=2700):
    h0, h1 = _bracket(_BH, h_ft); v0, v1 = _bracket(_BV, Vkt); r0, r1 = _bracket(_BR, rpm)
    th = 0 if h1 == h0 else (h_ft - h0) / (h1 - h0)
    tv = 0 if v1 == v0 else (Vkt - v0) / (v1 - v0)
    tr = 0 if r1 == r0 else (rpm - r0) / (r1 - r0)
    th = min(max(th, 0.0), 1.0); tv = min(max(tv, 0.0), 1.0); tr = min(max(tr, 0.0), 1.0)

    def g(h, v, r):
        return _BEMT.get((h, v, r))
    c000, c001 = g(h0, v0, r0), g(h0, v0, r1)
    c010, c011 = g(h0, v1, r0), g(h0, v1, r1)
    c100, c101 = g(h1, v0, r0), g(h1, v0, r1)
    c110, c111 = g(h1, v1, r0), g(h1, v1, r1)
    if None in (c000, c010, c100, c110) and None in (c001, c011, c101, c111):
        return 0.75

    def s(x, y):
        return x if x is not None else y
    c000 = s(c000, c100); c001 = s(c001, c101); c010 = s(c010, c110); c011 = s(c011, c111)
    c100 = s(c100, c000); c101 = s(c101, c001); c110 = s(c110, c010); c111 = s(c111, c011)

    def lerp(a, b, t):
        return a + (b - a) * t
    c00 = lerp(c000, c001, tr); c01 = lerp(c010, c011, tr)
    c10 = lerp(c100, c101, tr); c11 = lerp(c110, c111, tr)
    return lerp(lerp(c00, c01, tv), lerp(c10, c11, tv), th)


def eta_corr(Veq_kt):
    if Veq_kt <= 120:
        w = 1.0
    elif Veq_kt >= 165:
        w = 0.0
    else:
        w = 1.0 - (Veq_kt - 120) / 45.0
    return 1.0 - (1.0 - SC) * w


def eta_prop(Vkt, h_ft, rpm=2700):
    sigma = isa(h_ft)[2] / RHO0
    Veq = Vkt * math.sqrt(sigma)
    e = eta_bemt(Vkt, h_ft, rpm) * eta_corr(Veq)
    return max(0.30, min(ETA_CAP, e))


def engine_shp(h_ft, rpm=2700):
    return 180.0 * (rpm / 2700.0) ** 3 * (isa(h_ft)[2] / RHO0) ** 1.1


def aero(Vkt, Wlb, h_ft):
    _, _, rho = isa(h_ft)
    V = Vkt * KT
    CL = Wlb * G_LBF / (0.5 * rho * V * V * S_REF)
    CD = CD0 + KIND * CL * CL
    return 0.5 * rho * V ** 3 * S_REF * CD / 745.7, CL, CD


def roc(Vkt, Wlb, h_ft):
    pr, CL, CD = aero(Vkt, Wlb, h_ft)
    eta = eta_prop(Vkt, h_ft)
    return max(0.0, (engine_shp(h_ft) * eta - pr) * 33000.0 / Wlb)


# ---------------- mission example (model + stated assumptions) -----------
CLIMB_BSFC = 0.52   # lb/hp/h, full-rich climb, stated assumption
DESC_BSFC = 0.45    # lb/hp/h, stated assumption
DESC_SPEED = 150.0  # kt TAS
DESC_FPM = 500.0
FUEL_GAL = 52.0
RESERVE_MIN = 30.0
RESERVE_FACTOR = 1.10


def climb_integrate(Wlb, h0, h1, bsfc, dh=100.0):
    h = h0; t_h = 0.0; dist = 0.0; fuel = 0.0; shp_int = 0.0; vy_list = []; roc_list = []
    while h < h1 - 1e-6:
        hm = h + dh / 2.0
        r, v = max(((roc(vv, Wlb, hm), vv) for vv in range(58, 151)), key=lambda t: t[0])
        if r <= 1.0:
            break
        dt = dh / r / 60.0
        pr, CL, CD = aero(v, Wlb, hm)
        shp = pr / eta_prop(v, hm)
        t_h += dt; dist += v * dt; fuel += bsfc * shp * dt / 6.0; shp_int += shp * dt
        vy_list.append(v); roc_list.append(r); h += dh
    n = max(len(vy_list), 1)
    return {"time_min": round(t_h * 60.0, 1), "distance_nm": round(dist, 1), "fuel_gal": round(fuel, 2),
            "avg_Vy_kt": round(sum(vy_list) / n, 1), "Vy_sl_kt": vy_list[0] if vy_list else None,
            "Vy_top_kt": vy_list[-1] if vy_list else None,
            "avg_ROC_fpm": round(sum(roc_list) / n), "avg_shaft_hp": round(shp_int / max(t_h, 1e-9), 1),
            "bsfc_lb_hp_h": bsfc}


def descent_integrate(Wlb, h0, Vkt, fpm, bsfc, dh=100.0):
    h = h0; t_h = 0.0; fuel = 0.0; shp_list = []
    while h > 1e-6:
        hm = max(h - dh / 2.0, 0.0)
        pr, CL, CD = aero(Vkt, Wlb, hm)
        eta = eta_prop(Vkt, hm)
        p_grav = Wlb * fpm / 33000.0
        shp = max(0.0, pr - p_grav) / eta
        dt = dh / fpm / 60.0
        t_h += dt; fuel += bsfc * shp * dt / 6.0; shp_list.append(shp); h -= dh
    return {"time_min": round(t_h * 60.0, 1), "distance_nm": round(Vkt * t_h, 1), "fuel_gal": round(fuel, 2),
            "avg_shaft_hp": round(sum(shp_list) / max(len(shp_list), 1), 1),
            "speed_kt": Vkt, "descent_fpm": fpm, "bsfc_lb_hp_h": bsfc}


def mission(Wlb, alt_ft, V_kt, ff_gph, trip_nm=300.0):
    cl = climb_integrate(Wlb, 0.0, alt_ft, CLIMB_BSFC)
    de = descent_integrate(Wlb, alt_ft, DESC_SPEED, DESC_FPM, DESC_BSFC)
    reserve = ff_gph * (RESERVE_MIN / 60.0) * RESERVE_FACTOR
    cruise_nm = trip_nm - cl["distance_nm"] - de["distance_nm"]
    t_cruise_h = cruise_nm / V_kt
    f_cruise = ff_gph * t_cruise_h
    trip_fuel = cl["fuel_gal"] + f_cruise + de["fuel_gal"]
    trip_time = cl["time_min"] + t_cruise_h * 60.0 + de["time_min"]
    avail_cruise = FUEL_GAL - reserve - cl["fuel_gal"] - de["fuel_gal"]
    max_cruise_nm = avail_cruise * V_kt / ff_gph
    return {
        "label": "مدل کالیبره + فرض‌های صریح",
        "W_start_lb": Wlb, "cruise_alt_ft": alt_ft, "cruise_V_kt": V_kt, "cruise_ff_gph": ff_gph,
        "climb": cl, "descent": de,
        "reserve": {"minutes": RESERVE_MIN, "factor": RESERVE_FACTOR, "gal": round(reserve, 2),
                    "rule": "30 min hold at cruise fuel flow, x1.10 contingency (same rule as P4)"},
        "trip_300nm": {"total_nm": trip_nm, "cruise_nm": round(cruise_nm, 1),
                       "time_h": round(trip_time / 60.0, 2), "time_h_min": [int(trip_time // 60), round(trip_time % 60)],
                       "climb_fuel_gal": cl["fuel_gal"], "cruise_fuel_gal": round(f_cruise, 2),
                       "descent_fuel_gal": de["fuel_gal"], "trip_fuel_gal": round(trip_fuel, 2),
                       "reserve_gal": round(reserve, 2), "total_fuel_gal": round(trip_fuel + reserve, 2),
                       "fuel_margin_gal": round(FUEL_GAL - trip_fuel - reserve, 2),
                       "flags": ["model", "assumption: climb BSFC 0.52, descent BSFC 0.45 lb/hp/h, wind still, no alternate"]},
        "max_range_with_reserve": {"cruise_nm": round(max_cruise_nm, 1),
                                   "total_nm": round(cl["distance_nm"] + max_cruise_nm + de["distance_nm"], 1),
                                   "time_h": round((cl["time_min"] + max_cruise_nm / V_kt * 60.0 + de["time_min"]) / 60.0, 2),
                                   "climb_dist_nm": cl["distance_nm"], "descent_dist_nm": de["distance_nm"],
                                   "available_cruise_fuel_gal": round(avail_cruise, 2)},
    }


MISSIONS = {
    "cruise75_8000ft": dict(Wlb=1900.0, alt_ft=8000.0, V_kt=fixed["range_fixed"]["cruise75_191kt_8000ft"]["V_kt"],
                            ff_gph=fixed["range_fixed"]["cruise75_191kt_8000ft"]["ff_gph"]),
    "economy_12000ft": dict(Wlb=1875.0, alt_ft=12000.0, V_kt=fixed["range_fixed"]["economy_148kt_12000ft"]["V_kt"],
                            ff_gph=fixed["range_fixed"]["economy_148kt_12000ft"]["ff_gph"]),
}
missions = {k: mission(**v) for k, v in MISSIONS.items()}

# ---------------- derived anchors -----------------------------------------
MAC_M = 1.5576  # Foiley reference MAC used in the D7 static-margin fix
MAC_IN = MAC_M / 0.0254
D7 = all_ph["D7"]
NP_ADOPT = D7["adopted_value_in"]
SM = lambda cg: round((NP_ADOPT - cg) / MAC_IN * 100.0, 1)
cg_sm = {"at_97.5": SM(97.5), "at_98.41": SM(98.41), "at_102.1": SM(102.1),
         "band_at_98.41": [round((x - 98.41) / MAC_IN * 100.0, 1) for x in D7["adopted_band_in"]]}
clmax = fixed["stall"]["CLmax_adopted"]


def vs(Wlb):
    return round(math.sqrt(Wlb * G_LBF / (0.5 * RHO0 * S_REF * clmax)) / KT, 1)


vspeeds = [
    {"id": "Vne", "name_fa": "Vne (حد بالای سرعت)", "published": PUB["vne"]["value"], "unit": "KIAS",
     "source": "عدد 195 ثانویه است؛ پلاکارد هواپیمای مشخص ملاک است", "model": None},
    {"id": "Vno", "name_fa": "Vno (حد بالای کروز)", "published": PUB["vno"]["value"], "unit": "KIAS",
     "source": "ثانویه", "model": None},
    {"id": "Va", "name_fa": "Va (مانوری)", "published": "140 (دفترچه) / 120 (راهنمای احتیاطی N86)", "unit": "KIAS",
     "source": "دفترچه مالک ص36 / Newsletter #86", "model": None},
    {"id": "Vge", "name_fa": "Vge (حداکثر با چرخ دماغه باز)", "published": PUB["vge_max"]["value"], "unit": "KIAS",
     "source": "پلاکارد دفترچه", "model": None},
    {"id": "Vlo", "name_fa": "Vlo (حداکثر برای باز/بسته کردن چرخ دماغه)", "published": PUB["vlo_max"]["value"], "unit": "KIAS",
     "source": "پلاکارد دفترچه — چرخ دماغه دستی (دست‌چرخ + جغجغه، قفل over-center)", "model": None},
    {"id": "Vs1", "name_fa": "Vs1 / کمینهٔ سرعت", "published": "64 KIAS (ثانویه)؛ 64 mph (سازنده)؛ 60–64 KIAS تست UK تا 1800 lb",
     "unit": "KIAS", "source": "ثانویه/سازنده/UK test", "model": f"{vs(2050):.1f} kt @2050 lb، {vs(1903):.1f} @1903 (CAFE 71.4)، {vs(1672):.1f} @1672 (CAFE 61.5)"},
    {"id": "Vr", "name_fa": "Vr (چرخش)", "published": PUB["rotation_speed"]["value"], "unit": "kt",
     "source": "گزارش سازندگان، وابسته به CG", "model": None},
    {"id": "Vx", "name_fa": "Vx (بهترین زاویهٔ صعود)", "published": "80 KIAS (CAFE 75.6)", "unit": "KIAS",
     "source": "تست CAFE + منابع ثانویه", "model": "80 kt @SL gross، 58 @SL solo (جدول کلایم)"},
    {"id": "Vy", "name_fa": "Vy (بهترین نرخ صعود)", "published": "95 KIAS (CAFE 91)", "unit": "KIAS",
     "source": "تست CAFE + منابع ثانویه", "model": "100 kt @SL gross (+9.9% vs CAFE 91)"},
    {"id": "Vbg", "name_fa": "بهترین سرعت گلاید", "published": "90 KIAS (CAFE 92.2)", "unit": "KIAS",
     "source": "تست CAFE + منابع ثانویه", "model": "T9-cal: 116.6 kt @60 m/s (LD 14.25)؛ پولار فیت: 98.0 kt @1857 lb (+6.3% vs CAFE 92.2) — پراکندگی پولار"},
    {"id": "Vapp", "name_fa": "سرعت اپروچ", "published": "80–85 KIAS", "unit": "KIAS",
     "source": "ثانویه", "model": f"1.3·Vs: {1.3*vs(1672):.0f} kt @1672 lb، {1.3*vs(1903):.0f} @1903، {1.3*vs(2050):.0f} @2050"},
]

# ---------------- assemble JSON ------------------------------------------
profile = {
    "schema": "cozy-flight-profile/1",
    "date": "2026-12-21",
    "aircraft": "COZY Mark IV (canard pusher, Lycoming O-360 180 hp, Catto 68in 3-blade pusher)",
    "status": "MODEL PROFILE — calibrated against published CAFE/manufacturer data, NOT real flight-test data",
    "disclaimer": "همهٔ اعداد «مدل» از پولار Foiley VLM2 کالیبره‌شده (فیت مشترک) + منحنی توان/ملخ می‌آیند و با دادهٔ منتشرشده (CAFE، سازنده، دفترچه) لنگر شده‌اند. "
                  "VLM خطی/پتانسیل با پولار دوبعدی ویسکوز است؛ CFD/RANS، جدا شدن واقعی جریان، GVT و تست پروازی هواپیمای فیزیکی انجام نشده و ادعا نمی‌شود.",
    "sources": [
        "phase_completion/fixed_summary.json (JOINTFIT-CAFE-2026-12-20)",
        "flight_test_db/flight_test_db.json (41 رکورد با منبع/سطح)",
        "flight_conditions.json",
        "phase_completion/all_phases_summary.json",
        "phase_completion/fixed_climb_table.csv / fixed_range_table.csv / glide_stall_table.csv",
        "foiley/analysis_2026-12-21/model_flight_test_summary.json",
        "foiley/COMPARISON_vs_flight_data.md",
    ],
    "geometry_weights": {
        "S_ref_m2": 10.675, "b_ref_m": 8.5725, "MAC_m": MAC_M, "MAC_in": round(MAC_IN, 2), "AR": 6.88,
        "note": "مرجع Foiley شامل carry-through است (S=10.675 m²)؛ بال نمایان 88.55 ft² (8.23 m²). در مقایسهٔ ضرایب همیشه مرجع ذکر شود.",
        "empty_weight_lb": PUB["empty_weight"]["value"], "gross_weight_lb": PUB["gross_weight"]["value"],
        "payload_lb": 1000.0, "fuel_full_gal": 52.0, "fuel_full_lb": PUB["fuel_full"]["value"],
        "wing_loading_gross_lb_ft2": 23.2, "power_loading_gross_lb_hp": 11.4,
    },
    "cg_stability": {
        "cg_flight_range_fs_in": PUB["cg_range_flight"]["value"],
        "cg_approved_fs_in": [cond["cg_envelope"]["approved_forward_fs_in"], cond["cg_envelope"]["approved_aft_fs_in"]],
        "cg_cases": cond["cg_envelope"]["cases"],
        "neutral_point_adopted_in": NP_ADOPT,
        "neutral_point_band_in": D7["adopted_band_in"],
        "neutral_point_foiley_uncoupled_in": D7["NP_values"]["foiley_only_in"],
        "static_margin_pct_mac_at_cg": cg_sm,
        "note": "SM با NP پروازی 105.4 in و MAC مرجع 61.32 in. مدل بدون کوپلینگ بدنه 22.6% MAC می‌دهد (~11% MAC بیش‌پایدارتر از پرواز). "
                "تریم الویتور مدل در کروز +12..+22° TE-down در برابر in-trail در پرواز — باقیماندهٔ توضیح‌داده‌نشده؛ هندسه دست‌کاری نشد.",
    },
    "vspeeds": vspeeds,
    "climb": {
        "note": "نرخ صعود مدل کالیبره (گاز کامل، RPM 2700، ISA) — جدول fixed_climb_table.csv",
        "rows": fixed["climb_fixed"],
        "cafe_check": fixed["cafe_climb_check"],
        "published": {"climb_gross_fpm": PUB["climb_gross"]["value"], "climb_solo_fpm": PUB["climb_solo"]["value"],
                      "service_ceiling_ft": PUB["service_ceiling"]["value"]},
        "gaps_pct": {k: fixed["gaps_after_fix_pct"][k] for k in ("climb_gross_pct", "climb_solo_pct", "Vy_pct_vs_CAFE91",
                                                                  "Vx_pct_vs_CAFE75.6", "ceiling_pct")},
    },
    "cruise_range": {
        "note": "برد بدون رزرو = 52 گالن کامل؛ با رزرو = 30 دقیقه نگه‌داری در همان نقطهٔ توان + ۱۰٪ احتیاطی (تعریف P4). "
                "رزرو منتشرشدهٔ ۸۷۰ nm تعریفش نامشخص است.",
        "cases": fixed["range_fixed"],
        "bsfc_cafe_points": fixed["bsfc_cafe_points"],
        "published": {"cruise_75pct_speed": "220 mph (~191.2 kt) @8000 ft", "cruise_40pct_speed": "185 mph @12000 ft",
                      "range_75": "1000 mi (~869 nm) 52 gal، رزرو نامشخص", "range_40": "1300 mi (~1129 nm)",
                      "range_with_reserves": "870 nm (ثانویه، تعریف رزرو نامشخص)", "fuel_burn_typical": "9.5 gph",
                      "fuel_economy_170": "5.8 gph"},
        "gaps_pct": {k: fixed["gaps_after_fix_pct"][k] for k in ("range75_pct", "range_econ_pct", "ff_econ_pct",
                                                                  "ff_manual_pct", "ff_vmax_pct")},
    },
    "glide_stall": {
        "glide_calibrated_table": fixed["glide"]["best_glide_cal"],
        "glide_note": "مقیاس CD (0.896) باقی‌ماندهٔ تریم الویتور T9 (+12..+22°، تداخل بدنه) را جذب می‌کند؛ هندسه دست‌کاری نشده. "
                      "سرعت بهترین گلاید از پولار فیت 98.0 kt در 1857 lb است (CAFE: 92.2، +6.3%)، در حالی که پولار تریم‌شدهٔ T9-Cal سرعت بالاتری (116.6 kt در 2050 lb) می‌دهد — پراکندگی پولار؛ عدد CAFE ملاک مقایسه است.",
        "glide_rows_csv": "phase_completion/glide_stall_table.csv",
        "glide_published": {"glide_angle_deg": PUB["glide_angle"]["value"], "ld": PUB["glide_ld"]["value"],
                            "best_glide_speed_kias": PUB["best_glide_speed"]["value"]},
        "stall": fixed["stall"],
        "gaps_pct": {k: fixed["gaps_after_fix_pct"][k] for k in ("glide_LD_pct", "glide_V_pct", "stall1903_pct", "stall1672_pct")},
    },
    "takeoff_landing": {
        "model": {k: v for k, v in all_ph["P2"].items() if k not in ("published_reference", "landing_note")},
        "published": all_ph["P2"]["published_reference"],
        "landing_note": all_ph["P2"]["landing_note"],
        "crosswind_limits_kt": {"takeoff": PUB["crosswind_takeoff_limit"]["value"],
                                "landing": PUB["crosswind_landing_limit"]["value"],
                                "source": "دفترچه مالک Rev05 ص37 (N83MZ)"},
    },
    "handling": {
        "H1": all_ph["H"]["H1_lateral_directional"], "H2": all_ph["H"]["H2_stick_forces"],
        "H3": all_ph["H"]["H3_recovery"], "H4": all_ph["H"]["H4_pitch_damping_power"],
        "D1_wake": all_ph["D1"], "D2_hinge": all_ph["D2"], "D5_stall_indicator": {
            "verdict": all_ph["D5"]["verdict"], "method": all_ph["D5"]["method"]},
        "D4_drag": all_ph["D4"], "load_limits_g": {"pos": PUB["load_limit_pos"]["value"], "neg": PUB["load_limit_neg"]["value"]},
    },
    "mission_example": {
        "assumptions": {
            "climb_bsfc_lb_hp_h": CLIMB_BSFC, "descent_bsfc_lb_hp_h": DESC_BSFC,
            "descent_speed_kt": DESC_SPEED, "descent_rate_fpm": DESC_FPM,
            "reserve": f"{int(RESERVE_MIN)} min hold at cruise FF x {RESERVE_FACTOR}",
            "fuel_gal_total": FUEL_GAL, "wind": "still, ISA", "climb": "Vy schedule at W=1900/1875 lb (grid 1 kt), 100 ft steps",
            "descent": "power = max(0, Preq(150 kt level) - W*Vz)/eta, 100 ft steps",
            "cruise": "fixed V and FF from fixed_range_table (calibrated model)",
        },
        "cases": missions,
        "label": "MODEL + ASSUMPTIONS — نه دادهٔ پروازی واقعی",
    },
    "model_tests_2026_12_21": model_tests,
    "flight_test_cards": [
        {"id": "FT-0", "title": "وزن و بالانس واقعی", "status": "not_executed",
         "method": "توزین سه‌نقطه‌ای، CG خالی، بازهٔ بارگیری (سرنشین/سوخت)", "acceptance": "CG خالی و بارگذاری در محدودهٔ 97.5–102.1 in و مطابق مدل جرمی"},
        {"id": "FT-1", "title": "کالیبراسیون سرعت‌سنج و خطای موقعیت (GVT/پرواز)", "status": "not_executed",
         "method": "پرواز ترایانگل سرعت GPS در دو دور، دور کم و زیاد؛ مقایسه با CAS", "acceptance": "خطای موقعیت < ±2 kt در ناحیهٔ کروز"},
        {"id": "FT-2", "title": "استال کانارد-اول و کمینهٔ سرعت", "status": "not_executed",
         "method": "کاهش تدریجی سرعت با aft stick کامل در وزن‌های 1672/1903 lb، ثبت bobbing کانارد و هشدار وینگ", "acceptance": "کانارد پیش از جدایش وینگ؛ Vs با مدل ±5%"},
        {"id": "FT-3", "title": "کلایم، Vy/Vx و سقف عملی", "status": "not_executed",
         "method": "ROC در ۳ ارتفاع (DA 3000/8000/11500 ft) در وزن‌های سبک/سنگین، جست‌وجوی Vy و Vx", "acceptance": "ROC در باند مدل ±10%؛ سقف 100 fpm"},
        {"id": "FT-4", "title": "کروز، مصرف و برد", "status": "not_executed",
         "method": "۴ نقطهٔ توان (75%، WOT 8000، LOP 12000، اقتصادی) با ثبت TAS/CAS، RPM/MAP، FF", "acceptance": "FF و TAS در ±5%؛ BSFC ضمنی مطابق جدول CAFE"},
        {"id": "FT-5", "title": "گلاید و حداقل نرخ فرود", "status": "not_executed",
         "method": "کاهش موتور (windmilling/idle) در ارتفاع ایمن، ثبت V و نرخ نزول، محاسبهٔ L/D", "acceptance": "L/D 14–15.5؛ Vbg نزدیک ۹۰ KIAS (۹۲ knot CAFE)"},
        {"id": "FT-6", "title": "برخاست/فرود و کراس‌ویند", "status": "not_executed",
         "method": "فاصلهٔ غلت تا ۵۰ ft در وزن تکی/ناخالص، باد صفر و ۱۰ kt، تست کراس‌ویند تا حد دفترچه", "acceptance": "فاصله‌ها در باند مدل P2؛ کراس‌ویند تا ۱۵ kt برخاست / ۲۰ kt فرود"},
    ],
    "residuals": fixed["gaps_after_fix_pct"],
    "open_gates": [
        "تست‌های فیزیکی T1/T2/T4 و GVT — بدون هواپیمای واقعی/آزمایشگاه قابل اجرا نیست",
        "CFD/RANS (D5 واقعی) و C4 VSPAERO — OpenVSP روی این ماشین نیست",
        "S3/S4/S6 FEA — باینری FieldCraft موجود نیست؛ فقط تخمین تحلیلی PRELIMINARY",
        "تست پروازی واقعی FT-0..FT-6 — اجرا نشده؛ کارت‌ها با معیار پذیرش ثبت شده‌اند",
        "تریم الویتور مدل (+12..+22°) و حاشیهٔ پایداری (22.6% مدل vs 11.4% پرواز) — بایاس روش VLM، توضیح‌داده‌نشده و دست‌نخورده",
    ],
}
(DB / "flight_profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=1), encoding="utf-8")

# ---------------- Persian markdown ----------------------------------------
UID = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa(x):
    return str(x).translate(UID)


def fmt(x, n=1):
    if x is None or x == "":
        return "—"
    return fa(f"{x:.{n}f}")


climb = fixed["climb_fixed"]
gross = [r for r in climb if r["weight"] == "gross"]
solo = [r for r in climb if r["weight"] == "solo_mid"]
gceil = [r for r in climb if r["weight"] == "gross_service_ceiling"][0]
sceil = [r for r in climb if r["weight"] == "solo_mid_service_ceiling"][0]
R = fixed["range_fixed"]
rc = R["cruise75_191kt_8000ft"]; re_ = R["economy_148kt_12000ft"]; rm = R["manual_162kt_8500_LOP"]; rv = R["vmax_209.8mph"]
b = fixed["glide"]["best_glide_cal"]
G = all_ph["P2"]
D7 = all_ph["D7"]

lines = []
A = lines.append
A("# پروفایل پروازی COZY Mark IV — نسخهٔ مدل (مدل‌محور، نه تست پروازی)")
A("")
A("> **این سند «پروفایل پروازی» استخراج‌شده از مدل کالیبره‌شده و داده‌های منتشرشده است، نه دادهٔ تست پروازی هواپیمای فیزیکی.**")
A("> مدل: Foiley VLM2 (پتانسیل خطی + پولار دوبعدی ویسکوز) با فیت مشترک روی نقاط CAFE و سازنده (JOINTFIT-CAFE-2026-12-20).")
A("> هر عدد با برچسب **مدل**، **منتشرشده** یا **فرض** می‌آید. CFD/RANS، GVT، تست فیزیکی و تست پروازی واقعی انجام نشده و ادعا نمی‌شود.")
A("> منابع: `phase_completion/fixed_summary.json`، `flight_test_db/flight_test_db.json`، `flight_conditions.json`،")
A("> `phase_completion/all_phases_summary.json`، `foiley/analysis_2026-12-21/`.")
A("")
A("## ۱) مرجع هندسه، جرم و مرکز ثقل")
A("")
A("| کمیت | مقدار | برچسب |")
A("|:--|:--|:--|")
A(f"| سطح مرجع S_ref | {fa('10.675')} m² ({fa('114.9')} ft²)؛ بال نمایان {fa('88.55')} ft² | مرجع Foiley (شامل carry-through) |")
A(f"| دهانه b / وتر میانگین آیرودینامیکی | {fa('8.5725')} m / {fa(MAC_M)} m ({fa(round(MAC_IN, 2))} in) | مرجع Foiley |")
A(f"| نسبت منظره AR | {fa('6.88')} | محاسبه |")
A(f"| وزن خالی / ناخالص / بار مفید | {fa('1050')} / {fa('2050')} / {fa('1000')} lb | منتشرشده (سازنده) |")
A(f"| سوخت کامل | {fa('52')} گالن = {fa('312')} lb ({fa('197')} L) | منتشرشده (سازنده) |")
A(f"| بار بالی / بار توانی در ناخالص | {fa('23.2')} lb/ft² / {fa('11.4')} lb/hp | محاسبه |")
A(f"| محدودهٔ CG پروازی | FS {fa('97.5')}–{fa('102.1')} in | منتشرشده (برنامهٔ تست پروازی) |")
A(f"| نقطهٔ خنثی (NP) پذیرفته‌شده | FS {fa('105.4')} in (باند مدل: {fa('100.1')}–{fa('112.3')} in) | پرواز (Newsletter #44) + باند VLM |")
A(f"| حاشیهٔ پایداری استاتیک SM | **{fa('11.4')}٪ MAC** در CG {fa('98.41')} in؛ در CG جلویی {fa('97.5')} in: {fa('12.9')}٪؛ در CG عقبی {fa('102.1')} in: {fa('5.4')}٪؛ باند عدم‌قطعیت: {fa('2.8')}–{fa('22.7')}٪ | محاسبه (NP پروازی، MAC مرجع) |")
A(f"| SM مدل بدون کوپلینگ بدنه | {fa('22.6')}٪ MAC روی همان MAC | مدل — حدود {fa('11')}٪ MAC بیش‌پایدارتر از پرواز |")
A("")
A("موارد CG (از `flight_conditions.json`):")
A("")
A("| حالت | وزن (lb) | CG (FS in) | توضیح |")
A("|:--|:--|:--|:--|")
for c in cond["cg_envelope"]["cases"]:
    A(f"| `{c['id']}` | {fmt(c['total_weight_lb'], 0)} | {fa(c['cg_fs_in'])} | {c['description']} |")
A("")
A("## ۲) سرعت‌های مرجع (V-speeds)")
A("")
A("| کمیت | منتشرشده / پلاکارد / منبع | مدل کالیبره |")
A("|:--|:--|:--|")
for v in vspeeds:
    pub = v["published"]
    ptxt = pub if isinstance(pub, str) else f"{pub} {v['unit']}"
    A(f"| {v['name_fa']} | {ptxt} — {v['source']} | {v['model'] or '—'} |")
A("")
A("## ۳) کلایم (گاز کامل، RPM 2700، ISA)")
A("")
A("جدول مدل کالیبره (`fixed_climb_table.csv`)؛ مقادیر منتشرشده: صعود تکی **2000 fpm**، ناخالص **1200 fpm**، سقف **20000 ft**.")
A("")
A("| وزن | ارتفاع (ft) | Vy (kt) | Vx (kt) | ROC (fpm) | η ملخ در Vy |")
A("|:--|:--|:--|:--|:--|:--|")
for r in gross + [gceil] + solo + [sceil]:
    wn = "ناخالص 2050 lb" if r["weight"] == "gross" else ("تکی 1530 lb" if r["weight"] == "solo_mid" else
                                                            ("سقف سرویس ناخالص" if "gross" in r["weight"] else "سقف سرویس تکی"))
    if "ceiling" in r["weight"]:
        A(f"| {wn} | {fa(r['altitude_ft'])} | — | — | {fa(r['ROC_fpm'])} (100 fpm) | — |")
    else:
        A(f"| {wn} | {fa(r['altitude_ft'])} | {fa(r['Vy_kt'])} | {fa(r['Vx_kt'])} | {fa(r['ROC_fpm'])} | {fmt(r['eta_at_Vy'], 2)} |")
A("")
A("چک نقاط CAFE (مدل در برابر اندازه‌گیری):")
A("")
A("| DA (ft) | وزن (lb) | مدل (fpm) | اندازه‌گیری CAFE (fpm) | اختلاف |")
A("|:--|:--|:--|:--|:--|")
for c in fixed["cafe_climb_check"]:
    g = (c["model_fpm"] - c["meas_fpm"]) / c["meas_fpm"] * 100
    A(f"| {fa(c['DA'])} | {fa(c['W'])} | {fa(c['model_fpm'])} | {fa(c['meas_fpm'])} | {fa(f'{g:+.1f}')}٪ |")
A("")
gp = fixed["gaps_after_fix_pct"]


def pct(x):
    return fa(f"{x:+.1f}") + "٪"


A("فاصله‌های پس از اصلاح: کلایم ناخالص " + pct(gp["climb_gross_pct"]) + "، کلایم تکی " + pct(gp["climb_solo_pct"]) +
  "، Vy " + pct(gp["Vy_pct_vs_CAFE91"]) + " (نسبت به 91 kt CAFE)، Vx " + pct(gp["Vx_pct_vs_CAFE75.6"]) +
  "، سقف " + pct(gp["ceiling_pct"]) + ".")
A("")
A("> نکتهٔ کلیدی فیت: خطای اولیهٔ کلایم عمدتاً از راندمان ملخ بود، نه درگ — η مؤثر واقعی در ~90 kt حدود 0.53–0.56 است در برابر BEMT خوش‌بین 0.69.")
A("")
A("## ۴) کروز، مصرف و برد")
A("")
A("| حالت | V (kt) | ارتفاع (ft) | وزن (lb) | توان شفت (hp) | کسر توان | BSFC | مصرف (gph) | برد بدون رزرو (nm) | برد با رزرو (nm) |")
A("|:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|")
names = {"cruise75_191kt_8000ft": "کروز ۷۵٪ (مرجع سازنده)", "cafe_wot8000_198mph": "WOT ۸۰۰۰ ft (CAFE)",
         "economy_148kt_12000ft": "اقتصادی ۱۴۸ kt (LOP)", "economy_170mph_12000ft": "اقتصادی ۱۷۰ mph (LOP)",
         "manual_162kt_8500_LOP": "دفترچه ۱۶۲ kt @۸۵۰۰ (LOP)", "vmax_209.8mph": "Vmax (CAFE)"}
for k, r in R.items():
    A(f"| {names.get(k, k)} | {fa(r['V_kt'])} | {fa(r['alt_ft'])} | {fa(r['W_lb'])} | {fa(r['shaft_hp'])} | {fa(r['frac'])} | {fa(r['bsfc'])} | {fa(r['ff_gph'])} | {fa(r['range_no_reserve_nm'])} | {fa(r['range_with_reserve_nm'])} |")
A("")
A("**منتشرشده برای مقایسه:** کروز ۷۵٪: 220 mph (~191.2 kt) @ 8000 ft؛ ۴۰٪: 185 mph @ 12000 ft؛ برد 1000 mi (~869 nm) در ۷۵٪ و 1300 mi (~1129 nm) در ۴۰٪ (رزرو نامشخص)؛ "
  "برد با رزرو 870 nm (ثانویه، تعریف رزرو نامشخص)؛ مصرف معمول 9.5 gph؛ اقتصادی 170 mph: 5.8 gph.")
A("")
A("فاصله‌های پس از اصلاح: برد ۷۵٪ " + pct(gp["range75_pct"]) + " (در برابر 869 nm بدون رزرو)، برد اقتصادی " +
  pct(gp["range_econ_pct"]) + "، مصرف اقتصادی " + pct(gp["ff_econ_pct"]) + "، مصرف دفترچه " +
  pct(gp["ff_manual_pct"]) + "، مصرف Vmax " + pct(gp["ff_vmax_pct"]) + ".")
A("")
A("رزرو در ستون «با رزرو»: ۳۰ دقیقه نگه‌داری در همان نقطهٔ توان + ۱۰٪ احتیاطی (قاعدهٔ P4).")
A("")
A("## ۵) گلاید و استال")
A("")
A("گلاید تریم‌شده T9 (مدل): بهترین L/D خام **" + fmt(fixed["glide"]["LD_T9_max"], 2) + "** در " + fmt(b["V_ms"], 0) +
  " m/s (" + fmt(b["V_kt"], 1) + " kt)، CL " + fmt(b["CL"], 4) + "، CD کالیبره " + fmt(b["CD_cal"], 5) +
  "، L/D کالیبره **" + fmt(b["LD_cal"], 2) + "** (ضریب CD " + fa(fixed["glide"]["CD_scale"]) + ").")
A("")
A("| V (m/s) | V (kt) | CL | CD (T9) | CD کالیبره | L/D (T9) | L/D کالیبره | الویتور T9 (°) |")
A("|:--|:--|:--|:--|:--|:--|:--|:--|")
for row in csv.DictReader(open(PH / "glide_stall_table.csv", encoding="utf-8")):
    try:
        float(row.get("V_ms") or "")
    except ValueError:
        break
    A(f"| {fa(row['V_ms'])} | {fa(row['V_kt'])} | {fa(row['CL'])} | {fa(row['CD_T9'])} | {fa(row['CD_cal'])} | {fa(row['LD_T9'])} | {fa(row['LD_cal'])} | {fa(row['elevator_deg_T9'])} |")
A("")
A("**گلاید منتشرشده:** زاویهٔ 3.7° → L/D 15.5 (Sport Aviation)، سرعت گلاید بهتر ~90 KIAS؛ CAFE: 92.2 kt در 1857 lb. "
  "سرعت بهترین گلاید از پولار فیت: **" + fa(fixed["glide"]["Vbest_1857lb_kt"]) + " kt** در 1857 lb (" +
  pct(gp["glide_V_pct"]) + " نسبت به CAFE 92.2). "
  "پولار T9-cal سرعت بالاتری (~117 kt) می‌دهد — پراکندگی پولار؛ عدد CAFE ملاک مقایسه است.")
A("")
A(f"> هشدار گلاید: {profile['glide_stall']['glide_note']}")
A("")
A("**استال:** CLmax اندازه‌گیری‌شدهٔ صفحه: " + fmt(fixed["stall"]["CLmax_1903"], 3) + " در 1903 lb، " +
  fmt(fixed["stall"]["CLmax_1672"], 3) + " در 1672 lb؛ CLmax پذیرفته‌شده **" + fmt(fixed["stall"]["CLmax_adopted"], 3) + "**.")
A("")
A("| وزن (lb) | Vs مدل (kt) | Vs CAFE (kt) | برچسب |")
A("|:--|:--|:--|:--|")
for r in fixed["stall"]["rows"]:
    A(f"| {fa(r['weight_lb'])} | {fa(r['Vs_model_kt'])} | {fa(r['Vs_CAFE_kt']) if r['Vs_CAFE_kt'] != '' else '—'} | {r['label']} |")
A("")
A("> مدل VLM خطی نمی‌تواند جدایش/استال واقعی را پیش‌بینی کند؛ محدودیت واقعی استال کانارد-اول است (شاخص D5: رسیدن نوارهای کانارد به CLmax دوبعدی خودش در ~α=۸°). عدد مدل با CAFE در ±۵٪ است.")
A("")
A("## ۶) برخاست و فرود (مدل P2 — آسفالت خشک، μ=0.035)")
A("")
A("| حالت | باد ۰ kt (ft) | باد ۱۰ kt (ft) |")
A("|:--|:--|:--|")
for prefix, label in (("gross@0ft", "ناخالص SL"), ("gross@4000ft", "ناخالص ۴۰۰۰ ft"), ("gross@8000ft", "ناخالص ۸۰۰۰ ft"),
                      ("solo@0ft", "تکی SL"), ("solo@4000ft", "تکی ۴۰۰۰ ft"), ("solo@8000ft", "تکی ۸۰۰۰ ft")):
    k0 = prefix + "_wind0"
    k10 = prefix + "_wind10"
    A(f"| {label} | {fa(G[k0]['distance_ft'])} | {fa(G[k10]['distance_ft'])} |")
A("")
A(f"**منتشرشده:** برخاست {fa('1200')} ft تکی / {fa('1700')} ft ناخالص؛ فرود {fa('1000')} / {fa('1300')} ft؛ چرخش {fa('70')} kt. "
  f"مدل ناخالص SL در هوای ساکن {fa(G['gross@0ft_wind0']['distance_ft'])} ft (در برابر 1700) و تکی {fa(G['solo@0ft_wind0']['distance_ft'])} ft (در برابر 1200).")
A("فرود (مدل P2): با اپروچ 1.3Vs (۸۱ kt)، انرژی flare + ترمز μ=۰٫۳–۰٫۴ روی آسفالت، غلت فرود حدود ۵۵–۶۵٪ غلت برخاست در همان وزن است؛ نسبت منتشرشده (۱۰۰۰/۱۳۰۰ ft) با همین سازگار است.")
A("")
A(f"کراس‌ویند: برخاست {fa(PUB['crosswind_takeoff_limit']['value'])} kt، فرود {fa(PUB['crosswind_landing_limit']['value'])} kt (دفترچه مالک Rev05 ص37، N83MZ).")
A("")
A("## ۷) پایداری، تریم و کنترل (خلاصهٔ فاز ۲)")
A("")
A(f"- **پایداری استاتیک طولی:** NP پذیرفته‌شده {fa(D7['adopted_value_in'])} in، SM {fa(D7['static_margin_at_CG98.41_pctMAC'])}٪ MAC در CG {fa('98.41')} in (باند {fa(D7['static_margin_band_pctMAC'][0])}–{fa(D7['static_margin_band_pctMAC'][1])}٪).")
A(f"- **بایاس مدل:** NP بدون کوپلینگ بدنه {fa(D7['NP_values']['foiley_only_in'])} in → SM {fa('22.6')}٪ MAC؛ تریم الویتور مدل {fa('+12..+22')}° TE-down در کروز در برابر in-trail در پرواز — **باقیماندهٔ توضیح‌داده‌نشده، هندسه دست‌کاری نشد.**")
A(f"- **H1 دینامیک:** Dutch roll ζ≈{fa(all_ph['H']['H1_lateral_directional']['dutch_roll_zeta'])}؛ مارپیچ خفیف ناپایدار (T_double≈۶۰ s در ۷۱ m/s)؛ short-period ζ≈{fa(all_ph['H']['H1_lateral_directional']['short_period_zeta'])} — فقط مدل.")
A("- **H2 نیروی استیک:** هدف ۲–۴ lb/g (باند هدف هواپیماهای سبک؛ breakout <1 lb فرضی، اصطکاک اندازه‌گیری نشده)؛ از لنگر لولای D2 با اهرم‌بندی فرضی — تخمین مهندسی.")
A(f"- **H3 بازیابی:** سناریوی کانارد-اول؛ بازیابی با push الویتور (TE-up تا حد بحرانی ۱۵°) + توان طبق دفترچه — تحلیل سناریو، نه اثبات پروازی.")
A(f"- **D1 اثر اسلیپ‌استریم:** نسبت فشار دینامیکی دنباله به جریان آزاد q_wake/q∞: {fa(all_ph['D1']['cases'][0]['dynamic_pressure_ratio_wake/freestream'])} در ۸۰ kt SL، "
  f"{fa(all_ph['D1']['cases'][1]['dynamic_pressure_ratio_wake/freestream'])} در ۱۱۰ kt SL، {fa(all_ph['D1']['cases'][2]['dynamic_pressure_ratio_wake/freestream'])} در ۱۹۱ kt @۸۰۰۰ ft.")
A("- **D5 شاخص استال:** کسر CL هر نوار از CLmax دوبعدی خودش. در ناحیهٔ خطی (α<۶°) هر دو سطح زیر ۱ هستند (هنوز استالی نیست)؛ "
  "ادعای ترتیب واقعی: کسر کانارد در ~α=۸° به ۱٫۰ می‌رسد (نوارهای A3) در حالی که کسر وینگ در کل باند CG مجاز <۱ می‌ماند ← کانارد-اول. "
  "اثبات واقعی نیازمند RANS/تونل باد است و از VLM ادعا نمی‌شود.")
A(f"- **محدودیت‌های بار:** +{fa(PUB['load_limit_pos']['value'])}g / {fa(PUB['load_limit_neg']['value'])}g (Normal category).")
A("")
A("## ۸) مأموریت نمونه (مدل + فرض‌های صریح)")
A("")
A("**فرض‌ها (همه با برچسب فرض):** BSFC صعود 0.52 lb/hp/h (full-rich)، BSFC فرود 0.45 lb/hp/h؛ فرود با ۵۰۰ fpm و ۱۵۰ kt؛ "
  "صعود روی منحنی Vy با گام ۱۰۰ ft؛ توان فرود = max(0, Preq سطحی ۱۵۰ kt − W·Vz)/η؛ رزرو = ۳۰ دقیقه نگه‌داری در مصرف کروز × ۱٫۱۰ = حدود ۶٫۷ گالن؛ "
  "۵۲ گالن سوخت کامل؛ هوای ساکن ISA؛ مسیر ۳۰۰ nm شامل صعود و فرود.")
A("")
for key, m in missions.items():
    t = m["trip_300nm"]; mr = m["max_range_with_reserve"]
    altv = fmt(m["cruise_alt_ft"], 0)
    A(f"### حالت `{key}` — W={fmt(m['W_start_lb'], 0)} lb، کروز {fa(m['cruise_V_kt'])} kt @ {altv} ft، مصرف {fa(m['cruise_ff_gph'])} gph")
    A("")
    A("| مرحله | زمان | مسافت (nm) | سوخت (gal) | جزئیات |")
    A("|:--|:--|:--|:--|:--|")
    A(f"| صعود 0→{altv} ft | {fa(m['climb']['time_min'])} min | {fa(m['climb']['distance_nm'])} | {fa(m['climb']['fuel_gal'])} | Vy میانگین {fa(m['climb']['avg_Vy_kt'])} kt، ROC میانگین {fa(m['climb']['avg_ROC_fpm'])} fpm، توان میانگین {fa(m['climb']['avg_shaft_hp'])} hp |")
    A(f"| کروز | {fa(t['time_h'])} h | {fa(t['cruise_nm'])} | {fa(t['cruise_fuel_gal'])} | {fa(m['cruise_ff_gph'])} gph |")
    A(f"| فرود {altv}→0 ft | {fa(m['descent']['time_min'])} min | {fa(m['descent']['distance_nm'])} | {fa(m['descent']['fuel_gal'])} | ۱۵۰ kt، ۵۰۰ fpm، توان میانگین {fa(m['descent']['avg_shaft_hp'])} hp |")
    A(f"| رزرو | — | — | {fa(t['reserve_gal'])} gal | ۳۰ min + ۱۰٪ |")
    A(f"| **مسیر ۳۰۰ nm: جمع** | **{fa(t['time_h'])} h ({fa(t['time_h_min'][0])}h{fa(t['time_h_min'][1])}m)** | **{fa(t['total_nm'])}** | **{fa(t['total_fuel_gal'])} gal (سوخت مصرفی {fa(t['trip_fuel_gal'])} + رزرو)** | باقیمانده {fa(t['fuel_margin_gal'])} gal |")
    A(f"| **حداکثر برد با رزرو** | **{fa(mr['time_h'])} h** | **{fa(mr['total_nm'])} nm** | ۵۲ gal | کروز {fa(mr['cruise_nm'])} nm + صعود {fa(mr['climb_dist_nm'])} + فرود {fa(mr['descent_dist_nm'])} |")
    A("")
A("> این اعداد خروجی مدل با فرض‌های بالا هستند؛ مبنای عملیاتی نیستند و با تست پروازی واقعی (کارت FT-3/FT-4) باید تأیید شوند.")
A("")
A("## ۹) تست‌های مدل اجراشده — ۲۰۲۶-۱۲-۲۱")
A("")
mt = model_tests
A("اجرا روی `foiley/cozy_mark4.foiley` به‌روزشده (با مکانیزم دستی چرخ دماغه) با همان روش مرجع پولار کالیبره: **بدون کوپلینگ بدنه (`fuses=[]`)** + پچ درگ ثابت "
  "ΔCD=" + fmt(mt["drag_patch_delta_cd"], 4) + " (درگ پوستهای/شکلی Hoerner بدنه+کاور در ۶۰ m/s SL + تودهٔ ۰٫۰۰۴). جرم مدل " +
  fa(mt["model_mass_kg"]) + " kg، CoG " + fa(mt["cog_m"]) + " m.")
A("")
A("| تست | نقطه | نتیجهٔ تازه | خط مبنا | وضعیت |")
A("|:--|:--|:--|:--|:--|")
a2 = mt["t1"]["alpha2"]
A("| T1 (VLM2، ۶۰ m/s، α −۴..۱۴°) | α=۲° | CL " + fa(a2["new_cl"]) + "، CD " + fa(a2["new_cd"]) + "، L/D " + fa(a2["new_ld"]) +
  " | CL " + fa(a2["old_cl"]) + "، CD " + fa(a2["old_cd"]) + "، L/D " + fa(a2["old_ld"]) + " | " +
  fa(mt["t1"]["points_ok"]) + "/۱۰ موفق — **بازتولید دقیق** |")
bn = mt["t9"]["best_new"]; bo = mt["t9"]["best_old"]
A("| T9 (تریم الویتور، ۴۰..۹۵ m/s) | بهترین L/D | " + fmt(bn["LD"], 2) + " در " + fmt(bn["V_ms"], 0) + " m/s | " +
  fmt(bo["LD"], 2) + " در " + fmt(bo["V_ms"], 0) + " m/s | " + fa(mt["t9"]["points_ok"]) + "/۱۲ موفق — بازتولید؛ ۳ نقطهٔ کم‌سرعت طبق محدودیت پولار دوبعدی حذف |")
A("")
A("نقاط ناموفق T9 (همانند قبل): ۴۰ m/s بدون تریم در بازهٔ الویتور، ۴۵ و ۵۰ m/s با نوارهای خارج از پوشش پولار دوبعدی.")
A("")
A("> این‌ها «تست مدل» هستند، نه تست پروازی. تست‌های خام با `.foiley` کوپل‌شدهٔ فیوز (که CLα را دو برابر و درگ را حذف می‌کند) استفاده نشدند.")
A("")
A("## ۱۰) کارت‌های تست پروازی واقعی — **اجرا نشده**")
A("")
A("| کارت | عنوان | روش | معیار پذیرش | وضعیت |")
A("|:--|:--|:--|:--|:--|")
for c in profile["flight_test_cards"]:
    A(f"| {c['id']} | {c['title']} | {c['method']} | {c['acceptance']} | ❌ اجرا نشده |")
A("")
A("## ۱۱) باقیمانده‌ها و دروازه‌های باز")
A("")
for g_ in profile["open_gates"]:
    A(f"- {g_}")
A("")
(ROOT / "FLIGHT_PROFILE_FA.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("written flight_test_db/flight_profile.json + FLIGHT_PROFILE_FA.md")
print("missions:", json.dumps(missions, ensure_ascii=False)[:400])
