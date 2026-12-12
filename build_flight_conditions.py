"""Generate flight_conditions.json with exact MAC, ISA atmosphere, W&B/CG, and VSPAERO settings."""

import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / "cozy_design_spec.json").read_text(encoding="utf-8"))
OUT = HERE / "flight_conditions.json"


def compute_reference_geometry():
    secs = SPEC["corrected_geometry"]["main_wing"]["sections"]
    tot_area_half = 0.0
    mac_num = 0.0
    xle_num = 0.0
    # Exposed wing = strake (secs[1]..secs[2]) + outer swept panel (secs[2]..secs[3])
    for s1, s2 in ((secs[1], secs[2]), (secs[2], secs[3])):
        dy = s2["y_ft"] - s1["y_ft"]
        c1, c2 = s1["chord_ft"], s2["chord_ft"]
        x1, x2 = s1["le_x_ft"], s2["le_x_ft"]
        area = 0.5 * (c1 + c2) * dy
        mac_i = (2.0 / 3.0) * (c1 * c1 + c1 * c2 + c2 * c2) / (c1 + c2)
        xle_i = x1 + (x2 - x1) * (c1 + 2.0 * c2) / (3.0 * (c1 + c2))
        tot_area_half += area
        mac_num += area * mac_i
        xle_num += area * xle_i
    s_ref = 2.0 * tot_area_half
    b_ref = 2.0 * secs[3]["y_ft"]
    c_ref = mac_num / tot_area_half
    x_mac_le = xle_num / tot_area_half
    ar = b_ref * b_ref / s_ref
    return {
        "S_ref_ft2": round(s_ref, 6),
        "b_ref_ft": round(b_ref, 6),
        "c_ref_mac_ft": round(c_ref, 6),
        "x_mac_le_ft": round(x_mac_le, 6),
        "aspect_ratio": round(ar, 4),
        "note": "Area-weighted exposed main wing + strake reference quantities from corrected 3-section wing.",
    }


def isa(h_ft):
    t0 = 518.67        # deg R
    p0 = 2116.22       # lb/ft^2
    lapse = 0.00356616 # deg R/ft
    g0 = 32.17405
    r_air = 1716.49    # ft*lbf/(slug*degR)
    t = t0 - lapse * h_ft
    p = p0 * (t / t0) ** (g0 / (r_air * lapse))
    rho = p / (r_air * t)
    a = math.sqrt(1.4 * r_air * t)
    mu0 = 3.737e-7
    mu = mu0 * ((t / t0) ** 1.5) * (t0 + 198.72) / (t + 198.72)
    return {
        "alt_ft": h_ft,
        "temp_R": round(t, 2),
        "rho_slug_ft3": round(rho, 7),
        "a_fps": round(a, 2),
        "mu_slug_fts": round(mu, 10),
    }


def wb_case(case_id, desc, items, x_mac_le, c_ref):
    w = sum(i["weight_lb"] for i in items)
    mom = sum(i["weight_lb"] * i["arm_fs_in"] for i in items)
    cg_in = mom / w
    cg_ft = cg_in / 12.0
    z_cg = sum(i["weight_lb"] * i["z_ft"] for i in items) / w
    return {
        "id": case_id,
        "description": desc,
        "total_weight_lb": round(w, 1),
        "cg_fs_in": round(cg_in, 2),
        "cg_x_ft": round(cg_ft, 4),
        "cg_y_ft": 0.0,
        "cg_z_ft": round(z_cg, 4),
        "cg_pct_mac": round((cg_ft - x_mac_le) / c_ref * 100.0, 2),
        "within_approved_cg_97_102_in": 97.0 <= cg_in <= 102.0,
        "items": items,
    }


def main():
    ref = compute_reference_geometry()
    s_ref = ref["S_ref_ft2"]
    c_ref = ref["c_ref_mac_ft"]
    x_mac_le = ref["x_mac_le_ft"]

    wb_cases = [
        wb_case(
            "forward_cg_2front",
            "2 front occupants (340 lb) + 25 gal fuel — near forward CG limit (FS 97.0 in)",
            [
                {"item": "Empty aircraft (O-360 180 hp)", "weight_lb": 1050.0, "arm_fs_in": 108.5, "z_ft": 3.60},
                {"item": "Front occupants (2)",           "weight_lb": 340.0,  "arm_fs_in": 60.0,  "z_ft": 3.55},
                {"item": "Fuel (25 US gal)",              "weight_lb": 150.0,  "arm_fs_in": 104.0, "z_ft": 3.77},
            ],
            x_mac_le, c_ref,
        ),
        wb_case(
            "cruise_nominal",
            "2 front occupants (300 lb) + rear occupant (170 lb) + 40 gal fuel — nominal cruise CG",
            [
                {"item": "Empty aircraft (O-360 180 hp)", "weight_lb": 1050.0, "arm_fs_in": 108.5, "z_ft": 3.60},
                {"item": "Front occupants (2)",           "weight_lb": 300.0,  "arm_fs_in": 60.0,  "z_ft": 3.55},
                {"item": "Rear occupant",                 "weight_lb": 170.0,  "arm_fs_in": 96.0,  "z_ft": 3.55},
                {"item": "Fuel (40 US gal)",              "weight_lb": 240.0,  "arm_fs_in": 104.0, "z_ft": 3.77},
            ],
            x_mac_le, c_ref,
        ),
        wb_case(
            "aft_cg_gross",
            "Max gross (2050 lb): solo front pilot + 2 rear occupants + baggage + full fuel (52 gal) — near aft CG limit (FS 102 in)",
            [
                {"item": "Empty aircraft (O-360 180 hp)", "weight_lb": 1050.0, "arm_fs_in": 108.5, "z_ft": 3.60},
                {"item": "Pilot (front seat)",            "weight_lb": 160.0,  "arm_fs_in": 60.0,  "z_ft": 3.55},
                {"item": "Rear occupants (2)",            "weight_lb": 340.0,  "arm_fs_in": 96.0,  "z_ft": 3.55},
                {"item": "Baggage (strake/aft)",          "weight_lb": 188.0,  "arm_fs_in": 105.0, "z_ft": 3.60},
                {"item": "Fuel (52 US gal full)",         "weight_lb": 312.0,  "arm_fs_in": 104.0, "z_ft": 3.77},
            ],
            x_mac_le, c_ref,
        ),
    ]
    wb_map = {c["id"]: c for c in wb_cases}
    d_prop = SPEC["corrected_geometry"]["propulsion"]["prop_diameter_ft"]

    raw_fc = [
        ("cruise_75pct_8000ft",  "75% power cruise at 8,000 ft ISA",    8000,  190.0, 135.0, 2450, 0.80, "cruise_nominal", (-2.0,  8.0, 6), False),
        ("econ_cruise_12000ft",  "40% economy cruise at 12,000 ft ISA", 12000, 161.0,  72.0, 2150, 0.80, "cruise_nominal", (-2.0,  8.0, 6), False),
        ("climb_gross_sl",       "Max gross climb at Sea Level ISA",        0, 100.0, 180.0, 2700, 0.72, "aft_cg_gross",   ( 0.0, 12.0, 7), False),
        ("approach_65kt_sl",     "Final approach at 65 KTAS Sea Level",     0,  65.0,  20.0, 1400, 0.65, "cruise_nominal", ( 0.0, 14.0, 8), False),
        ("min_speed_56kt_sl",    "Minimum speed reference (56 KTAS / 64 mph) — nonlinear stall caveat", 0, 56.0, 20.0, 1400, 0.60, "aft_cg_gross", (4.0, 16.0, 7), True),
    ]

    fcs = []
    for fid, desc, alt, ktas, hp, rpm, etap, wb_id, alpha_sw, stall_warn in raw_fc:
        atm = isa(alt)
        v_fps = ktas * 1.68781
        q = 0.5 * atm["rho_slug_ft3"] * v_fps * v_fps
        mach = v_fps / atm["a_fps"]
        re = atm["rho_slug_ft3"] * v_fps * c_ref / atm["mu_slug_fts"]
        w = wb_map[wb_id]["total_weight_lb"]
        cl_req = w / (q * s_ref)
        thrust_lb = etap * hp * 550.0 / v_fps
        n_rps = rpm / 60.0
        ct = thrust_lb / (atm["rho_slug_ft3"] * n_rps * n_rps * (d_prop ** 4))
        cp = (hp * 550.0) / (atm["rho_slug_ft3"] * (n_rps ** 3) * (d_prop ** 5))
        fcs.append({
            "id": fid,
            "description": desc,
            "wb_case": wb_id,
            "weight_lb": w,
            "altitude_ft": alt,
            "atmosphere_isa": atm,
            "v_ktas": ktas,
            "v_fps": round(v_fps, 2),
            "mach": round(mach, 4),
            "reynolds_mac": int(round(re)),
            "q_psf": round(q, 2),
            "cl_required_level_1g": round(cl_req, 4),
            "propulsion": {
                "power_hp": hp,
                "rpm": rpm,
                "prop_eta": etap,
                "thrust_lb": round(thrust_lb, 1),
                "ct": round(ct, 5),
                "cp": round(cp, 5),
            },
            "alpha_sweep_deg": {"start": alpha_sw[0], "end": alpha_sw[1], "num_pts": alpha_sw[2]},
            "linear_vlm_stall_caveat": stall_warn,
        })

    doc = {
        "schema": "cozy-flight-conditions/1",
        "aircraft": "COZY Mark IV (Lycoming O-360 180 hp)",
        "units": {
            "length": "ft", "area": "ft^2", "angle": "deg",
            "weight": "lb", "velocity": "ft/s", "pressure": "lb/ft^2",
        },
        "reference_geometry": ref,
        "cg_envelope": {
            "approved_forward_fs_in": 97.0,
            "approved_aft_fs_in": 102.0,
            "approved_forward_x_ft": round(97.0 / 12.0, 4),
            "approved_aft_x_ft": round(102.0 / 12.0, 4),
            "datum_note": "COZY Mark IV plans FS datum (instrument panel FS 40 in, main spar FS 104 in, firewall FS 126 in).",
            "cases": wb_cases,
        },
        "propeller_reference": {
            "engine": "Lycoming O-360 (180 hp max)",
            "diameter_ft": d_prop,
            "hub_x_ft": SPEC["corrected_geometry"]["propulsion"]["prop_x_ft"],
            "hub_y_ft": 0.0,
            "hub_z_ft": SPEC["corrected_geometry"]["propulsion"]["prop_z_ft"],
        },
        "flight_conditions": fcs,
        "vspaero_settings": {
            "default_method": "VORTEX_LATTICE",
            "clean_airframe_set_index": 3,
            "clean_airframe_set_name": "CleanAirframe",
            "clean_airframe_geoms": [
                "Fuselage — plan-derived loft",
                "Canopy — plan-derived loft",
                "Main Wing",
                "Canard — Roncz R1145MS",
                "Main-wing tip winglets",
                "Rear engine cowl",
                "Pusher propeller spinner",
            ],
            "excluded_from_clean_set": [
                "Pusher propeller disk — reference only",
                "Nose gear wheel fairing",
                "Nose gear strut",
                "Left main gear wheel fairing",
                "Right main gear wheel fairing",
                "Main gear fiberglass legs",
                "Front occupants mass envelope",
                "Rear occupants mass envelope",
                "Left strake fuel envelope",
                "Right strake fuel envelope",
            ],
            "mesh_convergence_levels": [
                {"name": "coarse", "u_mult": 0.75, "w_mult": 0.75, "wake_iters": 3},
                {"name": "medium", "u_mult": 1.00, "w_mult": 1.00, "wake_iters": 5},
                {"name": "fine",   "u_mult": 1.50, "w_mult": 1.50, "wake_iters": 6},
            ],
            "limitations": [
                "VSPAERO VLM is an inviscid linear potential-flow solver with empirical CD0 skin-friction buildup.",
                "VLM cannot predict viscous separation, CL_max, or nonlinear canard-first stall progression.",
                "Results are for baseline trend comparison and trim/stability estimation, not flightworthiness certification.",
            ],
        },
    }
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"Wrote {OUT.name}")
    print(f"  S_ref={ref['S_ref_ft2']:.3f} ft^2, b_ref={ref['b_ref_ft']:.3f} ft, MAC={ref['c_ref_mac_ft']:.4f} ft, X_MAC_LE={ref['x_mac_le_ft']:.4f} ft, AR={ref['aspect_ratio']:.3f}")
    for c in wb_cases:
        print(f"  W&B {c['id']:15s}: W={c['total_weight_lb']:6.1f} lb, CG={c['cg_fs_in']:6.2f} in ({c['cg_x_ft']:.4f} ft), in_limits={c['within_approved_cg_97_102_in']}")
    for fc in fcs:
        print(f"  FC  {fc['id']:20s}: M={fc['mach']:.3f}, Re={fc['reynolds_mac']/1e6:.2f}M, q={fc['q_psf']:6.1f} psf, CL_req={fc['cl_required_level_1g']:.3f}, T={fc['propulsion']['thrust_lb']:5.1f} lb")


if __name__ == "__main__":
    main()
