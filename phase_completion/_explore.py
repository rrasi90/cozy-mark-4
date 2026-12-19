import json, math, csv
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/"phase_completion"
KT=0.514444; G=4.44822; S=10.675221671136987
def isa(h):
    hh=h*0.3048; T=288.15-0.0065*hh; P=101325*(T/288.15)**5.2561
    return T,P,P/(287.05*T)
RHO0=isa(0)[2]
bemt=list(csv.DictReader(open(OUT/"p1_prop_bemt_table.csv",encoding="utf-8")))
def eta_b(V,h,rpm=2700):
    best=None;bd=1e18
    for r in bemt:
        d=abs(float(r["rpm"])-rpm)+abs(float(r["speed_kt"])-V)*10+abs(float(r["altitude_ft"])-h)*0.001
        if d<bd: bd,best=d,float(r["prop_eta_bemt"])
    return best
def shp_eng(h,rpm=2700):
    return 180*(rpm/2700)**3*(isa(h)[2]/RHO0)**1.1
def req(Vkt,W,h,CD0,k):
    rho=isa(h)[2]; V=Vkt*KT; CL=W*G/(0.5*rho*V*V*S); CD=CD0+k*CL*CL
    return 0.5*rho*V**3*S*CD/745.7, CL, CD
# CAFE cruise: implied (CD0+kCL^2) if eta=eta_bemt, shp=engine at rpm
cruise=[(209.8,854,2691,1668,"Vmax"),(198.4,8000,2600,1867,"wot8000"),(191.2,12000,2530,1876,"wot12000"),(186.1,12000,2405,1872,"lop12000 rpm2405"),(160.5,12000,2545,1874,"160mph2520")]
print("== cruise implied CD (eta=bemt nearest) ==")
for mph,da,rpm,W,lab in cruise:
    V=mph*0.868976; rho=isa(da)[2]; CL=W*G/(0.5*rho*(V*KT)**2*S)
    eta=eta_b(V,da,rpm); shp=shp_eng(da,rpm); preq_avail=shp*eta
    # CD implied = preq_avail*745.7/(0.5 rho V^3 S)
    CDimp=preq_avail*745.7/(0.5*rho*(V*KT)**3*S)
    print(f"{lab}: V={V:.0f}kt CL={CL:.3f} eta={eta:.3f} shp={shp:.0f} CD_atm={CDimp:.4f} k_from_CD0.022={(CDimp-0.022)/CL**2 if CL>0 else 0:.3f}")
print("== climb implied eta at CAFE speeds for CD0/k combos ==")
climbs=[(3000,1680,103,1171),(11500,1882,101,526),(3000,1897,102,860)]
for CD0,k in [(0.0187,0.0528),(0.022,0.05),(0.025,0.055),(0.028,0.06)]:
    print(f"-- CD0={CD0} k={k}")
    for da,W,mph,roc in climbs:
        V=mph*0.868976; pr,CL,CD=req(V,W,da,CD0,k)
        pex=W*roc/33000; eta_imp=(pr+pex)/(shp_eng(da))
        print(f"  DA{da} W{W} V{V:.0f}kt CL={CL:.2f}CD={CD:.4f} Preq={pr:.0f}hp Pexc={pex:.1f} eta_implied={eta_imp:.3f} eta_bemt={eta_b(V,da):.3f}")
    # manufacturer gross SL roc at speeds
    for V in (85,91,95,105,116):
        pr,CL,CD=req(V,2050,0,CD0,k); eta=eta_b(V,0)
        roc_m=(180*eta-pr)*33000/2050
        print(f"   mfr V={V} CL={CL:.3f} CD={CD:.4f} Preq={pr:.0f} eta_b={eta:.3f} ROC={roc_m:.0f}")
print("== T9 CD(CL) fit ==")
t9=json.load(open(ROOT/"foiley"/"analysis_t9_trimmed.json",encoding="utf-8"))
pts=[(p["cl"],p["cd"]) for p in t9["points"] if p.get("cl") and p.get("cd")]
import numpy as np
A=np.vstack([np.ones(len(pts)),[c*c for c,_ in pts]]).T
sol,*_=np.linalg.lstsq(A,[d for _,d in pts],rcond=None)
print("T9 fit CD0,k=",sol, " LDmax from fit=", 1/(2*math.sqrt(sol[0]*sol[1])) if sol[0]>0 and sol[1]>0 else None, "CLopt=",math.sqrt(sol[0]/sol[1]))
for cl,cd in pts: print(f"CL={cl:.3f} CD={cd:.5f} fit={sol[0]+sol[1]*cl*cl:.5f} LD={cl/cd:.2f}")
print("== rental: what CL gives Vbest=92kt CAS at 1857lb SL? ==")
CLbf=1857*G/(0.5*RHO0*(92*KT)**2*S); print("CL at 92kt=",round(CLbf,3))
