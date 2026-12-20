#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""COZY RR trade study (MODEL ONLY, no flight test):
- cruise-power / altitude / CD0 requirements for 600 km/h
- fuel-flow and BSFC requirements for 2000 km and 3000 km on 52 gal
- baseline cross-check at 191 kt / 8000 ft

All outputs are labelled "model" and inherit the A4 drag-budget assumptions:
S=10.675 m2, k=0.0767 (from A4 induced 0.0026 at CL 0.184), CD0=0.0187 baseline,
cruise prop efficiency 0.85 (assumption; CAFE fit suggests ~0.85-0.88).
Usage: python new_aircraft/tools/trade_study.py [out.json]
"""
import json, math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
S = 10.675
AR = 6.88
K = 0.0767
CD0_BASE = 0.0187
W_LB = 2050.0
W_N = W_LB * 0.45359237 * 9.80665
GAL_L = 3.785411784
FUEL_GAL = 52.0
FUEL_LB_AVGAS = FUEL_GAL * 6.0
FUEL_LB_JETA = FUEL_GAL * GAL_L * 0.804          # kg/L * L -> kg -> lb
FUEL_LB_JETA *= 2.2046226218
ETA_PROP = 0.85
G0, R, LAPSE = 9.80665, 287.05287, 0.0065


def isa(h_ft):
    h = h_ft * 0.3048
    T = 288.15 - LAPSE * h
    p = 101325.0 * (T / 288.15) ** (G0 / (R * LAPSE))
    rho = p / (R * T)
    return rho, T, p


def drag_n(V_ms, rho, cd0, W=W_N):
    q = 0.5 * rho * V_ms * V_ms
    cl = W / (q * S)
    cdi = K * cl * cl
    cd = cd0 + cdi
    return q * S * cd, cl, cdi, cd


def shaft_hp(V_ms, rho, cd0, eta=ETA_PROP):
    D, cl, cdi, cd = drag_n(V_ms, rho, cd0)
    return D * V_ms / eta / 745.6998716, cl, cd


def reserve_factor(T_h, hold_min=30.0, frac=0.10):
    # fuel = trip*(1+frac) + hold; usable share for trip = 1/(1+frac + hold/T)
    return 1.0 / (1.0 + frac + (hold_min / 60.0) / T_h)


def range_km(V_kmh, alt_ft, cd0, fuel_lb, bsfc, eta=ETA_PROP, cd0_reserve=None):
    rho, _, _ = isa(alt_ft)
    V = V_kmh / 3.6
    ph, cl, cd = shaft_hp(V, rho, cd0, eta)
    ff_lbh = bsfc * ph
    total_h = fuel_lb / ff_lbh
    T_trip = total_h / 1.1 - (0.5 / 1.1)  # approx inverse of reserve_factor check
    # solve exactly: usable_trip_fuel = fuel_lb / (1.1 + 0.5/T_trip)
    T = 0.0
    for _ in range(50):
        rf = reserve_factor(max(T, 1e-3))
        T = fuel_lb * rf / ff_lbh
    return V_kmh * T, ph, ff_lbh, cl, cd


def main():
    out = {
        "schema": "cozy-rr-trade-study/1",
        "label": "model",
        "assumptions": {
            "S_m2": S, "AR": AR, "k": K, "cd0_baseline": CD0_BASE,
            "W_lb": W_LB, "eta_prop": ETA_PROP,
            "fuel_gal": FUEL_GAL, "fuel_lb_avgas": round(FUEL_LB_AVGAS, 1),
            "fuel_lb_jeta_a": round(FUEL_LB_JETA, 1),
            "reserve_rule": "30 min hold + 10% trip (P4 rule)",
            "note_fa": "مدل تعادل توان/برد؛ نه تست پروازی. eta=0.85 فرض کروز است (CAFE ~0.85-0.88).",
        },
        "baseline_check": {},
        "speed_goal_map": [],
        "cd0_required_for_600": [],
        "bsfc_required_for_range": [],
    }
    # baseline check at 191.2 kt, 8000 ft, W=1900 lb as in baseline anchor
    rho8, _, _ = isa(8000)
    V = 191.2 * 0.514444
    W19 = 1900.0 * 0.45359237 * 9.80665
    D, cl, cdi, cd = drag_n(V, rho8, CD0_BASE, W=W19)
    ph = D * V / ETA_PROP / 745.6998716
    ff_at_046 = 0.46 * ph
    out["baseline_check"] = {
        "V_kt": 191.2, "alt_ft": 8000, "W_lb": 1900,
        "CL": round(cl, 3), "CD": round(cd, 4),
        "shaft_hp_model": round(ph, 1),
        "fuel_flow_gph_at_bsfc_0.46": round(ff_at_046 / 6.0, 2),
        "baseline_anchor_ff_gph": 12.19,
        "label": "model",
    }
    # speed / altitude map at baseline CD0 and target low CD0
    for cd0 in (0.0187, 0.013, 0.011):
        row = {"cd0": cd0, "label": "model", "speeds": []}
        for v_kmh in (354.0, 450.0, 500.0, 600.0):
            by_alt = []
            for alt in (8000, 12000, 15000, 18000, 20000):
                rho, T, p = isa(alt)
                ph, cl, cd = shaft_hp(v_kmh / 3.6, rho, cd0)
                by_alt.append({"alt_ft": alt, "rho": round(rho, 4), "CL": round(cl, 4),
                               "CD": round(cd, 5), "shaft_hp": round(ph, 1)})
            row["speeds"].append({"V_kmh": v_kmh, "by_alt": by_alt})
        out["speed_goal_map"].append(row)

    # CD0 required to hit 600 km/h with given shaft power at altitude (eta 0.85)
    for alt in (8000, 12000, 15000, 18000, 20000):
        rho, _, _ = isa(alt)
        V = 600.0 / 3.6
        q = 0.5 * rho * V * V
        cl = W_N / (q * S)
        cdi = K * cl * cl
        for hp in (180, 250, 300, 350):
            cd_tot = hp * 745.6998716 * ETA_PROP / (q * S * V)
            out["cd0_required_for_600"].append({
                "alt_ft": alt, "shaft_hp": hp, "CL": round(cl, 4), "CDi": round(cdi, 5),
                "CD_total_available": round(cd_tot, 5), "CD0_required": round(cd_tot - cdi, 5),
                "feasible_positive": cd_tot - cdi > 0, "label": "model",
            })

    # BSFC required for 2000/3000 km at 600 km/h (climb/descent ignored, model)
    for cd0 in (0.0187, 0.013, 0.011):
        for alt in (12000, 15000, 18000, 20000):
            rho, _, _ = isa(alt)
            V = 600.0 / 3.6
            ph, cl, cd = shaft_hp(V, rho, cd0)
            for fuel_name, fuel_lb in (("avgas", FUEL_LB_AVGAS), ("jet-a", FUEL_LB_JETA)):
                for km in (2000.0, 3000.0):
                    T = km / 600.0
                    usable = fuel_lb * reserve_factor(T)
                    bsfc = usable / (ph * T)
                    out["bsfc_required_for_range"].append({
                        "cd0": cd0, "alt_ft": alt, "fuel": fuel_name, "range_km": km,
                        "shaft_hp": round(ph, 1), "CD": round(cd, 5),
                        "T_h": round(T, 2), "usable_fuel_lb": round(usable, 1),
                        "bsfc_required_lb_hp_h": round(bsfc, 3), "label": "model",
                    })
    # mission trade: best-range point vs 600 km/h sprint on the same 52 gal tank
    out["mission_scenarios"] = []
    for cd0, bsfc, fuel_lb, fuel_name, name in (
        (0.0187, 0.46, FUEL_LB_AVGAS, "avgas", "baseline-avgas-bsfc046"),
        (0.0187, 0.38, FUEL_LB_AVGAS, "avgas", "baseline-avgas-bsfc038"),
        (0.013, 0.38, FUEL_LB_JETA, "jet-a", "cd0_013-jeta-bsfc038"),
        (0.013, 0.34, FUEL_LB_JETA, "jet-a", "cd0_013-jeta-bsfc034"),
        (0.011, 0.34, FUEL_LB_JETA, "jet-a", "cd0_011-jeta-bsfc034"),
        (0.011, 0.30, FUEL_LB_JETA, "jet-a", "cd0_011-jeta-bsfc030"),
        (0.011, 0.26, FUEL_LB_JETA, "jet-a", "cd0_011-jeta-bsfc026"),
    ):
        best = {"range_km": 0.0}
        for alt in (8000, 12000, 15000, 18000):
            for v in range(180, 421, 10):
                r = range_km(v, alt, cd0, fuel_lb, bsfc)
                if r[0] > best["range_km"]:
                    best = {"range_km": round(r[0], 0), "speed_kmh": v, "alt_ft": alt,
                            "shaft_hp": round(r[1], 1), "CD": round(r[4], 4)}
        r600 = range_km(600.0, 18000, cd0, fuel_lb, bsfc)
        out["mission_scenarios"].append({
            "name": name, "cd0": cd0, "bsfc": bsfc, "fuel": fuel_name,
            "fuel_lb": round(fuel_lb, 1), "best_range": best,
            "range_at_600kmh_18k_km": round(r600[0], 0),
            "shaft_hp_at_600kmh_18k": round(r600[1], 1), "label": "model",
        })

    # compact summaries
    print("BASELINE CHECK", out["baseline_check"])
    print("\nMISSION SCENARIOS (52 gal, 30 min + 10% reserve, W=2050 lb):")
    for sc in out["mission_scenarios"]:
        b = sc["best_range"]
        print(f"  {sc['name']}: best {b['range_km']:.0f} km @ {b['speed_kmh']} km/h/{b['alt_ft']} ft ({b['shaft_hp']} hp) | @600 km/h/18k: {sc['range_at_600kmh_18k_km']:.0f} km ({sc['shaft_hp_at_600kmh_18k']} hp)")
    print("\n600 km/h shaft hp by altitude (CD0=0.0187 / 0.013 / 0.011):")
    for alt in (8000, 12000, 15000, 18000, 20000):
        vals = []
        for row in out["speed_goal_map"]:
            s = [x for x in row["speeds"] if x["V_kmh"] == 600.0][0]
            a = [x for x in s["by_alt"] if x["alt_ft"] == alt][0]
            vals.append(f"CD0={row['cd0']}: {a['shaft_hp']} hp (CL {a['CL']}, CD {a['CD']})")
        print(f"  {alt} ft: " + " | ".join(vals))
    print("\nCD0 required for 600 km/h:")
    for alt in (8000, 12000, 15000, 18000, 20000):
        vals = []
        for hp in (180, 250, 300, 350):
            r = [x for x in out["cd0_required_for_600"] if x["alt_ft"] == alt and x["shaft_hp"] == hp][0]
            vals.append(f"{hp}hp->CD0={r['CD0_required']}")
        print(f"  {alt} ft: " + " | ".join(vals))
    print("\nBSFC required for 2000 / 3000 km at 600 km/h:")
    for cd0 in (0.0187, 0.013, 0.011):
        for alt in (12000, 18000):
            for fuel in ("avgas", "jet-a"):
                rows = [x for x in out["bsfc_required_for_range"] if x["cd0"] == cd0 and x["alt_ft"] == alt and x["fuel"] == fuel]
                print(f"  CD0={cd0} alt={alt} {fuel}: " + " | ".join(f"{x['range_km']:.0f}km: {x['bsfc_required_lb_hp_h']} (hp {x['shaft_hp']})" for x in rows))
    if len(sys.argv) > 1:
        dst = Path(sys.argv[1])
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("wrote", dst)


if __name__ == "__main__":
    main()
