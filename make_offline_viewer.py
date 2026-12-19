#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""آفلاین‌سازی ویور: three.js + OrbitControls + RoomEnvironment به‌صورت inline در HTML.
حذف وابستگی به CDN (unpkg) تا صفحه بدون اینترنت هم کار کند."""
import pathlib, re, os, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
TMP = pathlib.Path(os.environ.get("TEMP", "."))

def fetch(url, dest):
    if dest.is_file() and dest.stat().st_size > 1000:
        return dest.read_text(encoding="utf-8")
    data = urllib.request.urlopen(url, timeout=60).read().decode("utf-8")
    dest.write_text(data, encoding="utf-8")
    return data

three = fetch("https://unpkg.com/three@0.160.0/build/three.module.js", TMP / "three.module.js")
oc = fetch("https://unpkg.com/three@0.160.0/examples/jsm/controls/OrbitControls.js", TMP / "OrbitControls.js")
re_ = fetch("https://unpkg.com/three@0.160.0/examples/jsm/environments/RoomEnvironment.js", TMP / "RoomEnvironment.js")

def strip_import(src):
    """حذف import و جایگزینی با destructure از window.THREE (شیم اتصال)."""
    m = re.search(r"import\s*\{([^}]*)\}\s*from\s*'three';", src)
    if not m:
        return src
    names = ", ".join(n.strip() for n in m.group(1).split(",") if n.strip())
    shim = "const {" + names + "} = window.THREE;\n"
    return shim + src[:m.start()] + src[m.end():]

oc2 = strip_import(oc)
re2 = strip_import(re_)
assert "from 'three'" not in oc2 and "from 'three'" not in re2, "import not stripped"

# three.module.js: بردار export نهایی را حذف و به window.THREE نسبت می‌دهیم
three_body = re.sub(r"export\s*\{[^}]*\};?\s*$", "", three.strip())
three_exports = re.search(r"export\s*\{([^}]*)\}", three).group(1)
names = [n.strip().split(" as ")[-1].strip() for n in three_exports.split(",") if n.strip()]
three_wrap = three_body + "\nwindow.THREE = {" + ", ".join(names) + "};\n"

# OrbitControls / RoomEnvironment: بدنه‌ها را داخل اسکریپت عادی می‌گذاریم و export را به window وصل می‌کنیم
def wrap_addon(src, clsname, globalname):
    body = re.sub(r"export\s*\{[^}]*\};?\s*$", "", src.strip())
    return body + f"\nwindow.{globalname} = {clsname};\n"

oc_wrap = wrap_addon(oc2, "OrbitControls", "__OrbitControls")
re_wrap = wrap_addon(re2, "RoomEnvironment", "__RoomEnvironment")

tpl = (ROOT / "viewer_template.html").read_text(encoding="utf-8")

# ۱) حذف importmap و جایگزینی با اسکریپت‌های inline
tpl = re.sub(r'<script type="importmap">.*?</script>', "", tpl, flags=re.S)
inline = (
    "<script>\n/* three.js r160 inline (آفلاین) */\n" + three_wrap + "\n</script>\n"
    "<script>\n" + oc_wrap + "\n</script>\n"
    "<script>\n" + re_wrap + "\n</script>\n"
)
tpl = tpl.replace('<script type="module">', inline + '<script type="module">', 1)

# ۲) جایگزینی importها در اسکریپت اصلی
tpl = tpl.replace("import * as THREE from 'three';", "const THREE = window.THREE;")
tpl = tpl.replace("import { OrbitControls } from 'three/addons/controls/OrbitControls.js';", "const OrbitControls = window.__OrbitControls;")
tpl = tpl.replace("import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';", "const RoomEnvironment = window.__RoomEnvironment;")

assert "unpkg" not in tpl, "CDN still referenced"
assert "__AIRCRAFT_DATA__" in tpl
(ROOT / "viewer_template.html").write_text(tpl, encoding="utf-8")
print("viewer_template.html offline-ified, size:", len(tpl))
