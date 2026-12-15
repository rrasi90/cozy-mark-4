import json, math
from pathlib import Path

D = Path(__file__).resolve().parent
def load(n):
    return json.loads((D / n).read_text(encoding="utf-8"))

def slope(pts, key, lo=-4, hi=6):
    pp = [p for p in pts if lo <= p["alpha"] <= hi]
    xs = [p["alpha"] for p in pp]; ys = [p[key] for p in pp]
    n = len(xs); mx = sum(xs)/n; my = sum(ys)/n
    return sum((x-mx)*(y-my) for x, y in zip(xs, ys)) / sum((x-mx)**2 for x in xs)

def np_from_t1(t1, xcg):
    S, b, mac = t1["ref_dims"]
    cla, cma = slope(t1["points"], "cl"), slope(t1["points"], "cm")
    return xcg - cma/cla*mac, cla, cma, mac

print("=== CG sweep: NP from Cm-alpha slope (should be CG-invariant) ===")
trim = {}
for fs in (97.5, 98.41, 99.8, 101.0, 102.1):
    tag = f"cg{fs}".replace(".", "p")
    x = fs * 0.0254
    t1 = load(f"a2_{tag}_t1.json"); t9 = load(f"a2_{tag}_t9.json")
    xnp, cla, cma, mac = np_from_t1(t1, x)
    el = {p["velocity"]: round(p["elevator_deg"], 1) for p in t9["points"]}
    cl70 = [p["cl"] for p in t9["points"] if p["velocity"] == 70]
    trim[fs] = el
    print(f"FS {fs:6.2f} (x={x:.3f}m): CLalpha={cla:.4f}/deg Cmalfa={cma:.5f}/deg "
          f"NP={xnp:.3f}m={xnp/0.0254:.1f}in SM@thisCG={(xnp-x)/mac*100:.1f}% | elev(55/70/85)="
          f"{el.get(55)}/{el.get(70)}/{el.get(85)} CL70={cl70}")

print("\n=== Elevator vs CG at 70 m/s (slope -> zero-elevator CG) ===")
xs = [fs*0.0254 for fs in trim]; ds = [trim[fs][70] for fs in trim]
n = len(xs); mx = sum(xs)/n; md = sum(ds)/n
sl = sum((x-mx)*(y-md) for x, y in zip(xs, ds)) / sum((x-mx)**2 for x in xs)
x_zero = mx - md/sl
print(f"dElevator/dCG = {sl:.0f} deg/m ({sl*0.0254:.2f} deg/in); zero-elevator CG at 70m/s: "
      f"x={x_zero:.3f} m = {x_zero/0.0254:.1f} in (extrapolated)")

print("\n=== Incidence variants (CG 98.41) ===")
for ry in (3.0, 4.5):
    tag = f"inc{str(ry).replace('.', 'p')}"
    t1 = load(f"a2_{tag}_t1.json"); t9 = load(f"a2_{tag}_t9.json")
    xnp, cla, cma, mac = np_from_t1(t1, 98.41*0.0254)
    el = {p["velocity"]: round(p["elevator_deg"], 1) for p in t9["points"]}
    print(f"ry={ry}: NP={xnp/0.0254:.1f}in CLalpha={cla:.4f} elev(55/70/85)={el.get(55)}/{el.get(70)}/{el.get(85)}")

print("\n=== Fuselage-coupled (inviscid, include_fuse on) ===")
t1 = load("a2_fusecoupled_t1.json")
xnp, cla, cma, mac = np_from_t1(t1, 98.41*0.0254)
print(f"NP={xnp:.3f}m={xnp/0.0254:.1f}in CLalpha={cla:.4f}/deg Cmalfa={cma:.5f}/deg CL0={t1['points'][2]['cl']:.3f} Cm0={t1['points'][2]['cm']:.3f}")
print(f"published flight-test NP = 105.4 in (2.677 m)")
