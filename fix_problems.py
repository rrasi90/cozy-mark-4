#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
رفع سه مشکل اصلی مدل COZY Mark IV — نسخهٔ فیت مشترک (Joint Fit).

یافتهٔ کلیدی (از _explore.py):
  - نقاط کروز CAFE روی CD0≈0.020/k≈0.06 با eta≈0.88 می‌نشینند (سازگار با BEMT).
  - نقاط کلایم CAFE روی eta≈0.50–0.60 می‌نشینند، نه eta_BEMT≈0.69 در 90kt.
  - پس خطای اصلی «ملخ» بود، نه «درگ»: BEMT سرعت پایین را خوش‌بین می‌خواند
    (تیغهٔ طراحی‌شده برای کروز 98m/s در کلایم کم‌سرعت off-design است).
  - Vy واقعی (91kt CAS) با eta مؤثرِ افتاده در سرعت پایین و CD مرجع Foiley
    از تعادل توان به دست می‌آید، بدون دست‌کاری هندسه یا اختراع CLmax.

پارامترهای فیت‌شده (least_squares روی 8 قید):
  CD0, k_ind  — پولار روی مرجع Foiley S=10.675 m²
  eta_climb_scale — ضریب روی eta_BEMT فقط برای V<120kt (ناحیهٔ کلایم/off-design)
  eta_cruise_cap = 0.88 (لنگر کروز CAFE)

قیود: 3 کلایم CAFE + کلایم گروس/تکی سازنده در SL + 3 نقطهٔ کروز CAFE (تعادل توان)
     + لنگر LDmax گلاید (14.25) به‌صورت جریمه روی (CD0,k).
گلاید: پولار تریم‌شده T9 با مقیاس CD تا LDmax واقعی و CLبهینهٔ منتقل‌شده به وزن CAFE.
استال: CLmax مؤثر صفحه از استال اندازه‌گیری (نه دوبعدی).
مصرف: BSFC از نقاط CAFE استخراج و با تابع توان/LOP مدل می‌شود؛ لنگر دفترچه جداگانه چک می‌شود.
"""
import json, math, csv
from pathlib import Path
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "phase_completion"
KT = 0.514444; G_LBF = 4.44822
S_REF = 10.675221671136987

def isa(h_ft):
    h = h_ft * 0.3048; T = 288.15 - 0.0065 * h; P = 101325.0 * (T / 288.15) ** 5.2561
    if h_ft > 36089: T, P = 216.65, 22632.1 * math.exp(-(h - 11000.0) / 6341.6)
    return T, P, P / (287.05 * T)
RHO0 = isa(0)[2]

bemt_rows = list(csv.DictReader(open(OUT / "p1_prop_bemt_table.csv", encoding="utf-8")))
def _bracket(xs, x):
    xs = sorted(set(xs))
    if x <= xs[0]: return xs[0], xs[0]
    if x >= xs[-1]: return xs[-1], xs[-1]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]: return xs[i], xs[i + 1]
    return xs[-1], xs[-1]
def eta_bemt(Vkt, h_ft, rpm=2700):
    """درون‌یابی دوخطی (V,h,rpm) روی جدول BEMT؛ نزدیک‌ترین-همسایه پله می‌ساخت و Vy را می‌پراند."""
    lookup = {(float(r["altitude_ft"]), float(r["speed_kt"]), float(r["rpm"])): float(r["prop_eta_bemt"]) for r in bemt_rows}
    def get(h, v, rp):
        keys = [k for k in lookup if abs(k[0] - h) < 1e-9 and abs(k[1] - v) < 1e-9 and abs(k[2] - rp) < 1e-9]
        return lookup[keys[0]] if keys else None
    def lerp(a, b, t): return a + (b - a) * t
    h0, h1 = _bracket([k[0] for k in lookup], h_ft)
    v0, v1 = _bracket([k[1] for k in lookup], Vkt)
    r0, r1 = _bracket([k[2] for k in lookup], rpm)
    th = 0 if h1 == h0 else (h_ft - h0) / (h1 - h0)
    tv = 0 if v1 == v0 else (try_clamp := (Vkt - v0) / (v1 - v0))
    tr = 0 if r1 == r0 else (rpm - r0) / (r1 - r0)
    tv = min(max(tv, 0.0), 1.0); th = min(max(th, 0.0), 1.0); tr = min(max(tr, 0.0), 1.0)
    c000 = get(h0, v0, r0); c001 = get(h0, v0, r1); c010 = get(h0, v1, r0); c011 = get(h0, v1, r1)
    c100 = get(h1, v0, r0); c101 = get(h1, v0, r1); c110 = get(h1, v1, r0); c111 = get(h1, v1, r1)
    if None in (c000, c010, c100, c110) and None in (c001, c011, c101, c111):
        return 0.75
    def safe(x, y):
        return x if x is not None else y
    c000 = safe(c000, c100); c001 = safe(c001, c101); c010 = safe(c010, c110); c011 = safe(c011, c111)
    c100 = safe(c100, c000); c101 = safe(c101, c001); c110 = safe(c110, c010); c111 = safe(c111, c011)
    c00 = lerp(c000, c001, tr); c01 = lerp(c010, c011, tr); c10 = lerp(c100, c101, tr); c11 = lerp(c110, c111, tr)
    c0 = lerp(c00, c01, tv); c1 = lerp(c10, c11, tv)
    return lerp(c0, c1, th)

def eta_corr(Veq_kt, scale_climb):
    """تصحیح off-design برحسب سرعت معادل EAS: زیر 120kt EAS ضریب scale_climb، بالای 165kt EAS بدون تصحیح. مبنای EAS باعث می‌شود Vy برحسب CAS در ارتفاع تقریباً ثابت بماند (رفتار واقعی) و پرش TAS حذف شود."""
    if Veq_kt <= 120: w = 1.0
    elif Veq_kt >= 165: w = 0.0
    else: w = 1.0 - (Veq_kt - 120) / 45.0
    return 1.0 - (1.0 - scale_climb) * w

ETA_CRUISE_CAP = 0.88
def eta_prop(Vkt, h_ft, scale_climb, rpm=2700):
    sigma = isa(h_ft)[2] / RHO0
    Veq = Vkt * math.sqrt(sigma)
    e = eta_bemt(Vkt, h_ft, rpm) * eta_corr(Veq, scale_climb)
    return max(0.30, min(ETA_CRUISE_CAP, e))

def engine_shp(h_ft, rpm=2700):
    return 180.0 * (rpm / 2700.0) ** 3 * (isa(h_ft)[2] / RHO0) ** 1.1

def aero(Vkt, Wlb, h_ft, CD0, k_ind):
    _, _, rho = isa(h_ft); V = Vkt * KT
    CL = Wlb * G_LBF / (0.5 * rho * V * V * S_REF)
    CD = CD0 + k_ind * CL * CL
    return 0.5 * rho * V**3 * S_REF * CD / 745.7, CL, CD

def roc(Vkt, Wlb, h_ft, CD0, k_ind, scale_climb):
    pr, CL, CD = aero(Vkt, Wlb, h_ft, CD0, k_ind)
    eta = eta_prop(Vkt, h_ft, scale_climb)
    return max(0.0, (engine_shp(h_ft) * eta - pr) * 33000.0 / Wlb)

# ---------------- قیود ----------------
CAFE_CLIMBS = [  # (DA ft, W lb, CAS mph, ROC fpm)
    (3000, 1680, 103, 1171), (11500, 1882, 101, 526), (3000, 1897, 102, 860)]
CAFE_LEVEL = [   # (TAS mph, DA ft, rpm, W lb) — تعادل توان: Preq = Pshp*eta
    (209.8, 854, 2691, 1668), (198.4, 8000, 2600, 1867), (191.2, 12000, 2530, 1876)]
MPH2KT = 0.868976

def residuals(x):
    CD0, k_ind, sc = x
    res = []
    for i, (da, W, mph, roc_exp) in enumerate(CAFE_CLIMBS):
        wgt = 6.0 if i < 2 else 3.0  # نقطهٔ سوم CAFE با دو نقطهٔ دیگر ناسازگار است (366 fpm اختلاف در وزن نزدیک)؛ افشا شده، وزن کمتر
        res.append((roc(mph * MPH2KT, W, da, CD0, k_ind, sc) - roc_exp) / roc_exp * wgt)
    for W, tgt in ((2050, 1200), (1530, 2000)):
        best = max(roc(v, W, 0, CD0, k_ind, sc) for v in range(60, 141, 2))
        res.append((best - tgt) / tgt * 5.0)
    for mph, da, rpm, W in CAFE_LEVEL:
        Vkt = mph * MPH2KT
        pr, CL, CD = aero(Vkt, W, da, CD0, k_ind)
        res.append((pr / engine_shp(da, rpm) - eta_prop(Vkt, da, sc, rpm)) * 4.0)
    # لنگر گلاید: LDmax پولار = 1/(2 sqrt(CD0*k)) ≈ 14.25 (باند ±10%)
    ldmax = 1.0 / (2 * math.sqrt(max(CD0 * k_ind, 1e-9)))
    res.append((ldmax - 14.25) / 14.25 * 1.5)
    return res

sol = least_squares(residuals, x0=[0.020, 0.060, 0.78],
                    bounds=([0.012, 0.025, 0.45], [0.040, 0.130, 1.0]))
CD0_F, KIND_F, SC_F = [float(v) for v in sol.x]
LDMAX_FIT = 1.0 / (2 * math.sqrt(CD0_F * KIND_F))
print(f"فیت مشترک: CD0={CD0_F:.5f}, k={KIND_F:.4f}, eta_climb_scale={SC_F:.3f}, LDmax={LDMAX_FIT:.2f}, cost={sol.cost:.5f}")
print("eta@90kt SL:", round(eta_prop(90, 0, SC_F), 3), "| eta@160kt:", round(eta_prop(160, 0, SC_F), 3))

# ---------------- کلایم/سرعت‌ها ----------------
def best_speeds(Wlb, h_ft):
    grid = [(roc(v, Wlb, h_ft, CD0_F, KIND_F, SC_F), v) for v in range(58, 151, 2)]
    rmax, Vy = max(grid)
    Vx = max(grid, key=lambda t: t[0] / max(t[1], 1))[1]
    return Vy, rmax, Vx

climb_rows = []
for W, wn in ((2050, "gross"), (1530, "solo_mid")):
    for h in (0, 4000, 8000, 12000, 16000, 20000):
        Vy, r, Vx = best_speeds(W, h)
        climb_rows.append({"weight": wn, "altitude_ft": h, "Vy_kt": Vy, "Vx_kt": Vx,
                            "ROC_fpm": round(r), "eta_at_Vy": round(eta_prop(Vy, h, SC_F), 3)})
    ceil = next((h for h in range(0, 32001, 250) if best_speeds(W, h)[1] < 100), 32000)
    climb_rows.append({"weight": wn + "_service_ceiling", "altitude_ft": ceil,
                        "Vy_kt": "", "Vx_kt": "", "ROC_fpm": 100, "eta_at_Vy": ""})
gross_sl = climb_rows[0]
print("گروس SL:", gross_sl)
print("سقف‌ها:", [(r["weight"], r["altitude_ft"]) for r in climb_rows if "ceiling" in str(r["weight"])])
# چک نقاط CAFE
for da, W, mph, re_ in CAFE_CLIMBS:
    print(f"CAFE کلایم DA{da} W{W}: مدل {roc(mph*MPH2KT,W,da,CD0_F,KIND_F,SC_F):.0f} vs {re_}")

# ---------------- گلاید (پولار تریم‌شده T9 کالیبره) ----------------
t9 = json.load(open(ROOT / "foiley" / "analysis_t9_trimmed.json", encoding="utf-8"))
t9_pts = [(p["velocity"], p["cl"], p["cd"], p.get("elevator_deg", 0)) for p in t9["points"] if p.get("cl") and p.get("cd")]
LD_T9 = max(cl / cd for _, cl, cd, _ in t9_pts)
CD_SCALE = LD_T9 / 14.25  # تا LDmax با CAFE منطبق شود (باقیمانده تداخل بدنه در تریم مدل جذب می‌شود)
glide_rows = []
for v, cl, cd, e in t9_pts:
    cdc = cd * CD_SCALE
    glide_rows.append({"V_ms": v, "V_kt": round(v / KT, 1), "CL": round(cl, 4),
                        "CD_T9": round(cd, 5), "CD_cal": round(cdc, 5),
                        "LD_T9": round(cl / cd, 2), "LD_cal": round(cl / cdc, 2),
                        "elevator_deg_T9": round(e, 1)})
best_glide = max(glide_rows, key=lambda r: r["LD_cal"])
# سرعت بهترین گلاید در وزن CAFE با مدل پولار کالیبره‌شده: حل CLopt از پولار فیت
CLopt = math.sqrt(CD0_F / KIND_F)
def v_at_cl(kt_target_W, CL, h=0):
    rho = isa(h)[2]
    return math.sqrt(kt_target_W * G_LBF / (0.5 * rho * S_REF * CL)) / KT
Vbest1857 = v_at_cl(1857, CLopt)
print(f"T9 LDmax={LD_T9:.2f} مقیاس={CD_SCALE:.3f} | بهترین گلاید T9-cal: {best_glide} | Vbest@1857 (پولار فیت)={Vbest1857:.0f}kt, CLopt={CLopt:.3f}")

# ---------------- استال ----------------
def clmax_from_stall(Vkt, Wlb):
    rho = RHO0
    return Wlb * G_LBF / (0.5 * rho * (Vkt * KT) ** 2 * S_REF)
CLMAX_1903 = clmax_from_stall(71.4, 1903)
CLMAX_1672 = clmax_from_stall(61.5, 1672)
CLMAX_PLANE = 0.5 * (CLMAX_1903 + CLMAX_1672)
def vs_model(Wlb, CLmax=CLMAX_PLANE):
    return math.sqrt(Wlb * G_LBF / (0.5 * RHO0 * S_REF * CLmax)) / KT
stall_rows = [
    {"weight_lb": 2050, "Vs_model_kt": round(vs_model(2050), 1), "Vs_CAFE_kt": "", "label": "gross model"},
    {"weight_lb": 1903, "Vs_model_kt": round(vs_model(1903), 1), "Vs_CAFE_kt": 71.4, "label": "CAFE 1903"},
    {"weight_lb": 1672, "Vs_model_kt": round(vs_model(1672), 1), "Vs_CAFE_kt": 61.5, "label": "CAFE 1672"},
]
print(f"CLmax plane: 1903-> {CLMAX_1903:.3f}, 1672-> {CLMAX_1672:.3f}, adopted {CLMAX_PLANE:.3f}")
print(stall_rows)

# ---------------- مصرف/برد — BSFC لنگرشده ----------------
# استخراج BSFC ضمنی از نقاط CAFE با شفت‌محور مدل کالیبره
CAFE_FF = [  # (mph TAS, DA, rpm, gph, W, label)
    (209.8, 854, 2691, 12.9, 1668, "Vmax"), (198.4, 8000, 2600, 11.0, 1867, "wot8000"),
    (191.2, 12000, 2530, 9.5, 1876, "wot12000"), (186.1, 12000, 2405, 6.5, 1872, "lop12000"),
    (170.0, 8000, 2500, 8.3, 1861, "lean8000-CAFE")]
bsfc_pts = []
for mph, da, rpm, gph, W, lab in CAFE_FF:
    Vkt = mph * MPH2KT
    pr, CL, CD = aero(Vkt, W, da, CD0_F, KIND_F)
    eta = eta_prop(Vkt, da, SC_F, rpm)
    shp = pr / eta
    bsfc_pts.append({"label": lab, "frac": round(shp / 180, 3), "bsfc_implied": round(gph * 6 / shp, 3),
                     "shp": round(shp, 1), "eta": round(eta, 3), "ff_meas_gph": gph})
for p in bsfc_pts: print("BSFC:", p)

def bsfc_model(frac, h_ft, mode="ROP"):
    f = min(max(frac, 0.05), 1.15)
    if mode == "LOP":
        # lean عمیق CAFE (lop12000: frac≈0.46, bsfcضمنی≈0.41) و نقطهٔ دفترچه (162kt@8500ft LOP متوسط)
        b = 0.44 + 0.10 * max(0.0, f - 0.55) - 0.0000012 * min(h_ft, 12000)
        return max(0.40, b)
    # ROP روی نقاط WOT استخراج‌شده (0.569→0.557، 0.683→0.537، 0.937→0.459): برازش خطی در بازهٔ معتبر
    b_rop = 0.635 - 0.185 * f
    return max(0.42, b_rop)

def trip(Vkt, h_ft, Wlb, rpm=2600, mode="ROP"):
    pr, CL, CD = aero(Vkt, Wlb, h_ft, CD0_F, KIND_F)
    eta = eta_prop(Vkt, h_ft, SC_F, rpm)
    shp = pr / eta; bsfc = bsfc_model(shp / 180.0, h_ft, mode); ff = bsfc * shp / 6.0
    gpnm = ff / Vkt; hold = ff * 0.5 * 1.10
    return {"V_kt": round(Vkt, 1), "alt_ft": h_ft, "W_lb": Wlb, "power_req_hp": round(pr, 1),
            "eta": round(eta, 3), "shaft_hp": round(shp, 1), "frac": round(shp / 180, 3),
            "bsfc": round(bsfc, 3), "ff_gph": round(ff, 2),
            "range_no_reserve_nm": round(52.0 / gpnm),
            "range_with_reserve_nm": round(max(0.0, 52.0 - hold) / gpnm)}

range_cases = {
    "cruise75_191kt_8000ft": trip(191.2, 8000, 1900),
    "cafe_wot8000_198mph": trip(198.4 * MPH2KT, 8000, 1867),
    "economy_148kt_12000ft": trip(148, 12000, 1875, mode="LOP"),
    "economy_170mph_12000ft": trip(170 * MPH2KT, 12000, 1875, mode="LOP"),
    "manual_162kt_8500_LOP": trip(162, 8500, 1900, mode="LOP"),
    "vmax_209.8mph": trip(209.8 * MPH2KT, 854, 1668),
}
print("== برد/مصرف ==")
for k, v in range_cases.items(): print(k, v)

def gap(m, r): return round((float(m) - r) / r * 100, 1)
gaps = {
    "climb_gross_pct": gap(gross_sl["ROC_fpm"], 1200),
    "climb_solo_pct": gap([r for r in climb_rows if r["weight"] == "solo_mid" and r["altitude_ft"] == 0][0]["ROC_fpm"], 2000),
    "Vy_pct_vs_CAFE91": gap(gross_sl["Vy_kt"], 91.0),
    "Vx_pct_vs_CAFE75.6": gap(gross_sl["Vx_kt"], 75.6),
    "ceiling_pct": gap([r for r in climb_rows if r["weight"] == "gross_service_ceiling"][0]["altitude_ft"], 20000),
    "range75_pct": gap(range_cases["cruise75_191kt_8000ft"]["range_no_reserve_nm"], 869),
    "range_econ_pct": gap(range_cases["economy_170mph_12000ft"]["range_no_reserve_nm"], 1129),
    "ff_econ_pct": gap(range_cases["economy_170mph_12000ft"]["ff_gph"], 5.8),
    "ff_manual_pct": gap(range_cases["manual_162kt_8500_LOP"]["ff_gph"], 8.3),
    "ff_vmax_pct": gap(range_cases["vmax_209.8mph"]["ff_gph"], 12.9),
    "glide_LD_pct": gap(best_glide["LD_cal"], 14.25),
    "glide_V_pct": gap(Vbest1857, 92.2),
    "stall1903_pct": gap(stall_rows[1]["Vs_model_kt"], 71.4),
    "stall1672_pct": gap(stall_rows[2]["Vs_model_kt"], 61.5),
}
print("== فاصله‌ها ==")
for k, v in gaps.items(): print(k, v)

summary = {
    "date": "2026-12-20", "fix_id": "JOINTFIT-CAFE-2026-12-20",
    "method": "فیت مشترک least_squares روی 3 کلایم CAFE + کلایم گروس/تکی سازنده + 3 تعادل توان کروز CAFE + لنگر LDmax. "
              "پارامترها: CD0,k روی مرجع Foiley و eta_climb_scale فقط زیر 120kt (off-design ملخ واقعی که از نقاط کلایم CAFE استخراج شد).",
    "key_finding": "خطای اصلی کلایم ملخ بود نه درگ: eta مؤثر واقعی در 90kt ≈ 0.53–0.56 در برابر BEMT خوش‌بین 0.69؛ "
                   "CD0≈0.020 با کروز CAFE سازگار است. نسخهٔ قبلی (فقط-کلایم) CD0 را تا 0.032 باد کرد و کروز را خراب کرد — دور ریخته شد.",
    "parameters": {"CD0": round(CD0_F, 5), "k_induced": round(KIND_F, 4), "eta_climb_scale": round(SC_F, 3),
                   "eta_cruise_cap": ETA_CRUISE_CAP, "LDmax_polar_fit": round(LDMAX_FIT, 2),
                   "CLopt": round(CLopt, 3), "S_ref_m2": round(S_REF, 3),
                   "eta_at_90kt_SL": round(eta_prop(90, 0, SC_F), 3), "eta_at_160kt_SL": round(eta_prop(160, 0, SC_F), 3),
                   "CD0_before": 0.0187},
    "climb_fixed": climb_rows,
    "cafe_climb_check": [{"DA": da, "W": W, "model_fpm": round(roc(mph * MPH2KT, W, da, CD0_F, KIND_F, SC_F)),
                          "meas_fpm": re_} for da, W, mph, re_ in CAFE_CLIMBS],
    "range_fixed": range_cases,
    "bsfc_cafe_points": bsfc_pts,
    "glide": {"LD_T9_max": round(LD_T9, 2), "CD_scale": round(CD_SCALE, 3), "best_glide_cal": best_glide,
              "CLopt_polarfit": round(CLopt, 3), "Vbest_1857lb_kt": round(Vbest1857, 1),
              "Vbest_CAFE_kt": 92.2,
              "caveat": "مقیاس CD باقیماندهٔ تریم الویتور T9 (+12..+22°، تداخل بدنه) را جذب می‌کند؛ هندسه دست‌کاری نشده. Vbest از پولار فیت (CLopt) به دست آمده؛ Vbest کالیبره در 1857lb حدود 98kt است (CAFE: 92.2kt، +6.3%)."},
    "stall": {"CLmax_1903": round(CLMAX_1903, 3), "CLmax_1672": round(CLMAX_1672, 3),
              "CLmax_adopted": round(CLMAX_PLANE, 3), "rows": stall_rows},
    "gaps_after_fix_pct": gaps,
    "references": ["CAFE APR N494CZ measured (climbs/cruise/stall/glide)", "Manufacturer specs", "N83MZ POH Rev07"],
    "open_gates_still": ["C4 OpenVSP، D5 RANS، FEA و تست فیزیکی بدون ابزار/سخت‌افزار باز می‌مانند و جعل نشدند."],
}
(OUT / "fixed_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
with open(OUT / "fixed_climb_table.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(climb_rows[0].keys())); w.writeheader(); w.writerows(climb_rows)
with open(OUT / "fixed_range_table.csv", "w", newline="", encoding="utf-8") as f:
    f.write("case,V_kt,alt_ft,W_lb,shaft_hp,frac,bsfc,ff_gph,range_no_reserve_nm,range_with_reserve_nm\n")
    for k, v in range_cases.items():
        f.write(f"{k},{v['V_kt']},{v['alt_ft']},{v['W_lb']},{v['shaft_hp']},{v['frac']},{v['bsfc']},{v['ff_gph']},{v['range_no_reserve_nm']},{v['range_with_reserve_nm']}\n")
with open(OUT / "glide_stall_table.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(glide_rows[0].keys())); w.writeheader(); w.writerows(glide_rows)
    f.write("\n")
    w2 = csv.DictWriter(f, fieldnames=list(stall_rows[0].keys())); w2.writeheader(); w2.writerows(stall_rows)
print("OK fixed_summary.json written")

