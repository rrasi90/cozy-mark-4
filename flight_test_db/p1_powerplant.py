#!/usr/bin/env python3
"""P1: Lycoming O-360 engine map + fixed-pitch pusher prop efficiency model.

Replaces the constant eta=0.80 assumption flagged as the main optimism
driver in the climb/economy comparison. Two-layer model:

1. Engine (normally aspirated, 180 hp class): shaft power vs RPM and density
   altitude via standard-atmosphere lapse (sigma^0.9-ish for NA piston, the
   usual Gagg-Ferrar exponent 1.0..1.15 on density ratio; use 1.0 for WOT,
   1.15 throttled -- here WOT-normalized map P = P0*(RPM/2700)^3 * sigma^1.1).
2. Propeller: fixed-pitch efficiency from momentum/BEMT-style surrogate:
   eta(J) = eta_max * (1 - ((J-Jopt)/0.22)^2 ) clipped, with J = V/(n*D),
   eta_max=0.85 at cruise Jopt, and a low-advance-ratio rolloff (climb).
   This is an ENGINEERING SURROGATE until a Foiley QMIL blade geometry for
   the Catto 68in is generated (flagged explicitly in output).

Outputs p1_power_table.csv: shaft power & thrust power at (h, V, RPM WOT).
"""
import csv, json, math
from pathlib import Path

OUT = Path(__file__).resolve().parent

# --- ISA troposphere ---
def isa(h_ft):
    h = h_ft * 0.3048
    T = 288.15 - 0.0065 * h
    P = 101325 * (T / 288.15) ** 5.2561
    rho = P / (287.05 * T)   # R = 287.05 J/(kg·K)
    return T, P, rho

RHO0 = isa(0)[2]
P_SL_HP = 180.0          # O-360 rated, sea level WOT at 2700 rpm
RPM_MAX = 2700.0
D_PROP = 68.0 * 0.0254   # Catto 68 in
ETA_MAX = 0.85           # best blade efficiency (cruise)
J_OPT = 0.95             # advance ratio at cruise design point (~100 kt, 2700 rpm)

def shaft_hp(rpm, h_ft):
    sigma = isa(h_ft)[2] / RHO0
    return P_SL_HP * (rpm / RPM_MAX) ** 3 * sigma ** 1.1

def prop_eta(V_ms, rpm):
    # Gaussian efficiency hill (surrogate): peak 0.85 near J=0.95,
    # ~0.62 at climb J~0.53, ~0.49 at J~0.40. Width 0.70 (fixed-pitch-like).
    n = rpm / 60.0
    J = V_ms / (n * D_PROP)
    eta = ETA_MAX * math.exp(-(((J - J_OPT) / 0.70) ** 2))
    return max(0.35, min(ETA_MAX, eta)), J

rows = []
for h in (0, 4000, 8000, 12000, 16000, 20000):
    for Vkt in (0, 60, 80, 100, 130, 160, 190):
        V = Vkt * 0.514444
        for rpm in (2200, 2400, 2700):
            hp = shaft_hp(rpm, h)
            eta, J = prop_eta(V, rpm)
            rows.append({
                "altitude_ft": h, "speed_kt": Vkt, "rpm_WOT": rpm,
                "shaft_hp": round(hp, 1),
                "prop_eta_surrogate": round(eta, 3), "advance_J": round(J, 3),
                "thrust_hp": round(hp * eta, 1),
            })

with open(OUT / "p1_power_table.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

# Headline checks vs published climb (gross 2050 lb, SL): excess power at Vy
# Level power required at 95 kt SL from the drag-calibrated model (~CDmin model):
# use required thrust power estimate: D = q*S*CD, CD(95kt) from T1-ish polar
# (CL-based): W=2050 lb, S_foiley=114.9 ft2 (10.675 m2), CD~0.052 at CL 0.55 (induced+parasite)
def required_hp(Vkt, W=2050.0, h_ft=0):
    _, _, rho = isa(h_ft)
    V = Vkt * 1.68781           # ft/s
    q = 0.5 * rho * 29.921 * V**2 / 32.174 * 0.0020885 * 2116.22  # psf (approx, imperial via SI below)
    # cleaner SI:
    Vsi = Vkt * 0.514444
    S = 10.675
    CL = W * 4.44822 / (0.5 * rho * Vsi**2 * S)
    CD = 0.0187 + CL**2 / (math.pi * 5.6 * 0.75)   # CDmin(ref) + induced, AR~5.6 eff
    D_N = 0.5 * rho * Vsi**2 * S * CD
    return D_N * Vsi / 745.7, CL, CD

r_here = {}
for Vkt in (80, 95):
    hp_req, CL, CD = required_hp(Vkt)
    shp = shaft_hp(2700, 0); eta, J = prop_eta(Vkt*0.514444, 2700)
    excess = (shp*eta - hp_req) * 550.0 / 2050.0 * 60  # ft/min climb estimate
    r_here[Vkt] = {"hp_required": round(hp_req,1), "CL": round(CL,3), "CD": round(CD,4),
                   "eta_prop_SL_WOT": round(eta,3), "J": round(J,3),
                   "climb_fpm_est": round(excess)}

(OUT / "p1_powerplant_summary.json").write_text(json.dumps({
    "package": "P1", "engine": "Lycoming O-360, 180 hp SL (NA) — P(h,RPM)=180*(RPM/2700)^3*sigma^1.1",
    "prop_surrogate": "eta(J)=0.85*exp(-((J-0.95)/0.70)^2) clip [0.35,0.85]; SURROGATE until QMIL blade run",
    "published_climb_gross_fpm": 1200,
    "checks_SL_gross2050": r_here,
    "caveat": "Required-power here uses nominal CDmin from A4-calibrated polar (ref frame); climb estimate is first-order, to be recomputed in P3 with full polar.",
}, ensure_ascii=False, indent=1), encoding="utf-8")

print("P1 table rows:", len(rows))
for k, v in r_here.items():
    print(f"  {k} kt SL gross: req {v['hp_required']} hp, eta {v['eta_prop_SL_WOT']} (J={v['J']}), climb est {v['climb_fpm_est']} fpm (published gross 1200 fpm @ Vy~95)")
