#!/usr/bin/env python3
"""C1: Build structured flight-test database from cozy_design_spec.json.

Extracts every published performance/operational quantity from the single
source of truth and emits flight_test_db/flight_test_db.json (+ .csv) with
provenance: value, unit, conditions, source id, source tier (primary/
secondary/manufacturer), and a calibration tolerance used by packages
A8/P1-P5/D7.

No network access: all data already curated in the repo spec.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = json.loads((ROOT / "cozy_design_spec.json").read_text(encoding="utf-8"))
pub = spec["published_specs"]
lim = spec["flight_limitations"]
fts = spec["flight_test_data"]
vsec = spec["v_speeds_secondary_compilations"]
si = spec["si_reference"]

# (key, quantity_fa, value, unit, conditions, source_id, tier, tolerance)
rows = [
 ("cruise_75pct_speed", "سرعت کروز ۷۵٪ توان", pub["cruise_speed_mph_75pct"], "mph", "ارتفاع 8000 ft (شرایط مرجع سازنده)", "manufacturer_specs", "manufacturer", "±3 mph"),
 ("cruise_75pct_speed_kt", "سرعت کروز ۷۵٪ (kt)", round(pub["cruise_speed_mph_75pct"]*0.868976,1), "kt TAS?", "تبدیل mph→kt؛ IAS/TAS نامشخص در منبع", "manufacturer_specs", "manufacturer", "±3 kt"),
 ("cruise_40pct_speed", "سرعت کروز ۴۰٪ توان", pub["cruise_speed_mph_40pct_12000ft"], "mph", "ارتفاع 12000 ft", "manufacturer_specs", "manufacturer", "±3 mph"),
 ("min_speed", "حداقل سرعت منتشرشده", pub["min_speed_mph"], "mph", "شرایط مرجع سازنده", "manufacturer_specs", "manufacturer", "±2 mph"),
 ("takeoff_solo", "مسافت برخاست تکی", pub["takeoff_distance_solo_ft"], "ft", "شرایط مرجع سازنده (زمین تا 50 ft نامشخص)", "manufacturer_specs", "manufacturer", "±10%"),
 ("takeoff_gross", "مسافت برخاست ناخالص", pub["takeoff_distance_gross_ft"], "ft", "همان", "manufacturer_specs", "manufacturer", "±10%"),
 ("landing_solo", "مسافت فرود تکی", pub["landing_distance_solo_ft"], "ft", "همان", "manufacturer_specs", "manufacturer", "±10%"),
 ("landing_gross", "مسافت فرود ناخالص", pub["landing_distance_gross_ft"], "ft", "همان", "manufacturer_specs", "manufacturer", "±10%"),
 ("climb_solo", "نرخ صعود تکی", pub["climb_rate_solo_fpm"], "fpm", "شرایط مرجع سازنده", "manufacturer_specs", "manufacturer", "±10%"),
 ("climb_gross", "نرخ صعود ناخالص", pub["climb_rate_gross_fpm"], "fpm", "همان", "manufacturer_specs", "manufacturer", "±15%"),
 ("range_75", "برد در ۷۵٪", pub["max_range_mi_75pct"], "mi", "۵۲ گالن، رزرو نامشخص در منبع", "manufacturer_specs", "manufacturer", "±8%"),
 ("range_40", "برد در ۴۰٪", pub["max_range_mi_40pct"], "mi", "۵۲ گالن، رزرو نامشخص در منبع", "manufacturer_specs", "manufacturer", "±8%"),
 ("service_ceiling", "سقف پرواز", pub["service_ceiling_ft"], "ft", "شرایط مرجع سازنده", "manufacturer_specs", "manufacturer", "±1000 ft"),
 ("va_manual", "سرعت مانور (پلاکارد دفترچه)", lim["maneuver_speed_kias"], "KIAS", "دفترچه مالک ص 36", "owners_manual_limitations", "primary", "پلاکارد — بدون تلرانس"),
 ("va_newsletter86", "سرعت مانور احتیاطی (Newsletter #86)", 120, "KIAS", "راهنمای احتیاطی در برابر گاست", "newsletter_86", "primary", "راهنما — مقدار محافظه‌کارانه"),
 ("vge_max", "حداکثر سرعت با ارابه پایین", lim["max_speed_gear_down_kias"], "KIAS", "پلاکارد دفترچه", "owners_manual_limitations", "primary", "پلاکارد"),
 ("vlo_max", "حداکثر سرعت بازکردن ارابه", lim["max_gear_extension_speed_kias"], "KIAS", "پلاکارد دفترچه", "owners_manual_limitations", "primary", "پلاکارد"),
 ("load_limit_pos", "حد بار مثبت", lim["load_limit_normal_category_g"]["positive"], "g", "Normal category", "owners_manual_limitations", "primary", "پلاکارد"),
 ("load_limit_neg", "حد بار منفی", lim["load_limit_normal_category_g"]["negative"], "g", "Normal category", "owners_manual_limitations", "primary", "پلاکارد"),
 ("neutral_point", "نقطه خنثی", fts["neutral_point_fs_in"], "FS in", "پس از کوتاه‌سازی کانارد + وینگلت پایین", "newsletter_44", "primary", "±1 in (هدف بستن بایاس D7: ±2 in)"),
 ("cg_range_flight", "محدوده CG پروازی", "97.5–102.1", "FS in", "برنامه تست پروازی", "newsletter_44", "primary", "—"),
 ("min_speed_uk_test", "حداقل سرعت تست PFA (استیک عقب کامل)", "60–64", "KIAS", "وزن تا 1800 lb، bobbing کانارد", "newsletter_84", "primary", "باند 60–64"),
 ("glide_angle", "زاویه گلاید موتور خاموش", fts["power_off_glide_angle_deg"], "deg", "ارزیابی Sport Aviation", "sport_aviation_article", "primary", "±0.2 deg → L/D 15.5±0.9"),
 ("glide_ld", "نسبت L/D گلاید", 15.5, "—", "از زاویه 3.7°", "sport_aviation_article", "primary", "±5%"),
 ("vne", "Vne", vsec["Vne_kias"], "KIAS", "جایگزینی ثانویه — پلاکارد هواپیمای مشخص ملاک است", "secondary_compilations", "secondary", "±5 kt؛ نیازمند تأیید دفترچه"),
 ("vno", "Vno", vsec["Vno_kias"], "KIAS", "ثانویه", "secondary_compilations", "secondary", "±5 kt"),
 ("vs1", "Vs1", vsec["Vs1_kias"], "KIAS", "ثانویه", "secondary_compilations", "secondary", "±2 kt"),
 ("vx", "Vx", vsec["Vx_kias"], "KIAS", "ثانویه", "secondary_compilations", "secondary", "±3 kt"),
 ("vy", "Vy", vsec["Vy_kias"], "KIAS", "ثانویه", "secondary_compilations", "secondary", "±3 kt"),
 ("best_glide_speed", "سرعت بهترین گلاید", vsec["best_glide_kias"], "KIAS", "ثانویه", "secondary_compilations", "secondary", "±5 kt"),
 ("approach_speed", "سرعت تقرب", vsec["approach_speed_kias"], "KIAS", "ثانویه", "secondary_compilations", "secondary", "باند 80–85"),
 ("fuel_burn_typical", "مصرف معمول کروز", vsec["typical_fuel_burn_gph_cruise"], "gal/h", "ثانویه، شرایط ترکیبی", "secondary_compilations", "secondary", "±10%"),
 ("range_with_reserves", "برد با رزرو (ثانویه)", vsec["typical_range_nm_with_reserves"], "nm", "ثانویه؛ تعریف رزرو نامشخص", "secondary_compilations", "secondary", "تعریف رزرو در P4 مشخص شود"),
 ("rotation_speed", "سرعت چرخش برخاست", 70, "kt", "گزارش سازندگان، وابسته به CG", "builder_reports", "secondary", "±3 kt"),
 ("fuel_economy_170", "مصرف اقتصادی در 170 mph", 5.8, "gal/h", "گزارش سازنده (دیتای COMPARISON)", "builder_reports", "secondary", "±0.4 gal/h — هدف P4: ±10%"),
 ("wheelpant_gain", "سود سرعت شلوارک چرخ", "8–12", "kt", "داده سازندگان", "builder_reports", "secondary", "باند"),
 ("crosswind_takeoff_limit", "حد باد عرضی برخاست (پلاکارد)", 15, "kt", "دفترچه مالک Rev05 ص37 (N83MZ)", "owners_manual_limitations", "primary", "پلاکارد — در آرشیو manuals_archive/ مستند"),
 ("crosswind_landing_limit", "حد باد عرضی فرود (پلاکارد)", 20, "kt", "دفترچه مالک Rev05 ص37", "owners_manual_limitations", "primary", "پلاکارد؛ نمایشی تا 28kt (ص27)"),
 ("empty_weight", "وزن خالی", pub["empty_weight_lb"], "lb", "اسپک سازنده", "manufacturer_specs", "manufacturer", "±10 lb (وابسته به هواپیما)"),
 ("gross_weight", "وزن ناخالص", pub["gross_weight_lb"], "lb", "اسپک سازنده", "manufacturer_specs", "manufacturer", "—"),
 ("fuel_full", "وزن سوخت کامل", spec["fuel_system"]["fuel_weight_lb_full"], "lb", "۵۲ گالن × 6 lb/gal", "manufacturer_specs", "manufacturer", "—"),
]

sources = {s["id"]: s for s in spec["reference_sources"]}
records = []
for key, qty, val, unit, cond, sid, tier, tol in rows:
    src = sources.get(sid, {})
    records.append({
        "key": key, "quantity": qty, "value": val, "unit": unit,
        "conditions": cond, "source_id": sid, "source_title": src.get("title",""),
        "source_url": src.get("url",""), "source_tier": tier,
        "calibration_tolerance": tol,
        "ref_area_note": "Foiley ref S=10.675 m² / MAC 1.558 m (incl. carry-through) — برای ضرایب آیرودینامیک صریح ذکر شود",
    })

out = Path(__file__).resolve().parent
(out / "flight_test_db.json").write_text(json.dumps({
    "schema": "cozy-flight-test-db/1",
    "built_from": "cozy_design_spec.json",
    "complete_plan_package": "C1",
    "records": records,
}, ensure_ascii=False, indent=1), encoding="utf-8")

with open(out / "flight_test_db.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["key","quantity","value","unit","conditions","source_id","tier","tolerance"])
    for r in records:
        w.writerow([r["key"], r["quantity"], r["value"], r["unit"], r["conditions"], r["source_id"], r["source_tier"], r["calibration_tolerance"]])

primary = sum(1 for r in records if r["source_tier"] == "primary")
manuf = sum(1 for r in records if r["source_tier"] == "manufacturer")
second = sum(1 for r in records if r["source_tier"] == "secondary")
print(f"C1 database: {len(records)} records | primary={primary} manufacturer={manuf} secondary={second}")
print(f"written: {out/'flight_test_db.json'} , {out/'flight_test_db.csv'}")
