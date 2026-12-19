import json, math, csv
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent; OUT=ROOT/"phase_completion"
KT=0.514444; G=4.44822; S=10.675221671136987
def isa(h):
    hh=h*0.3048; T=288.15-0.0065*hh; P=101325*(T/288.15)**5.2561
    return T,P,P/(287.05*T)
RHO0=isa(0)[2]
def shp_eng(h,rpm=2700): return 180*(rpm/2700)**3*(isa(h)[2]/RHO0)**1.1
# implied eta at climb speeds from exact CAFE data for various CD polar choices -- already have 0.50-0.60.
# Find (CD0,k,eta_climb_scale) jointly minimal error over climb points + manufacturer SL optima + cruise level points (eta 0.90 anchored).
bemt=list(csv.DictReader(open(OUT/"p1_prop_bemt_table.csv",encoding="utf-8")))
def eta_b(V,h,rpm=2700):
    best=None;bd=1e18
    for r in bemt:
        d=abs(float(r["rpm"])-rpm)+abs(float(r["speed_kt"])-V)*10+abs(float(r["altitude_ft"])-h)*0.001
        if d<bd: bd,best=d,float(r["prop_eta_bemt"])
    return best
print("Vy with etaL=0.53 const (climb), etaH=0.90 (cruise transition at 130kt):")
def eta_model(V):
    if V<130: return 0.69*0.77  # ~0.53
    return min(0.90, eta_b(V,0))
for CD0,k in [(0.0187,0.053),(0.020,0.06),(0.021,0.065),(0.022,0.07)]:
    def roc(V,W,h=0):
        rho=isa(h)[2]; CL=W*G/(0.5*rho*(V*KT)**2*S); CD=CD0+k*CL*CL
        pr=0.5*rho*(V*KT)**3*S*CD/745.7
        return (shp_eng(h)*eta_model(V)-pr)*33000/W
    bg=max(((roc(v,2050),v) for v in range(60,145,2)))
    print(f"CD0={CD0} k={k}: gross Vy={bg[1]} ROC={bg[0]:.0f} ROC@91={roc(91,2050):.0f} VxCand~{max(range(60,145,2),key=lambda v:roc(v,2050)/v)}")
# cruise check at CD0=0.020,k=0.06 with eta=0.90
for CD0,k in [(0.0187,0.053),(0.020,0.06),(0.021,0.09)]:
    print(f"-- cruise CD0={CD0} k={k}")
    for mph,da,rpm,W,lab in [(191.2,12000,2530,1876,"wot12k"),(198.4,8000,2600,1867,"wot8k"),(209.8,854,2691,1668,"vmax")]:
        # mph here is mph; V kt
        V=mph*0.868976; rho=isa(da)[2]; CL=W*G/(0.5*rho*(V*KT)**2*S); CD=CD0+k*CL*CL
        pr=0.5*rho*(V*KT)**3*S*CD/745.7; shp=shp_eng(da,rpm)
        print(f" {lab}: CL={CL:.3f} CD={CD:.4f} Preq={pr:.0f} Pshp@rpm={shp:.0f} eta_needed={pr/shp:.3f}")
