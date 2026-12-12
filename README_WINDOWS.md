# راهنمای اجرای سه مرحله‌ای روی ویندوز (OpenVSP 3.51.2)

این راهنما مخصوص اجرای مدل اصلاح‌شدهٔ **COZY Mark IV** و تحلیل **VSPAERO** روی سیستم ویندوز است.

## پیش‌نیازها

- سیستم‌عامل Windows با PowerShell
- نصب **OpenVSP 3.51.2** در مسیر `C:\OpenVSP-3.51.2-win64` (همراه با محیط مجازی پایتون آن)
- قرار داشتن فایل‌های پروژه در پوشهٔ کاری (مثلاً `C:\Star\cozy`) از جمله:
  - `Cozy_MKIV_OpenVSP_Baseline.py`
  - `verify_geometry.py`
  - `run_vspaero_baseline.py`
  - `body_loft.json`، `canopy_loft.json`، `dimensions.json`، `cozy_design_spec.json`، `flight_conditions.json`
  - پوشهٔ `airfoil/` (`e1230.dat` و `r1145ms.dat`)

ابتدا در PowerShell متغیر مسیر پایتون OpenVSP و پوشهٔ پروژه را تنظیم کنید:

```powershell
$py = "C:\OpenVSP-3.51.2-win64\.venv\Scripts\python.exe"
Set-Location "C:\Star\cozy"
```

---

## مرحلهٔ ۱ — تولید مدل هندسی اصلاح‌شده (`.vsp3`)

```powershell
& $py -X utf8 .\Cozy_MKIV_OpenVSP_Baseline.py
```

**خروجی مورد انتظار:**
- تولید و بازنویسی فایل‌های `Cozy_MKIV_Baseline.vsp3` و `Cozy_MKIV_Baseline.validation.json`
- چاپ پیام:
  - `Created ...\Cozy_MKIV_Baseline.vsp3`
  - `PASS: <تعداد> post-reload checks`

---

## مرحلهٔ ۲ — راستی‌آزمایی مستقل هندسه

```powershell
& $py -X utf8 .\verify_geometry.py
```

**خروجی مورد انتظار:**
- تولید فایل گزارش `Cozy_MKIV_Baseline.verify.json`
- چاپ خط پایانی `RESULT PASS` بدون هیچ خطای API (`api_errors: 0 vs 0`) و تأیید هر ۱۷ جزء، لوفت ۳۸ مقطعی بدنه، کانوپی، بال سه‌مقطعی، وینگلت متقارن (`cant 4.27°`) و نبود اجزای معلق.

---

## مرحلهٔ ۳ — اجرای تحلیل خط مبنای VSPAERO

اجرای سریع برای شرط کروز نامی (۷۵٪ توان در ۸۰۰۰ فوت) همراه با مشتقات پایداری:

```powershell
& $py -X utf8 .\run_vspaero_baseline.py --case cruise_75pct_8000ft --stability
```

**گزینه‌های اختیاری:**
- مطالعهٔ همگرایی شبکه (`coarse` / `medium` / `fine`):
  ```powershell
  & $py -X utf8 .\run_vspaero_baseline.py --case cruise_75pct_8000ft --mesh-study
  ```
- اجرای هر ۵ شرط پروازی موجود در `flight_conditions.json`:
  ```powershell
  & $py -X utf8 .\run_vspaero_baseline.py --all --stability
  ```
- تغییر سناریوی مرکز جرم (`forward_cg_2front`، `cruise_nominal` یا `aft_cg_gross`):
  ```powershell
  & $py -X utf8 .\run_vspaero_baseline.py --case cruise_75pct_8000ft --wb aft_cg_gross --stability
  ```

**خروجی مورد انتظار:**
- ساخت مجموعهٔ تمیز `CleanAirframe` (۷ جزء خارجی، بدون چرخ‌ها و حجم‌های داخلی)
- تولید فایل گزارش `Cozy_MKIV_VSPAERO_Baseline.json` شامل جدول پلار (`alpha_deg`, `CL`, `CDi`, `CD0`, `CDtot`, `CMy`, `L_over_D`) و مشخصات شرط پروازی و مرکز جرم
- چاپ پیام: `Wrote VSPAERO baseline report: ...\Cozy_MKIV_VSPAERO_Baseline.json`

> **نکته:** نتایج VLM خطی هستند و جدایش جریان لزج یا واماندگی واقعی کانارد/بال را اثبات نمی‌کنند.
