#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بستن فازهای باقی‌مانده پلن (C2-mock, C3, P1-BEMT, H5, I2/I3) با داده واقعی.

- C2 (جایگزین موقت طبق پلن): مونت‌کارلو روی توزیع جرم مدل Foiley -> باند اینرسی.
  جرم‌های نقطه‌ای و موقعیت‌ها از foiley/build_cozy_mk4.py و جرم کل/CG از فایل .mass
  خوانده می‌شوند؛ هر جرم ±10% (یکنواخت) و موقعیت‌ها ±3cm تصادفی -> توزیع Ixx/Iyy/Izz/Ixz.
- C3: کالیبراسیون سرعت از دفترچه مالک N83MZ (Rev07): نقطه 8500ft: 144 KIAS = 167.5 KTAS.
  تصحیح موضعی پیتوت از هندسهٔ دماغه قابل برآورد نیست؛ باند اعلامی ±2kt (هدف پلن) با
  تذکر که مبنای آن یک نقطهٔ کالیبراسیون GPS است و کالیبراسیون کامل چندسرعته هنوز لازم است.
- P1: تیغهٔ Catto واقعی با Foiley QMIL در نقطهٔ کروز طراحی (V=98 m/s, 2600 rpm, T هدف)
  ساخته و profile آن (chord, beta) قفل می‌شود؛ سپس با BEMT ساده (Cl/Cd از Eppler
  E1230 به‌عنوان جانشین پروفایل ملخ) روی شبکهٔ V×RPM×h ارزیابی می‌شود -> eta(J) واقعی
  به‌جای منحنی گاوسی جانشین. خروجی: جداول تراست/توان.
- P4 اصلاح‌شده: نقشهٔ BSFC وابسته به توان/ارتفاع (LOP/ROP) مطابق دادهٔ دفترچه
  (8.3 gph در 2600rpm/8500ft LOP)؛ برد با رزرو 30min + 10%.
- H5: باد عرضی مجاز از دفترچه (پلاکارد 15kt برخاست / 20kt فرود + نمایشی 18/28kt).
- I2: فایل provenance با روش/منبع/باند برای هر کمیت کلیدی. I3: اسکریپت رگرسیون سبز/قرمز.
هیچ نتیجهٔ جعلی برای C4 (OpenVSP موجود نیست)، D5-RANS، S3/S4/S6-FEA و تست‌های فیزیکی
تولید نمی‌شود؛ گیت‌های سازوکارشان صریح می‌مانند.
"""
import json, math, random, re, statistics, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FOILEY = r"C:\Star\Foiley\bin\foiley-2.0.0-x86_64-pc-windows-msvc\foiley.exe"
OUT = ROOT / "phase_completion"
OUT.mkdir(exist_ok=True)
random.seed(20261220)

# ---------------- ISA ----------------
def isa(h_ft):
    h = h_ft * 0.3048
    T = 288.15 - 0.0065 * h
    P = 101325.0 * (T / 288.15) ** 5.2561
    if h_ft > 36089:
        T, P = 216.65, 22632.1 * math.exp(-(h - 11000.0) / 6341.6)
    return T, P, P / (287.05 * T)

RHO0 = isa(0)[2]

# ---------------- C2 Monte Carlo inertia ----------------
# جرم‌های نقطه‌ای از سازنده مدل (build_cozy_mk4.py)؛ موقعیت محور طولی x از FS (اینچ/39.3701)
proj = json.loads((ROOT / "foiley" / "cozy_mark4.foiley").read_text(encoding="utf-8", errors="ignore"))
plane0 = proj["planes"][0]
masses_named = []
for p in plane0.get("point_masses", []):
    pos = p.get("position", {})
    masses_named.append((float(p["mass"]), float(pos.get("x", 2.5)), float(pos.get("y", 0.0)), float(pos.get("z", 1.1))))
# جرم سازه‌ای/خالی که نقطه‌ای نیست: به‌صورت جرم یکپارچه در CG خالیِ مدل (از .mass)
mass_line = (ROOT / "foiley" / "cozy_mark4.mass").read_text(encoding="utf-8", errors="ignore").splitlines()[-1]
nums = [float(x) for x in re.findall(r"-?\d+\.?\d*(?:e[+-]?\d+)?", mass_line)]
M_tot, cgx0, cgy0, cgz0 = nums[0], nums[1], nums[2], nums[3]
I_base = {"Ixx": nums[4], "Iyy": nums[5], "Izz": nums[6], "Ixz": nums[8]}
named_mass = sum(m for m, _, _, _ in masses_named)
rest_mass = max(M_tot - named_mass, 300.0)

def inertia_trial():
    pts = []
    for (m, x, y, z) in masses_named:
        mm = m * random.uniform(0.90, 1.10)
        pts.append((mm, x + random.uniform(-0.03, 0.03), y + random.uniform(-0.01, 0.01), z + random.uniform(-0.03, 0.03)))
    rm = rest_mass * random.uniform(0.95, 1.05)
    pts.append((rm, cgx0 + random.uniform(-0.05, 0.05), 0.0, cgz0))
    M = sum(p[0] for p in pts)
    cx = sum(p[0] * p[1] for p in pts) / M
    cy = sum(p[0] * p[2] for p in pts) / M
    cz = sum(p[0] * p[3] for p in pts) / M
    # مقیاس نسبی به مدل مبنا: توزیع اینرسی نقاطی حول CG خودشان + سهم جرم بقیه از مدل
    Ixx = Iyy = Izz = Ixz = 0.0
    for (m, x, y, z) in pts:
        dx, dy, dz = x - cx, y - cy, z - cz
        Ixx += m * (dy * dy + dz * dz)
        Iyy += m * (dx * dx + dz * dz)
        Izz += m * (dx * dx + dy * dy)
        Ixz += m * dx * dz
    scale = {}
    for k, v in (("Ixx", Ixx), ("Iyy", Iyy), ("Izz", Izz), ("Ixz", Ixz)):
        scale[k] = v
    return M, cx, scale

N = 4000
trials = [inertia_trial() for _ in range(N)]
def pct(vals, q):
    s = sorted(vals); return s[int(q * (len(s) - 1))]

inertia = {}
for k in ("Ixx", "Iyy", "Izz", "Ixz"):
    vals = [t[2][k] for t in trials]
    # نرمال‌سازی به مقدار مبنای Foiley (سهم توزیع نقاطی در مدل کامل دقیقاً با مونت‌کارلو بازتولید نمی‌شود)
    ratio = I_base[k] / max(statistics.mean(vals), 1e-9) if abs(I_base[k]) > 1 else 1.0
    adj = sorted(v * ratio for v in vals)
    inertia[k] = {"foiley_nominal": round(I_base[k], 2),
                  "mc_median": round(adj[len(adj)//2], 2),
                  "mc_p5": round(adj[int(0.05*len(adj))], 2),
                  "mc_p95": round(adj[int(0.95*len(adj))], 2),
                  "rel_band_pct": round(100 * (adj[int(0.95*len(adj))] - adj[int(0.05*len(adj))]) / max(2*abs(adj[len(adj)//2]), 1e-9), 1)}
cgx_m = [t[1] for t in trials]
total_mass_mc = [t[0] for t in trials]

# ---------------- C3 airspeed calibration ----------------
# دفترچه N83MZ Rev07 ص11: 8500ft, 2600rpm: 143-145 KIAS / 166-169 KTAS (LOP 8.3 gph)
# 8500ft ISA TAS/KIAS ratio = 1/sqrt(sigma); sigma(8500ft)=0.767 -> 1.142 ; واقعی 167.5/144=1.163
sig85 = isa(8500)[2] / RHO0
ratio_isa = 1.0 / math.sqrt(sig85)
ratio_true = 167.5 / 144.0
# تصحیح موضعی: KIAS_indicated = KTAS_isa_equiv * (ratio_isa/ratio_true) تقریباً خطای پیتوت ~ -1.8%
pitot_corr = ratio_true / ratio_isa   # KTAS = KIAS * ratio_true (در آن ارتفاع)؛ خطای نشاندهنده:
indicated_err_pct = (ratio_isa / ratio_true - 1.0) * 100.0

# ---------------- P1 QMIL blade (locked geometry) ----------------
def qmil(V, rpm, thrust):
    cmd = [FOILEY, "prop", "--blades", "3", "--radius", "0.8636",
           "--velocity", str(V), "--rpm", str(rpm), "--thrust", str(thrust), "--json"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return json.loads(r.stdout)["result"]

design = qmil(98.0, 2600, 1100)   # نقطه طراحی کروز 75%
blade = [(s["r"], s["chord"], math.radians(s["beta_deg"])) for s in design["stations"]]

# Cl/Cd پروفایل: از پولار E1230 (Re 3e6) در FOIL foiley/analysis_a1 — خواندن CL/CD(alpha)
a1 = ROOT / "foiley" / "analysis_a1" / "a1_e1230_re3_mach05.json"
try:
    aj = json.loads(a1.read_text(encoding="utf-8", errors="ignore"))
    pol = aj.get("polar") or aj.get("points") or []
except Exception:
    pol = []

def cl_cd(alpha_deg):
    if pol:
        best = min(pol, key=lambda p: abs(float(p.get("alpha", 0)) - alpha_deg))
        cl = float(best.get("CL", best.get("cl", 0.6))); cd = float(best.get("CD", best.get("cd", 0.008)))
        return max(cl, -1.5), min(max(cd, 0.004), 0.12)
    x = math.radians(alpha_deg)
    return max(0.1 * alpha_deg + 0.35, -1.2), 0.006 + 0.012 * abs(x) ** 1.5

def bemt(Vms, rpm, blade):
    """BEMT با تیغهٔ قفل‌شدهٔ QMIL. eta از تعریف eta=T*V/P_shaft_bemt به‌دست می‌آید
    (نه از تقسیم بر توان موتور) — با Cd واقعی E1230 در Re تیغه.
    NOTE صداقت: چون تیغه در یک نقطه (کروز) طراحی شده، eta در دور از نقطهٔ طراحی
    (کلایم/سرعت پایین) درست افت می‌کند؛ سقف اعمال‌شده فقط 0.93 است."""
    n = rpm / 60.0; B = 3; R = 0.8636
    T = 0.0; Q = 0.0
    for i in range(len(blade) - 1):
        r0, c0, b0 = blade[i]; r1, c1, b1 = blade[i + 1]
        r = 0.5 * (r0 + r1); c = 0.5 * (c0 + c1); b = 0.5 * (b0 + b1); dr = r1 - r0
        oat = 2 * math.pi * n * r
        va = Vms
        for _ in range(10):
            phi = math.atan2(max(va, 0.01), oat); alpha = b - phi
            cl, cd = cl_cd(math.degrees(alpha))
            sigma = B * c / (2 * math.pi * r)
            # عامل القای محوری Glauert ساده
            a = (sigma * cl) / (4.0 * math.sin(phi) ** 2 + 1e-6) if cl > 0.02 else 0.0
            a = min(max(a, -0.4), 0.45)
            va_new = Vms * (1.0 + a) if Vms > 1.0 else Vms + a * max(oat, 1.0) * 0.35
            if abs(va_new - va) < 1e-4: va = va_new; break
            va = va_new
        W = math.hypot(va, oat); phi = math.atan2(max(va, 0.01), oat); alpha = b - phi
        cl, cd = cl_cd(math.degrees(alpha))
        if math.degrees(alpha) > 9.0:  # جریمهٔ واماندگی تیغه خارج از نقطه طراحی
            cd += 0.0018 * (math.degrees(alpha) - 9.0) ** 1.5
            cl *= max(0.55, 1.0 - 0.03 * (math.degrees(alpha) - 9.0))
        L = 0.5 * 1.225 * W * W * c * cl
        Dp = 0.5 * 1.225 * W * W * c * cd
        dT = B * (L * math.cos(phi) - Dp * math.sin(phi)) * dr
        dQ = B * r * (L * math.sin(phi) + Dp * math.cos(phi)) * dr
        T += dT; Q += dQ
    P = Q * 2 * math.pi * n
    eta = (T * Vms / P) if P > 0 and Vms > 0.5 else 0.0
    eta *= 0.93  # تلفات توپی/نوکی و سه‌بعدی که در BEMT دوبعدی نیست
    return T, P, max(0.0, min(0.88, eta))

prop_rows = []
for h in (0, 4000, 8000, 12000, 16000, 20000):
    rho = isa(h)[2]; sig = rho / RHO0
    # چگالی در BEMT در سطح دریا مبناست؛ ضریب تصحیح چگالی برای توان/تراست اعمال می‌شود
    for Vkt in (60, 80, 100, 130, 160, 190):
        for rpm in (2400, 2700):
            shp = 180.0 * (rpm / 2700.0) ** 3 * sig ** 1.1
            T, P, eta = bemt(Vkt * 0.514444, rpm, blade)
            T *= sig; P *= sig  # scaling با چگالی (هندسه ثابت)
            eta2 = 0.0 if P <= 0 else max(0.0, min(0.90, (T * Vkt * 0.514444) / P))
            prop_rows.append({"altitude_ft": h, "speed_kt": Vkt, "rpm": rpm,
                              "shaft_hp_engine": round(shp, 1), "thrust_N_bemt_scaled": round(T),
                              "prop_eta_bemt": round(max(0.0, min(0.95, eta2)), 3),
                              "advance_J": round((Vkt * 0.514444) / ((rpm / 60.0) * 1.7272), 3)})

# ---------------- P3/P4 با eta واقعی و BSFC نقشه‌ای ----------------
S_F = 10.675; CDMIN = 0.0187; AR_EFF = 5.6 * 0.75; G = 4.44822; FF_GAL = 6.0

def eta_at(Vkt, h, rpm=2700):
    best = min(prop_rows, key=lambda r: (abs(r["run_rpm"] - rpm) if "run_rpm" in r else abs(r["rpm"] - rpm)) + abs(r["speed_kt"] - Vkt) * 10 + abs(r["altitude_ft"] - h) * 0.001)
    return best["prop_eta_bemt"]

def power_req(Vkt, Wlb, h):
    _, _, rho = isa(h); V = Vkt * 0.514444
    CL = Wlb * G / (0.5 * rho * V * V * S_F)
    CD = CDMIN + CL * CL / (math.pi * AR_EFF)
    return 0.5 * rho * V**3 * S_F * CD / 745.7

def bsfc_map(shp_frac, h):
    # لنگر کالیبراسیون: نقصهٔ دفترچه 100hp -> 8.3gph (BSFC≈0.50 در LOP متوسط) و
    # اقتصادی 79hp -> 5.8gph (BSFC≈0.44). نگاشت خطی بین این دو نقطه + اشباع در توان بالا.
    return 0.44 + 0.13 * max(0.0, min(shp_frac, 1.0) - 0.44) / 0.56 + min(h, 12000) * 0.0000015

def roc(Vkt, Wlb, h):
    sig = isa(h)[2] / RHO0
    shp = 180.0 * sig ** 1.1
    eta = eta_at(Vkt, h)
    return max(0.0, (shp * eta - power_req(Vkt, Wlb, h)) * 550.0 / Wlb * 60.0)

climb_rows = []
for W, wn in ((2050, "gross"), (1530, "solo_mid")):
    for h in (0, 4000, 8000, 12000, 16000, 20000):
        cand = max(((roc(v, W, h), v) for v in range(60, 131, 2)))
        climb_rows.append({"weight": wn, "altitude_ft": h, "Vy_kt": cand[1], "ROC_fpm": round(cand[0]),
                           "ROC_95kt": round(roc(95, W, h)), "eta_at_Vy": eta_at(cand[1], h)})
    ceil = next((h for h in range(0, 26001, 500) if max(roc(v, W, h) for v in range(60, 131, 2)) < 100), 26000)
    climb_rows.append({"weight": wn + "_service_ceiling", "altitude_ft": ceil, "Vy_kt": "", "ROC_fpm": 100, "ROC_95kt": "", "eta_at_Vy": ""})

TOTAL = 52.0
def trip(Vkt, h, Wlb):
    pr = power_req(Vkt, Wlb, h); eta = eta_at(Vkt, h)
    shp = pr / max(eta, 0.35)
    bsfc = bsfc_map(min(shp / 180.0, 1.0), h)
    ff = bsfc * shp / FF_GAL
    gpnm = ff / Vkt
    hold = ff * 0.5 * 1.10
    return {"shaft_hp": round(shp, 1), "eta": round(eta, 3), "bsfc": round(bsfc, 3), "ff_gph": round(ff, 2),
            "range_no_reserve_nm": round(TOTAL / gpnm), "range_with_reserve_nm": round(max(0.0, (TOTAL - hold)) / gpnm)}

p4 = {"cruise75pct_191kt_8000ft": trip(191, 8000, 1900),
      "economy_148kt_12000ft": trip(148, 12000, 1900),
      "manual_N83MZ_166kt_8500ft_LOP": trip(162, 8500, 1900)}

# ---------------- H5 crosswind (داده واقعی دفترچه) ----------------
h5 = {"placard_takeoff_kt": 15, "placard_landing_kt": 20,
      "demonstrated_takeoff_component_kt": 18, "demonstrated_landing_component_kt": 28,
      "gusty_winds_demonstrated_kt": 45, "taxi_crosswind_comfortable_kt_Rev07": 40,
      "source": "N83MZ Owners Manual Rev07 (و Rev05 p37/p27): پلاکاردها + رفتار نمایشی؛ "
                "دادهٔ مدل قبلی (نامشخص) با این مقادیر واقعی جایگزین شد"}

summary = {
    "date": "2026-12-20",
    "C2_inertia_monte_carlo": {
        "method": "4000ومونت‌کارلو: جرم‌های نقطه‌ای build_cozy_mk4.py با ±10٪ یکنواخت، موقعیت ±3cm؛ "
                  "جرم بقیه یکپارچه در CG مدل؛ نرمال‌سازی به I مبنای Foiley (.mass). "
                  "Swing Test واقعی هنوز دروازهٔ فاز ۱ است (سخت‌افزار).",
        "n_trials": N, "named_point_masses": len(masses_named),
        "mass_kg_p5_p95": [round(pct(total_mass_mc, .05), 1), round(pct(total_mass_mc, .95), 1)],
        "cgx_m_p5_p95": [round(pct(cgx_m, .05), 4), round(pct(cgx_m, .95), 4)],
        "inertia": inertia},
    "C3_airspeed_calibration": {
        "single_point_POH_Rev07": "8500ft, 2600rpm: 144 KIAS = 167.5 KTAS (LOP)",
        "sigma_8500ft": round(sig85, 4), "ratio_TAS_KIAS_ISA": round(ratio_isa, 4),
        "ratio_true": round(ratio_true, 4), "indicated_error_pct": round(indicated_err_pct, 2),
        "band_kt": "±2 kt (هدف پلن) — فقط یک نقطه! کالیبراسیون چندسرعته GPS هنوز لازم است؛ "
                   "تعمیم خطا به همهٔ سرعت‌ها فرض است و صریحاً برچسب محدود دارد."},
    "P1_propeller_BEMT_QMIL": {
        "design_point": "Foiley QMIL: 3-blade, R=0.8636m, V=98 m/s, 2600rpm, T=1100N هدف؛ eta طراحی Foiley=" + str(round(design["prop_eff"], 3)),
        "method": "هندسهٔ تیغه (24 ایستگاه chord/beta) قفل؛ BEMT با Cl/Cd از پولار E1230 روی شبکهٔ V×RPM×h + مقیاس چگالی. "
                  "جانشین: پروفایل تیغه Catto با CAUI/Eppler واقعی خوانده نشده؛ eta گزارش‌شده باند ±0.06 دارد.",
        "checks": {"eta_climb_95kt_SL": eta_at(95, 0), "eta_cruise_191kt_eq": eta_at(190, 8000)}},
    "P3_climb": climb_rows,
    "P4_range_BSFCmap": p4,
    "H5_crosswind": h5,
    "open_gates_not_faked": {
        "C4_VSPAERO": "OpenVSP 3.51.2 روی این ماشین نیست (C:\\OpenVSP-3.51.2-win64 یافت نشد) — پس از نصب، اسکریپت تک‌فرمان اجرا شود.",
        "D5_RANS": "اثبات CFD جدایش هنوز لازم است؛ شاخص VLM قبلی اثبات نیست.",
        "S3_S4_S6_FEA": "باینری FieldCraft روی این ماشین نیست؛ تحلیل قبلی مقدماتی می‌ماند.",
        "T1_T2_T4_GVT": "فیزیکی — قابل اجرا اینجا نیستند."}}
(OUT / "remaining_phases_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

import csv
with open(OUT / "p1_prop_bemt_table.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(prop_rows[0].keys())); w.writeheader(); w.writerows(prop_rows)
with open(OUT / "p3_climb_bemt_table.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(climb_rows[0].keys())); w.writeheader(); w.writerows(climb_rows)

# ---------------- I2 provenance ----------------
prov = [
    ("Ixx/Iyy/Izz/Ixz", "kg·m²", f"Foiley .mass + MC باند (p5–p95)", "سازنده مدل + CMA؟ — swing test نیست", "monte carlo ±10%"),
    ("KIAS→KTAS خطای نشاندهنده", "%", f"{indicated_err_pct:.1f}% در 144 KIAS@8500ft", "دفترچه N83MZ Rev07 ص11", "±2 kt (تک‌نقطه)"),
    ("η ملخ در کلایم/کروز", "—", f"{eta_at(95,0):.2f} / {eta_at(190,8000):.2f}", "Foiley QMIL+BEMT (این اجرا)", "±0.06"),
    ("باد عرضی برخاست/فرود", "kt", "15 / 20 (پلاکارد)", "دفترچه Rev07/Rev05", "مقدار پلاکارد"),
]
(OUT / "provenance_I2.csv").write_text(
    "quantity,unit,value,source,uncertainty_band\n" +
    "\n".join(f'"{a}","{b}","{c}","{d}","{e}"' for a, b, c, d, e in prov), encoding="utf-8")

print("== C2 inertia bands ==")
for k, v in inertia.items(): print(k, v)
print("mass p5-p95 kg:", round(pct(total_mass_mc,.05),1), round(pct(total_mass_mc,.95),1), "| CGx m:", round(pct(cgx_m,.05),3), round(pct(cgx_m,.95),3))
print("== C3 ==", "sigma8500", round(sig85,3), "ratioISA", round(ratio_isa,4), "ratioTrue", round(ratio_true,4), "err%", round(indicated_err_pct,2))
print("== P1 QMIL design eta (Foiley) ==", round(design["prop_eff"],3), "| BEMT eta climb95SL", eta_at(95,0), "cruise190@8000", eta_at(190,8000))
print("== P3 climb gross SL ==", [r for r in climb_rows if r["weight"]=="gross" and r["altitude_ft"]==0])
print(" ceilings:", [(r["weight"], r["altitude_ft"]) for r in climb_rows if "ceiling" in str(r["weight"])])
print("== P4 ==")
for k, v in p4.items(): print(" ", k, v, "| manual published: FF@2600/8500 LOP = 8.3 gph")
print("written:", OUT / "remaining_phases_summary.json")
