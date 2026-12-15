#!/usr/bin/env python3
"""A7: V-n envelope + gust load factors from the Foiley T1 polar.

Stall boundary uses the canard-limited CL from A3 (total CL at canard
saturation, alpha~8 deg) rather than the wing CLmax -- the operational
limit in flight test.  Gust increment per FAR-style formula
Dn = Kg * rho * V * U * a / (2 * (W/S)),  Kg = 0.88*mu/(5.3+mu),
mu = 2*(W/S)/(rho*g*MAC) (mass ratio with Foiley MAC), a = CLalpha/rad.
Outputs vn_envelope.csv + prints key points.
"""
import csv, json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
t1 = json.loads((HERE.parent / "analysis_t1_vlm2.json").read_text(encoding="utf-8"))
S, b, MAC = t1["ref_dims"]
pt8 = [p for p in t1["points"] if p["alpha"] == 8][0]
CL_CANARD_LIMIT = pt8["cl"]          # total CL when canard strips saturate (A3)
CL_WING_MAX = max(p["cl"] for p in t1["points"])
def cla_per_rad():
    pp = [p for p in t1["points"] if -4 <= p["alpha"] <= 6]
    xs = [p["alpha"] for p in pp]; ys = [p["cl"] for p in pp]
    n = len(xs); mx = sum(xs)/n; my = sum(ys)/n
    return sum((x-mx)*(y-my) for x, y in zip(xs, ys)) / sum((x-mx)**2 for x in xs) * 57.2958
A_RAD = cla_per_rad()
print(f"CL canard-limited={CL_CANARD_LIMIT:.3f}  CL wing max={CL_WING_MAX:.3f}  CLalpha={A_RAD:.2f}/rad")

def isa_rho(alt_m):
    T = 288.15 - 0.0065 * alt_m
    return 1.225 * (T / 288.15) ** 4.2561

rows = []
for Wlb, lab in [(2050, "gross"), (1800, "1800lb")]:
    W = Wlb * 0.45359237 * 9.81
    for Vkt in range(50, 210, 5):
        V = Vkt * 0.514444
        for alt in (0, 2438):
            rho = isa_rho(alt)
            q = 0.5 * rho * V * V
            n_stall = q * S * CL_CANARD_LIMIT / W
            n_max = min(3.8, n_stall)
            n_min = max(-1.52, -q * S * 0.35 / W)
            mu = 2 * (W / S) / (rho * 9.81 * MAC)
            Kg = 0.88 * mu / (5.3 + mu)
            dn_gust = Kg * rho * V * 15.2 * A_RAD / (2 * (W / S))
            rows.append((lab, Vkt, alt, round(n_max, 3), round(n_min, 3), round(dn_gust, 3)))

with open(HERE / "vn_envelope.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["case", "V_kias", "alt_m", "n_max_operational", "n_min_structural", "dn_gust_U50fps"])
    w.writerows(rows)

print("\nkey points (gross, SL):")
for r in rows:
    if r[0] == "gross" and r[2] == 0 and r[1] in (60, 80, 100, 120, 140, 160, 195):
        print(f"  V={r[1]}kt n_max={r[3]} n_min={r[4]} dn_gust={r[5]}")
print(f"\nVa check: V at n=3.8 with CLlim canard: "
      f"{math.sqrt(2*3.8*2050*0.4536*9.81/(1.225*S*CL_CANARD_LIMIT))/0.514444:.0f} kt (gross, SL)")
print(f"Vs (canard-limited, gross SL): {math.sqrt(2*2050*0.4536*9.81/(1.225*S*CL_CANARD_LIMIT))/0.514444:.0f} kt")
print(f"Vs (wing CLmax, gross SL): {math.sqrt(2*2050*0.4536*9.81/(1.225*S*CL_WING_MAX))/0.514444:.0f} kt")
